"""Answer validation + limited, recorded structural repair.

Validation never rewrites data to improve statistics; repair only fixes
structure (e.g. scalar -> list for multiple choice) and records every change.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from surveyflow.rules.expressions import ExpressionError, condition_matches
from surveyflow.schemas.models import (
    MATRIX_TYPES,
    TEXT_TYPES,
    Question,
    QuestionType,
    Sample,
    Survey,
    ValidationIssue,
)


def visible_question_ids(survey: Survey, answers: dict[str, Any]) -> set[str]:
    """Questions visible given current answers (visibility + skip logic)."""
    ordered = sorted(survey.questions, key=lambda q: q.index)
    skipped: set[str] = set()
    index_of = {q.id: i for i, q in enumerate(ordered)}
    for i, q in enumerate(ordered):
        for rule in q.skip_logic:
            cond = rule.condition
            if cond is None and rule.source_question_id:
                cond = {"question_id": rule.source_question_id,
                        "operator": rule.operator, "value": rule.value}
            if cond is None and rule.expression:
                cond = rule.expression
            try:
                hit = condition_matches(cond, answers) if cond is not None else False
            except ExpressionError:
                hit = False
            if hit and rule.action in ("skip_to", "jump_to") and rule.target_question_id:
                j = index_of.get(rule.target_question_id)
                if j is not None and j > i:
                    skipped.update(x.id for x in ordered[i + 1:j])
            elif hit and rule.action == "hide" and rule.target_question_id:
                skipped.add(rule.target_question_id)
    visible: set[str] = set()
    for q in ordered:
        if q.type == QuestionType.page_break or q.id in skipped:
            continue
        if q.visibility_conditions:
            try:
                if not all(condition_matches(c, answers) for c in q.visibility_conditions):
                    continue
            except ExpressionError:
                continue
        visible.add(q.id)
    return visible


def _issue(sample_id, q, code, msg, value, constraint) -> ValidationIssue:
    return ValidationIssue(sample_id=sample_id, question_id=q.id if q else None,
                           error_code=code, message=msg, original_value=value,
                           expected_constraint=constraint)


def validate_answers(survey: Survey, answers: dict[str, Any],
                     sample_id: str | None = None,
                     subjective_max_length: int | None = None) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    visible = visible_question_ids(survey, answers)
    for q in sorted(survey.questions, key=lambda x: x.index):
        if q.type == QuestionType.page_break:
            continue
        value = answers.get(q.id)
        empty = value is None or value == "" or value == [] or value == {}
        if q.id not in visible:
            if not empty:
                issues.append(_issue(sample_id, q, "hidden_answered",
                                     "不可见（跳题）题目不应有答案", value, "empty"))
            continue
        if empty:
            if q.required:
                issues.append(_issue(sample_id, q, "required_missing",
                                     "必填题未作答", value, "non-empty"))
            continue
        issues.extend(_validate_value(q, value, sample_id, subjective_max_length))
    return issues


def _validate_value(q: Question, value: Any, sample_id,
                    subjective_max_length: int | None) -> list[ValidationIssue]:
    out: list[ValidationIssue] = []
    opt_ids = {o.id for o in q.options}
    opt_values = {o.value for o in q.options if o.value is not None}
    t = q.type

    def bad(code, msg, constraint):
        out.append(_issue(sample_id, q, code, msg, value, constraint))

    if t in (QuestionType.single_choice, QuestionType.dropdown, QuestionType.true_false):
        if opt_ids and value not in opt_ids and value not in opt_values:
            # true_false may legitimately be a bool
            if not (t == QuestionType.true_false and isinstance(value, bool)):
                bad("invalid_option", "选项不在题目选项范围内", sorted(opt_ids))
    elif t == QuestionType.multiple_choice:
        if not isinstance(value, list):
            bad("invalid_type", "多选题答案必须是列表", "list")
        else:
            unknown = [v for v in value if opt_ids and v not in opt_ids and v not in opt_values]
            if unknown:
                bad("invalid_option", f"未知选项: {unknown}", sorted(opt_ids))
            if len(set(map(str, value))) != len(value):
                bad("duplicate_option", "多选答案含重复项", "unique")
            lo = q.min_select if q.min_select is not None else (1 if q.required else 0)
            hi = q.max_select if q.max_select is not None else len(q.options) or None
            if len(value) < lo:
                bad("too_few_selected", f"至少选择 {lo} 项", {"min_select": lo})
            if hi is not None and len(value) > hi:
                bad("too_many_selected", f"至多选择 {hi} 项", {"max_select": hi})
    elif t in (QuestionType.likert, QuestionType.likert7, QuestionType.rating_scale,
               QuestionType.rating, QuestionType.slider, QuestionType.number):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            # numeric option id is acceptable for scale questions
            if not (opt_ids and value in opt_ids):
                bad("invalid_type", "数值题答案必须是数字", "number")
                return out
            return out
        if t == QuestionType.number:
            lo, hi = q.min_value, q.max_value
        else:
            lo, hi = q.effective_scale()
        if lo is not None and value < lo:
            bad("below_min", f"小于最小值 {lo}", {"min": lo})
        if hi is not None and value > hi:
            bad("above_max", f"大于最大值 {hi}", {"max": hi})
    elif t in MATRIX_TYPES:
        if not isinstance(value, dict):
            bad("invalid_type", "矩阵题答案必须是 {row_id: column_id} 对象", "object")
        else:
            row_ids = {r.id for r in q.rows}
            col_ids = {c.id for c in q.columns}
            for rid in row_ids:
                if rid not in value or value[rid] in (None, "", []):
                    if q.required:
                        bad("matrix_incomplete", f"矩阵行 {rid} 未作答",
                            {"rows": sorted(row_ids)})
            for rid, cid in value.items():
                if row_ids and rid not in row_ids:
                    bad("invalid_row", f"未知矩阵行 {rid}", sorted(row_ids))
                vals = cid if isinstance(cid, list) else [cid]
                if t == QuestionType.matrix_single and isinstance(cid, list) and len(cid) > 1:
                    bad("matrix_multiple_values", "矩阵单选每行只能选一项", "single")
                for v in vals:
                    if col_ids and v not in col_ids and not isinstance(v, (int, float)):
                        bad("invalid_column", f"未知矩阵列 {v}", sorted(col_ids))
    elif t == QuestionType.ranking:
        if not isinstance(value, list):
            bad("invalid_type", "排序题答案必须是列表", "list")
        else:
            if opt_ids and set(map(str, value)) != set(map(str, opt_ids)):
                bad("ranking_incomplete", "排序必须包含全部选项且不重复",
                    sorted(opt_ids))
    elif t in TEXT_TYPES:
        if not isinstance(value, str):
            bad("invalid_type", "文本题答案必须是字符串", "string")
        else:
            limit = subjective_max_length
            for rule in q.validation_rules:
                if rule.rule_type in ("max_length", "length"):
                    limit = rule.params.get("max", limit)
            if limit and len(value) > limit:
                bad("text_too_long", f"文本长度 {len(value)} 超过上限 {limit}",
                    {"max_length": limit})
    elif t == QuestionType.date:
        try:
            date.fromisoformat(str(value)[:10])
        except ValueError:
            bad("invalid_date", "日期格式应为 YYYY-MM-DD", "YYYY-MM-DD")
    for rule in q.validation_rules:
        if rule.rule_type == "regex" and isinstance(value, str):
            if not re.search(str(rule.params.get("pattern", "")), value):
                bad("regex_mismatch", rule.message or "不符合格式要求",
                    rule.params.get("pattern"))
    return out


def validate_sample(survey: Survey, sample: Sample,
                    subjective_max_length: int | None = None) -> Sample:
    issues = validate_answers(survey, sample.answers_dict(), sample.sample_id,
                              subjective_max_length)
    sample.validation.valid = not issues
    sample.validation.errors = issues
    return sample


def repair_answers(survey: Survey, answers: dict[str, Any]) -> tuple[dict[str, Any], list[dict]]:
    """Limited structural repair only; every change is recorded.

    Fixes: scalar->list (multiple/ranking), numeric string->number,
    option text->option id. Never invents or alters substantive answers.
    """
    repaired = dict(answers)
    records: list[dict] = []
    for q in survey.questions:
        if q.id not in repaired:
            continue
        v = repaired[q.id]
        by_text = {o.text: o.id for o in q.options}
        if q.type in (QuestionType.multiple_choice, QuestionType.ranking) and not isinstance(v, list) and v is not None:
            repaired[q.id] = [v]
            records.append({"question_id": q.id, "repair": "scalar_to_list", "from": v})
            v = repaired[q.id]
        if isinstance(v, list) and by_text:
            new = [by_text.get(x, x) if isinstance(x, str) else x for x in v]
            if new != v:
                records.append({"question_id": q.id, "repair": "option_text_to_id",
                                "from": v, "to": new})
                repaired[q.id] = new
        elif isinstance(v, str) and v in by_text and q.type not in TEXT_TYPES:
            records.append({"question_id": q.id, "repair": "option_text_to_id",
                            "from": v, "to": by_text[v]})
            repaired[q.id] = by_text[v]
            v = repaired[q.id]
        if q.type in (QuestionType.number, QuestionType.likert, QuestionType.likert7,
                      QuestionType.rating, QuestionType.rating_scale,
                      QuestionType.slider) and isinstance(repaired[q.id], str):
            try:
                num = float(repaired[q.id])
                repaired[q.id] = int(num) if num.is_integer() else num
                records.append({"question_id": q.id, "repair": "string_to_number",
                                "from": v, "to": repaired[q.id]})
            except ValueError:
                pass
    return repaired, records
