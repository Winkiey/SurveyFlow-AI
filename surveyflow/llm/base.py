"""Provider interface, usage accounting and answer-generation contract."""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from surveyflow.schemas.models import ModelProfile, Survey, TaskConfig


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    requests: int = 0
    # None = price unknown; never fabricate a cost.
    cost_usd: float | None = None

    def add(self, other: Usage) -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.requests += other.requests
        if self.cost_usd is not None and other.cost_usd is not None:
            self.cost_usd += other.cost_usd
        elif other.cost_usd is not None and self.requests == other.requests:
            self.cost_usd = other.cost_usd

    def to_dict(self) -> dict[str, Any]:
        return {"prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "requests": self.requests, "cost_usd": self.cost_usd,
                "cost_known": self.cost_usd is not None}


@dataclass
class LLMResponse:
    text: str
    usage: Usage = field(default_factory=Usage)
    raw: dict[str, Any] = field(default_factory=dict)
    finish_reason: str | None = None


def estimate_cost(profile: ModelProfile, prompt_tokens: int,
                  completion_tokens: int) -> float | None:
    if profile.input_price_per_1k is None or profile.output_price_per_1k is None:
        return None
    return (prompt_tokens / 1000 * profile.input_price_per_1k
            + completion_tokens / 1000 * profile.output_price_per_1k)


class BaseLLMProvider(ABC):
    def __init__(self, profile: ModelProfile):
        self.profile = profile
        self._usage = Usage(cost_usd=0.0 if profile.input_price_per_1k is not None else None)
        self._cancelled = False

    @abstractmethod
    async def generate(self, prompt: str, system: str | None = None,
                       **kwargs: Any) -> LLMResponse: ...

    async def generate_structured(self, prompt: str, schema: dict | None = None,
                                  system: str | None = None, **kwargs: Any) -> Any:
        resp = await self.generate(
            prompt + "\n只输出合法 JSON，不要 Markdown 代码块。",
            system=system, **kwargs)
        return parse_json_response(resp.text)

    async def generate_batch(self, prompts: list[str], **kwargs: Any) -> list[LLMResponse]:
        return [await self.generate(p, **kwargs) for p in prompts]

    @abstractmethod
    async def list_models(self) -> list[str]: ...

    @abstractmethod
    async def test_connection(self) -> dict[str, Any]: ...

    def get_capabilities(self) -> dict[str, Any]:
        return {"provider": self.profile.provider, "model": self.profile.model,
                "structured_mode": self.profile.structured_mode,
                "context_window": self.profile.context_window,
                "verified": False,
                "note": "无真实 Key 实测时标 UNVERIFIED"}

    def estimate_tokens(self, text: str) -> int:
        # Rough heuristic only (~1 token / 1.5 CJK chars, /4 latin chars).
        cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
        return max(1, int(cjk / 1.5 + (len(text) - cjk) / 4))

    def get_usage(self) -> Usage:
        return self._usage

    async def cancel(self) -> None:
        self._cancelled = True

    async def generate_answers(self, survey: Survey, config: TaskConfig,
                               sample_index: int) -> dict[str, Any]:
        """Default: one structured call per sample. Mock overrides offline."""
        from surveyflow.llm.prompts_loader import load_prompt
        questions = [{"id": q.id, "type": q.type.value, "title": q.title,
                      "required": q.required,
                      "options": [{"id": o.id, "text": o.text} for o in q.options],
                      "rows": [{"id": r.id, "text": r.text} for r in q.rows],
                      "columns": [{"id": c.id, "text": c.text} for c in q.columns],
                      "min_select": q.min_select, "max_select": q.max_select,
                      "scale_min": q.scale_min, "scale_max": q.scale_max}
                     for q in survey.questions]
        prompt = load_prompt("objective_answer").replace(
            "{{questions_json}}", json.dumps(questions, ensure_ascii=False))
        prompt += (f"\n样本序号: {sample_index}，随机种子: {config.random_seed}，"
                   f"语言: {config.language}，主观题不超过 "
                   f"{config.subjective_max_length} 字。"
                   "这是合成模拟数据（source=synthetic），不得冒充真实受访者。")
        data = await self.generate_structured(prompt)
        if isinstance(data, dict) and "answers" in data:
            data = data["answers"]
        if isinstance(data, list):
            return {str(a["question_id"]): a.get("value") for a in data
                    if isinstance(a, dict) and "question_id" in a}
        if isinstance(data, dict):
            return data
        from surveyflow.llm.errors import InvalidResponseError
        raise InvalidResponseError("structured answer payload is not an object/list")


def parse_json_response(text: str) -> Any:
    """Extract JSON from a model reply (fences / surrounding prose tolerated)."""
    from surveyflow.llm.errors import InvalidResponseError
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
        s = s.strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = s.find(opener), s.rfind(closer)
        if 0 <= i < j:
            try:
                return json.loads(s[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise InvalidResponseError("response does not contain valid JSON")
