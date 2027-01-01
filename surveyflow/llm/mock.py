"""Deterministic offline Mock provider.

Same (seed, sample_index, survey) always yields the same synthetic answers.
Answers respect option ids, select-count, scale and matrix constraints, and
skip-logic visibility. This is simulation data, never real respondents.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta
from typing import Any

from surveyflow.llm.base import BaseLLMProvider, LLMResponse, Usage
from surveyflow.schemas.models import Question, QuestionType, Survey, TaskConfig
from surveyflow.validation.validator import visible_question_ids

_ZH_TEXTS = [
    "总体感觉不错，日常使用比较方便，偶尔会遇到小问题但影响不大。",
    "比较满意，主要是价格和服务比较合理，希望后续能继续改进细节。",
    "一般吧，没有特别突出的地方，符合基本预期。",
    "体验很好，流程顺畅，工作人员态度也很好，愿意推荐给朋友。",
    "还有提升空间，比如响应速度可以再快一些，功能可以更丰富。",
    "整体符合预期，性价比不错，会继续使用一段时间看看。",
    "刚开始不太习惯，用了几次之后觉得还挺方便的。",
    "比较看重质量和售后，这方面目前做得还可以。",
]
_EN_TEXTS = [
    "Overall it works well for daily use, with only minor issues.",
    "Fairly satisfied; the price and service feel reasonable.",
    "It is acceptable and roughly meets my expectations.",
    "Good experience overall, I would recommend it to friends.",
]


def _rng(seed: int, sample_index: int, qid: str) -> random.Random:
    digest = hashlib.sha256(f"{seed}:{sample_index}:{qid}".encode()).hexdigest()
    return random.Random(int(digest[:16], 16))


class MockProvider(BaseLLMProvider):
    async def generate(self, prompt: str, system: str | None = None,
                       **kwargs: Any) -> LLMResponse:
        usage = Usage(prompt_tokens=self.estimate_tokens(prompt),
                      completion_tokens=32, requests=1, cost_usd=0.0)
        self._usage.add(usage)
        return LLMResponse(text="（Mock 合成回复）" + prompt[:40], usage=usage)

    async def generate_structured(self, prompt: str, schema: dict | None = None,
                                  system: str | None = None, **kwargs: Any) -> Any:
        usage = Usage(prompt_tokens=self.estimate_tokens(prompt),
                      completion_tokens=64, requests=1, cost_usd=0.0)
        self._usage.add(usage)
        return {}

    async def list_models(self) -> list[str]:
        return ["mock-deterministic"]

    async def test_connection(self) -> dict[str, Any]:
        return {"ok": True, "provider": "mock", "model": self.profile.model,
                "verified": True, "note": "离线 Mock，无需 Key"}

    def get_capabilities(self) -> dict[str, Any]:
        return {"provider": "mock", "model": self.profile.model,
                "structured_mode": "json", "context_window": None,
                "verified": True, "offline": True, "deterministic": True}

    async def generate_answers(self, survey: Survey, config: TaskConfig,
                               sample_index: int) -> dict[str, Any]:
        answers: dict[str, Any] = {}
        # Two passes: answer in order, honouring visibility as answers accrue.
        for q in sorted(survey.questions, key=lambda x: x.index):
            if q.type == QuestionType.page_break:
                continue
            if q.id not in visible_question_ids(survey, answers):
                continue
            answers[q.id] = self._answer(q, config, sample_index)
        usage = Usage(prompt_tokens=200, completion_tokens=100, requests=1,
                      cost_usd=0.0)
        self._usage.add(usage)
        return answers

    def _answer(self, q: Question, config: TaskConfig, idx: int) -> Any:
        rng = _rng(config.random_seed, idx, q.id)
        # Per-respondent latent trait (standard synthetic-survey simulation):
        # scale answers from one synthetic respondent share a trait component,
        # reverse-scored items load negatively. This models respondent
        # heterogeneity; it does not target or guarantee any reliability value.
        trait = _rng(config.random_seed, idx, "__trait__").gauss(0, 1)
        t = q.type
        opts = q.options
        if t in (QuestionType.single_choice, QuestionType.dropdown):
            if not opts:
                return None
            # Mildly centre-weighted but genuinely variable across samples.
            weights = [1.0 + 0.3 * (len(opts) - abs(i - len(opts) / 2)) for i in range(len(opts))]
            return rng.choices(opts, weights=weights)[0].id
        if t == QuestionType.true_false:
            if opts:
                return rng.choices(opts, weights=[0.65, 0.35][:len(opts)] or None)[0].id
            return rng.random() < 0.65
        if t == QuestionType.multiple_choice:
            if not opts:
                return []
            lo = q.min_select if q.min_select is not None else 1
            hi = q.max_select if q.max_select is not None else min(len(opts), 3)
            hi = max(lo, min(hi, len(opts)))
            k = rng.randint(lo, hi)
            return [o.id for o in rng.sample(opts, k)]
        if t in (QuestionType.likert, QuestionType.likert7,
                 QuestionType.rating_scale, QuestionType.rating):
            lo, hi = q.effective_scale()
            direction = -1 if q.reverse_scored else 1
            centre = (lo + hi) / 2 + 0.4 + direction * trait * (hi - lo) / 6
            val = round(rng.gauss(centre, (hi - lo) / 5 or 1))
            return int(max(lo, min(hi, val)))
        if t == QuestionType.slider:
            lo, hi = q.effective_scale()
            return round(max(lo, min(hi, rng.gauss((lo + hi) / 2, (hi - lo) / 5 or 1))), 1)
        if t == QuestionType.number:
            lo = q.min_value if q.min_value is not None else 0
            hi = q.max_value if q.max_value is not None else 100
            val = rng.uniform(lo, hi)
            return int(val) if float(lo).is_integer() and float(hi).is_integer() else round(val, 2)
        if t in (QuestionType.matrix_single, QuestionType.matrix_likert):
            cols = q.columns
            if not cols:
                return {}
            centre = (len(cols) - 1) / 2 + 0.3 + trait * len(cols) / 6
            return {r.id: cols[max(0, min(len(cols) - 1,
                    round(rng.gauss(centre, len(cols) / 4 or 1))))].id
                    for r in q.rows}
        if t == QuestionType.matrix_multiple:
            cols = q.columns
            return {r.id: [c.id for c in rng.sample(cols, rng.randint(1, min(2, len(cols))))]
                    if cols else [] for r in q.rows}
        if t == QuestionType.ranking:
            ids = [o.id for o in opts]
            rng.shuffle(ids)
            return ids
        if t == QuestionType.date:
            base = date(2025, 1, 1) + timedelta(days=rng.randint(0, 700))
            return base.isoformat()
        # text types
        pool = _EN_TEXTS if config.language.lower().startswith("en") else _ZH_TEXTS
        text = rng.choice(pool)
        if t == QuestionType.text_short:
            text = text.split("，")[0].split(",")[0][:30]
        limit = max(10, config.subjective_max_length)
        return text[:limit]
