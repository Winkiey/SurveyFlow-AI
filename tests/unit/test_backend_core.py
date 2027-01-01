"""Core unit tests: schemas, parsers, rules, validation, mock, engine."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from surveyflow.llm import MockProvider
from surveyflow.parsers import (
    csv_template,
    excel_template_bytes,
    parse_csv,
    parse_excel,
    parse_html,
    parse_json,
    parse_text,
)
from surveyflow.rules import evaluate, parse_natural_language, validate_config
from surveyflow.rules.expressions import ExpressionError
from surveyflow.schemas.models import (
    ModelProfile,
    Option,
    Question,
    QuestionType,
    Sample,
    Survey,
    TaskConfig,
)
from surveyflow.validation import repair_answers, validate_answers
from surveyflow.workflow import BatchEngine, Orchestrator, WorkflowStage

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def example_survey() -> Survey:
    return parse_json((FIXTURES / "example_survey.json").read_bytes())


def all_types_survey() -> Survey:
    qs = []
    for i, t in enumerate(QuestionType):
        q = Question(id=f"q{i}", index=i, type=t, title=t.value, required=True,
                     options=[Option(id="a", text="A"), Option(id="b", text="B")],
                     min_select=1, max_select=2, min_value=0, max_value=100)
        from surveyflow.schemas.models import MatrixColumn, MatrixRow
        q.rows = [MatrixRow(id="r1", text="行1"), MatrixRow(id="r2", text="行2")]
        q.columns = [MatrixColumn(id="c1", text="列1"),
                     MatrixColumn(id="c2", text="列2")]
        qs.append(q)
    return Survey(title="all types", questions=qs)


def test_schema_roundtrip_and_json_schema():
    survey = example_survey()
    dumped = survey.model_dump(mode="json")
    assert Survey.model_validate(json.loads(json.dumps(dumped))) == survey
    schema = Survey.model_json_schema()
    assert "questions" in schema["properties"]
    sample = Sample(survey_id=survey.id)
    assert sample.source == "synthetic"
    assert Sample(source="real", survey_id="x").source == "synthetic"


def test_api_key_never_serialised():
    profile = ModelProfile(provider="openai", api_key="sk-secretvalue123")
    assert "sk-secretvalue123" not in profile.model_dump_json()
    assert "sk-secretvalue123" not in json.dumps(profile.public_dict())
    assert profile.public_dict()["has_api_key"] is True
    assert "api_key" not in profile.storage_dict()


def test_parsers_json_text_html_csv_excel():
    survey = example_survey()
    assert len(survey.questions) == 9
    text = parse_text((FIXTURES / "example_survey.txt").read_text(encoding="utf-8"))
    assert text.questions[0].type == QuestionType.single_choice
    assert text.questions[-1].parse_status.value == "needs_review"  # not dropped
    html = parse_html((FIXTURES / "example_survey.html").read_bytes())
    types = {q.id: q.type for q in html.questions}
    assert types["q_gender"] == QuestionType.single_choice
    assert types["q_hobby"] == QuestionType.multiple_choice
    assert types["q_city"] == QuestionType.dropdown
    assert parse_csv(csv_template()).questions
    assert parse_excel(excel_template_bytes()).questions


def test_rules_natural_language_and_conflicts():
    result = parse_natural_language(
        "生成200份样本，主观题不超过50字，中文，做信度、KMO和因子分析，"
        "导出Excel和CSV，覆盖分支，种子7")
    cfg = result["config"]
    assert cfg.sample_count == 200 and cfg.subjective_max_length == 50
    assert cfg.statistics.cronbach_alpha and cfg.statistics.kmo
    assert cfg.output_formats == ["xlsx", "csv"] or set(cfg.output_formats) == {"xlsx", "csv"}
    bad = TaskConfig(sample_count=0, batch_size=0, concurrency=0)
    assert not validate_config(bad)["valid"]


def test_expression_safety():
    assert evaluate("q1 == 'a' and q2 > 3", {"q1": "a", "q2": 5}) is True
    with pytest.raises(ExpressionError):
        evaluate("__import__('os').system('x')", {})


def test_validation_skip_logic_and_multiple():
    survey = example_survey()
    answers = {"q_gender": "male", "q_age": 30, "q_channels": ["friend"],
               "q_sat1": 4, "q_sat2": 4, "q_sat3": 2, "q_recommend": "yes",
               "q_reason": "不该出现", "q_comment": "好"}
    codes = {i.error_code for i in validate_answers(survey, answers, "s1")}
    assert "hidden_answered" in codes
    answers["q_recommend"] = "no"
    answers["q_channels"] = ["friend", "social", "search", "ads"]
    codes = {i.error_code for i in validate_answers(survey, answers, "s1")}
    assert "too_many_selected" in codes
    answers["q_channels"] = []
    codes = {i.error_code for i in validate_answers(survey, answers, "s1")}
    assert "required_missing" in codes or "too_few_selected" in codes
    repaired, records = repair_answers(survey, {"q_channels": "朋友推荐",
                                                "q_sat1": "4"})
    assert repaired["q_channels"] == ["friend"] and repaired["q_sat1"] == 4
    assert records


@pytest.mark.asyncio
async def test_mock_generates_100_valid_and_deterministic():
    survey = example_survey()
    config = TaskConfig(sample_count=100, batch_size=20, concurrency=4)
    engine = BatchEngine(survey, config, MockProvider(ModelProfile()))
    result = await engine.run()
    assert result["completed"] == 100
    assert all(s.validation.valid for s in engine.samples)
    assert all(s.source == "synthetic" for s in engine.samples)
    again = BatchEngine(survey, config, MockProvider(ModelProfile()))
    await again.run()
    assert [s.answers_dict() for s in engine.samples] == \
           [s.answers_dict() for s in again.samples]


@pytest.mark.asyncio
async def test_mock_all_question_types_valid():
    survey = all_types_survey()
    config = TaskConfig(sample_count=10, batch_size=10)
    engine = BatchEngine(survey, config, MockProvider(ModelProfile()))
    await engine.run()
    invalid = [s for s in engine.samples if not s.validation.valid]
    assert not invalid, invalid[0].validation.errors if invalid else ""


@pytest.mark.asyncio
async def test_engine_pause_resume_cancel():
    survey = example_survey()
    config = TaskConfig(sample_count=40, batch_size=5, concurrency=2)

    class SlowMock(MockProvider):
        async def generate_answers(self, survey, config, sample_index):
            await asyncio.sleep(0.02)
            return await super().generate_answers(survey, config, sample_index)

    engine = BatchEngine(survey, config, SlowMock(ModelProfile()))
    task = asyncio.create_task(engine.run())
    await asyncio.sleep(0.05)
    engine.pause()
    assert engine.status.value == "paused"
    done_at_pause = len(engine.completed)
    await asyncio.sleep(0.08)
    assert len(engine.completed) <= done_at_pause + 5  # at most in-flight batch
    engine.resume()
    result = await task
    assert result["completed"] == 40

    engine2 = BatchEngine(survey, config, SlowMock(ModelProfile()))
    task2 = asyncio.create_task(engine2.run())
    await asyncio.sleep(0.03)
    engine2.cancel()
    result2 = await task2
    assert result2["status"] == "cancelled"
    assert result2["completed"] < 40
    # Resume-from-completed (断点续跑) finishes the rest exactly once.
    engine3 = BatchEngine(survey, config, MockProvider(ModelProfile()),
                          completed_indices=set(engine2.completed))
    result3 = await engine3.run()
    assert result3["completed"] == 40


def test_orchestrator_transitions():
    orch = Orchestrator()
    orch.advance(WorkflowStage.PARSE)
    orch.advance()
    assert orch.stage == WorkflowStage.REVIEW
    with pytest.raises(ValueError):
        orch.advance(WorkflowStage.IMPORT)
