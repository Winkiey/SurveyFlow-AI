"""Shared data contract for SurveyFlow AI (Pydantic v2).

Synthetic samples are always labelled ``source="synthetic"``.  API keys are
held as :class:`~pydantic.SecretStr` so JSON serialisation masks them.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


def _uid(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:16]}"


def utcnow() -> datetime:
    return datetime.now(UTC)


class QuestionType(StrEnum):
    single_choice = "single_choice"
    multiple_choice = "multiple_choice"
    true_false = "true_false"
    dropdown = "dropdown"
    text_short = "text_short"
    text_long = "text_long"
    number = "number"
    essay = "essay"
    likert = "likert"
    likert7 = "likert7"
    rating_scale = "rating_scale"
    matrix_single = "matrix_single"
    matrix_multiple = "matrix_multiple"
    matrix_likert = "matrix_likert"
    rating = "rating"
    ranking = "ranking"
    slider = "slider"
    date = "date"
    conditional = "conditional"
    page_break = "page_break"


class ParseStatus(StrEnum):
    confirmed = "confirmed"
    needs_review = "needs_review"
    unsupported = "unsupported"
    failed = "failed"


CHOICE_TYPES = {
    QuestionType.single_choice, QuestionType.dropdown, QuestionType.true_false,
    QuestionType.likert, QuestionType.likert7, QuestionType.rating_scale,
    QuestionType.rating,
}
SCALE_TYPES = {
    QuestionType.likert, QuestionType.likert7, QuestionType.rating_scale,
    QuestionType.rating, QuestionType.slider,
}
MATRIX_TYPES = {
    QuestionType.matrix_single, QuestionType.matrix_multiple,
    QuestionType.matrix_likert,
}
TEXT_TYPES = {QuestionType.text_short, QuestionType.text_long, QuestionType.essay}


class Option(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("opt_"))
    text: str = ""
    value: Any = None


class MatrixRow(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("row_"))
    text: str = ""


class MatrixColumn(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("col_"))
    text: str = ""
    value: Any = None


class LogicRule(BaseModel):
    """Visibility / skip rule. ``condition`` is a declarative dict or a safe
    expression string (never eval'd with Python semantics)."""
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("logic_"))
    rule_type: str = "visibility"  # visibility | skip | branch
    action: str = "show"           # show | hide | skip_to | jump_to
    source_question_id: str | None = None
    operator: str = "eq"
    value: Any = None
    target_question_id: str | None = None
    condition: Any = None          # dict {question_id,operator,value} | str
    expression: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ValidationRule(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("val_"))
    rule_type: str = "custom"
    type: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    message: str | None = None


class Section(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("sec_"))
    title: str = ""
    description: str = ""
    index: int = 0
    question_ids: list[str] = Field(default_factory=list)


class Dimension(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("dim_"))
    name: str = ""
    question_ids: list[str] = Field(default_factory=list)
    description: str = ""


class ScoringRule(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("score_"))
    dimension_id: str | None = None
    question_ids: list[str] = Field(default_factory=list)
    method: str = "mean"  # mean | sum | weighted
    reverse_question_ids: list[str] = Field(default_factory=list)
    weights: dict[str, float] = Field(default_factory=dict)
    scale_min: float | None = None
    scale_max: float | None = None


class Question(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("q_"))
    source_id: str | None = None
    index: int = 0
    type: QuestionType = QuestionType.text_short
    title: str = ""
    description: str = ""
    required: bool = False
    options: list[Option] = Field(default_factory=list)
    rows: list[MatrixRow] = Field(default_factory=list)
    columns: list[MatrixColumn] = Field(default_factory=list)
    min_select: int | None = None
    max_select: int | None = None
    min_value: float | None = None
    max_value: float | None = None
    scale_min: float | None = None
    scale_max: float | None = None
    validation_rules: list[ValidationRule] = Field(default_factory=list)
    visibility_conditions: list[Any] = Field(default_factory=list)
    skip_logic: list[LogicRule] = Field(default_factory=list)
    dimension_ids: list[str] = Field(default_factory=list)
    reverse_scored: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    parse_status: ParseStatus = ParseStatus.confirmed

    @field_validator("type", mode="before")
    @classmethod
    def _coerce_type(cls, v: Any) -> Any:
        aliases = {
            "single": "single_choice", "radio": "single_choice", "单选": "single_choice",
            "multiple": "multiple_choice", "checkbox": "multiple_choice", "多选": "multiple_choice",
            "boolean": "true_false", "判断": "true_false", "select": "dropdown", "下拉": "dropdown",
            "text": "text_short", "填空": "text_short", "textarea": "text_long",
            "问答": "essay", "量表": "likert", "likert5": "likert",
            "matrix": "matrix_single", "矩阵": "matrix_single", "排序": "ranking",
            "滑块": "slider", "日期": "date", "评分": "rating",
        }
        if isinstance(v, str):
            return aliases.get(v.strip().lower(), aliases.get(v.strip(), v.strip()))
        return v

    def effective_scale(self) -> tuple[float, float]:
        if self.scale_min is not None and self.scale_max is not None:
            return float(self.scale_min), float(self.scale_max)
        if self.type == QuestionType.likert7:
            return 1.0, 7.0
        if self.type in (QuestionType.likert, QuestionType.rating_scale, QuestionType.rating):
            return 1.0, 5.0
        if self.type == QuestionType.slider:
            return (float(self.min_value) if self.min_value is not None else 0.0,
                    float(self.max_value) if self.max_value is not None else 100.0)
        return 1.0, 5.0


class Survey(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("survey_"))
    title: str = "未命名问卷"
    description: str = ""
    version: int = 1
    source: str = "imported"  # imported | synthetic | local_test | wjx_preview ...
    sections: list[Section] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    dimensions: list[Dimension] = Field(default_factory=list)
    scoring_rules: list[ScoringRule] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def question(self, qid: str) -> Question | None:
        return next((q for q in self.questions if q.id == qid), None)


class SurveyVersion(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("ver_"))
    survey_id: str
    version: int = 1
    created_at: datetime = Field(default_factory=utcnow)
    changelog: str = ""
    snapshot: dict[str, Any] = Field(default_factory=dict)


class Answer(BaseModel):
    model_config = ConfigDict(extra="allow")
    question_id: str
    type: QuestionType | str = QuestionType.text_short
    value: Any = None


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="allow")
    sample_id: str | None = None
    question_id: str | None = None
    error_code: str = "invalid"
    message: str = ""
    original_value: Any = None
    expected_constraint: Any = None


class SampleValidation(BaseModel):
    valid: bool = True
    errors: list[ValidationIssue] = Field(default_factory=list)


class Sample(BaseModel):
    model_config = ConfigDict(extra="allow")
    sample_id: str = Field(default_factory=lambda: _uid("sample_"))
    source: str = "synthetic"  # hard boundary: always synthetic
    survey_id: str = ""
    survey_version: int = 1
    answers: list[Answer] = Field(default_factory=list)
    validation: SampleValidation = Field(default_factory=SampleValidation)
    created_at: datetime = Field(default_factory=utcnow)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("source", mode="before")
    @classmethod
    def _force_synthetic(cls, v: Any) -> str:
        return "synthetic"

    def answers_dict(self) -> dict[str, Any]:
        return {a.question_id: a.value for a in self.answers}


class StatisticsConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    descriptive: bool = True
    cronbach_alpha: bool = False
    omega: bool = False
    citc: bool = False
    kmo: bool = False
    bartlett: bool = False
    efa: bool = False
    correlation: bool = False


class BudgetConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    enabled: bool = False
    max_cost_usd: float | None = None


class DeclarativeRule(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("rule_"))
    name: str = ""
    description: str = ""
    expression: str | None = None
    condition: Any = None
    action: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class TaskConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str = "合成样本任务"
    sample_count: int = 100
    batch_size: int = 20
    concurrency: int = 4
    max_retries: int = 3
    random_seed: int = 42
    language: str = "zh-CN"
    subjective_max_length: int = 120
    model_profile_id: str | None = None
    objective_model_id: str | None = None
    subjective_model_id: str | None = None
    natural_language: str = ""
    statistics: StatisticsConfig = Field(default_factory=StatisticsConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    output_formats: list[str] = Field(default_factory=lambda: ["csv", "json"])
    rules: list[DeclarativeRule] = Field(default_factory=list)


class ModelProfile(BaseModel):
    """LLM profile. ``api_key`` never serialises in plain text."""
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: _uid("model_"))
    name: str = "Mock (offline)"
    provider: str = "mock"
    base_url: str | None = None
    api_key: SecretStr | None = Field(default=None, exclude=False, repr=False)
    model: str = "mock-deterministic"
    temperature: float = 0.7
    top_p: float = 1.0
    max_tokens: int = 2048
    timeout: float = 60.0
    retries: int = 3
    concurrency: int = 4
    rpm: int | None = None
    tpm: int | None = None
    structured_mode: str = "json"  # json | tool | text
    context_window: int | None = None
    input_price_per_1k: float | None = None
    output_price_per_1k: float | None = None
    budget_usd: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def masked_api_key(self) -> str | None:
        if not self.api_key or not self.api_key.get_secret_value():
            return None
        v = self.api_key.get_secret_value()
        return f"{v[:3]}***{v[-2:]}" if len(v) > 6 else "***"

    def public_dict(self) -> dict[str, Any]:
        d = self.model_dump(mode="json")
        d["api_key"] = self.masked_api_key()
        d["has_api_key"] = bool(self.api_key and self.api_key.get_secret_value())
        return d

    def storage_dict(self) -> dict[str, Any]:
        """For local DB only; the key is stored separately by the backend."""
        d = self.model_dump(mode="json")
        d.pop("api_key", None)
        return d
