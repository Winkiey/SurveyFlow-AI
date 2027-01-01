"""Natural-language requirement parsing (deterministic) + conflict checks.

The deterministic parser handles the common Chinese phrasings offline; an
LLM-backed refinement hook is provided but never required.
"""
from __future__ import annotations

import re
from typing import Any

from surveyflow.schemas.models import QuestionType, Survey, TaskConfig

_STAT_KEYWORDS = {
    "descriptive": ["描述统计", "描述性", "均值", "标准差", "频数"],
    "cronbach_alpha": ["cronbach", "克隆巴赫", "α系数", "alpha系数", "信度"],
    "omega": ["omega", "ω系数", "麦当劳"],
    "citc": ["citc", "校正题总相关", "题总相关"],
    "kmo": ["kmo"],
    "bartlett": ["bartlett", "巴特利特", "球形检验"],
    "efa": ["efa", "探索性因子", "因子分析"],
    "correlation": ["相关分析", "pearson", "spearman", "相关系数"],
}
_FORMAT_KEYWORDS = {
    "csv": ["csv"], "xlsx": ["excel", "xlsx", "表格"],
    "json": ["json"], "sav": ["spss", "sav"], "pdf": ["pdf"],
    "docx": ["word", "docx"], "md": ["markdown"],
}


def parse_natural_language(text: str, base: TaskConfig | None = None) -> dict[str, Any]:
    """Return {config, extracted, warnings}. Deterministic, no network."""
    config = (base or TaskConfig()).model_copy(deep=True)
    config.natural_language = text
    extracted: dict[str, Any] = {}
    warnings: list[str] = []
    t = text or ""

    m = re.search(r"(\d+)\s*(?:份|条|个|名)?\s*(?:样本|问卷|答卷|受访者)", t) \
        or re.search(r"(?:生成|模拟|样本数|数量)\s*[:：]?\s*(\d+)", t)
    if m:
        config.sample_count = int(m.group(1))
        extracted["sample_count"] = config.sample_count

    m = re.search(r"(?:主观题|开放题|文本)?\s*(?:不超过|至多|最多|控制在|限)\s*(\d+)\s*字", t) \
        or re.search(r"(\d+)\s*字以内", t)
    if m:
        config.subjective_max_length = int(m.group(1))
        extracted["subjective_max_length"] = config.subjective_max_length

    if re.search(r"英文|英语|english", t, re.I):
        config.language = "en"
        extracted["language"] = "en"
    elif re.search(r"中文|汉语", t):
        config.language = "zh-CN"
        extracted["language"] = "zh-CN"

    stats = []
    for key, keywords in _STAT_KEYWORDS.items():
        if any(k.lower() in t.lower() for k in keywords):
            setattr(config.statistics, key, True)
            stats.append(key)
    if stats:
        extracted["statistics"] = stats

    formats = [fmt for fmt, kws in _FORMAT_KEYWORDS.items()
               if any(k in t.lower() for k in kws)]
    if formats:
        config.output_formats = formats
        extracted["output_formats"] = formats

    m = re.search(r"(?:种子|seed)\s*[:：]?\s*(\d+)", t, re.I)
    if m:
        config.random_seed = int(m.group(1))
        extracted["random_seed"] = config.random_seed
    m = re.search(r"并发\s*[:：]?\s*(\d+)", t)
    if m:
        config.concurrency = int(m.group(1))
        extracted["concurrency"] = config.concurrency
    m = re.search(r"(?:预算|budget)[^0-9$]*\$?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:美元|usd|\$)?", t, re.I)
    if m:
        config.budget.enabled = True
        config.budget.max_cost_usd = float(m.group(1))
        extracted["budget_usd"] = config.budget.max_cost_usd

    if re.search(r"分支|跳题|逻辑覆盖|覆盖.*分支", t):
        extracted["branch_coverage"] = True
        config.rules.append(_rule("branch_coverage", "覆盖跳题/分支逻辑的各条路径"))
    if re.search(r"反向计分|反向题", t):
        extracted["reverse_scored"] = True
    if re.search(r"提高信度|刷.*信度|保证.*alpha|alpha.*0\.[89]", t, re.I):
        warnings.append("已拒绝为信效度篡改/筛选数据的要求：统计只读原始合成数据")
    return {"config": config, "extracted": extracted, "warnings": warnings}


def _rule(name: str, description: str):
    from surveyflow.schemas.models import DeclarativeRule
    return DeclarativeRule(name=name, description=description)


async def parse_with_llm(text: str, provider: Any,
                         base: TaskConfig | None = None) -> dict[str, Any]:
    """Optional LLM refinement; falls back to deterministic result on error."""
    result = parse_natural_language(text, base)
    try:
        from surveyflow.llm.prompts_loader import load_prompt
        data = await provider.generate_structured(
            load_prompt("requirement_parser").replace("{{requirement}}", text))
        if isinstance(data, dict):
            merged = result["config"].model_dump()
            for key in ("sample_count", "language", "subjective_max_length",
                        "random_seed", "concurrency"):
                if data.get(key) is not None:
                    merged[key] = data[key]
            result["config"] = TaskConfig.model_validate(merged)
            result["llm_refined"] = True
    except Exception as e:  # deterministic result still stands
        result["warnings"].append(f"LLM 规则解析不可用，已用确定性解析: {type(e).__name__}")
    return result


def detect_conflicts(config: TaskConfig,
                     survey: Survey | None = None) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []

    def add(code: str, message: str, severity: str = "error") -> None:
        issues.append({"code": code, "message": message, "severity": severity})

    if config.sample_count <= 0:
        add("sample_count_invalid", "样本数必须大于 0")
    if config.sample_count > 100_000:
        add("sample_count_huge", "样本数超过 100000，请确认成本与时长", "warning")
    if config.batch_size <= 0:
        add("batch_size_invalid", "批大小必须大于 0")
    if config.batch_size > max(config.sample_count, 1):
        add("batch_gt_sample", "批大小大于样本数", "warning")
    if config.concurrency <= 0 or config.concurrency > 64:
        add("concurrency_invalid", "并发应在 1-64 之间")
    if config.max_retries < 0 or config.max_retries > 10:
        add("retries_invalid", "最大重试应在 0-10 之间")
    if config.subjective_max_length < 5:
        add("subjective_too_short", "主观题字数上限过小（<5）", "warning")
    if config.budget.enabled and (config.budget.max_cost_usd is None
                                  or config.budget.max_cost_usd <= 0):
        add("budget_invalid", "启用预算时必须设置正数上限")
    known_formats = {"csv", "xlsx", "json", "sav", "pdf", "docx", "md"}
    unknown = [f for f in config.output_formats if f not in known_formats]
    if unknown:
        add("unknown_format", f"未知导出格式: {unknown}", "warning")
    if survey is not None:
        scale_qs = [q for q in survey.questions if q.type in (
            QuestionType.likert, QuestionType.likert7,
            QuestionType.rating_scale, QuestionType.matrix_likert)]
        needs_scale = any(getattr(config.statistics, k) for k in
                          ("cronbach_alpha", "omega", "citc", "kmo",
                           "bartlett", "efa"))
        if needs_scale and len(scale_qs) < 2:
            add("statistics_needs_scale",
                "信效度/因子分析需要至少 2 道量表题", "warning")
        if not survey.questions:
            add("survey_empty", "问卷没有题目")
        review = [q.id for q in survey.questions
                  if q.parse_status.value != "confirmed"]
        if review:
            add("questions_need_review", f"{len(review)} 道题待确认: {review}",
                "warning")
    return issues


def validate_config(config: TaskConfig,
                    survey: Survey | None = None) -> dict[str, Any]:
    issues = detect_conflicts(config, survey)
    return {"valid": not any(i["severity"] == "error" for i in issues),
            "issues": issues}
