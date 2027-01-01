"""OpenAI-compatible provider via httpx. UNVERIFIED without a real key.

The API key is only placed in the Authorization header; it is never logged
or included in errors/responses.
"""
from __future__ import annotations

from typing import Any

import httpx

from surveyflow.llm.base import BaseLLMProvider, LLMResponse, Usage, estimate_cost
from surveyflow.llm.errors import (
    AuthenticationError,
    ContextLengthError,
    InvalidModelError,
    InvalidResponseError,
    LLMError,
    LLMTimeoutError,
    RateLimitError,
)
from surveyflow.llm.presets import PROVIDER_PRESETS


class OpenAICompatibleProvider(BaseLLMProvider):
    def _base(self) -> str:
        base = self.profile.base_url or PROVIDER_PRESETS.get(
            self.profile.provider, {}).get("base_url")
        if not base:
            raise InvalidModelError("base_url 未配置")
        return base.rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.profile.api_key and self.profile.api_key.get_secret_value():
            headers["Authorization"] = (
                "Bearer " + self.profile.api_key.get_secret_value())
        return headers

    async def _request(self, method: str, path: str,
                       json_body: dict | None = None) -> dict:
        try:
            async with httpx.AsyncClient(timeout=self.profile.timeout) as client:
                resp = await client.request(
                    method, self._base() + path, headers=self._headers(),
                    json=json_body)
        except httpx.TimeoutException as e:
            raise LLMTimeoutError("请求超时") from e
        except httpx.HTTPError as e:
            raise InvalidResponseError(f"网络错误: {type(e).__name__}") from e
        if resp.status_code in (401, 403):
            raise AuthenticationError("认证失败，请检查 API Key（已脱敏）")
        if resp.status_code == 404:
            raise InvalidModelError("模型或端点不存在 (404)")
        if resp.status_code == 429:
            raise RateLimitError("触发速率限制 (429)")
        if resp.status_code == 400 and "context" in resp.text.lower():
            raise ContextLengthError("超出上下文长度")
        if resp.status_code >= 400:
            raise InvalidResponseError(f"上游错误 HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError as e:
            raise InvalidResponseError("上游返回非 JSON") from e

    async def generate(self, prompt: str, system: str | None = None,
                       **kwargs: Any) -> LLMResponse:
        messages = ([{"role": "system", "content": system}] if system else [])
        messages.append({"role": "user", "content": prompt})
        body: dict[str, Any] = {
            "model": kwargs.get("model", self.profile.model),
            "messages": messages,
            "temperature": kwargs.get("temperature", self.profile.temperature),
            "top_p": self.profile.top_p,
            "max_tokens": kwargs.get("max_tokens", self.profile.max_tokens),
        }
        if kwargs.get("json_mode") and self.profile.structured_mode == "json":
            body["response_format"] = {"type": "json_object"}
        data = await self._request("POST", "/chat/completions", body)
        try:
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise InvalidResponseError("响应缺少 choices[0].message.content") from e
        raw_usage = data.get("usage") or {}
        pt = int(raw_usage.get("prompt_tokens") or self.estimate_tokens(prompt))
        ct = int(raw_usage.get("completion_tokens") or self.estimate_tokens(text))
        usage = Usage(prompt_tokens=pt, completion_tokens=ct, requests=1,
                      cost_usd=estimate_cost(self.profile, pt, ct))
        self._usage.add(usage)
        # Strip anything that could echo credentials before returning raw.
        safe_raw = {k: v for k, v in data.items() if k not in ("headers",)}
        return LLMResponse(text=text, usage=usage, raw=safe_raw,
                           finish_reason=choice.get("finish_reason"))

    async def generate_structured(self, prompt: str, schema: dict | None = None,
                                  system: str | None = None, **kwargs: Any) -> Any:
        from surveyflow.llm.base import parse_json_response
        from surveyflow.llm.errors import SchemaValidationError
        resp = await self.generate(
            prompt + "\n只输出合法 JSON，不要 Markdown 代码块。",
            system=system, json_mode=True, **kwargs)
        try:
            data = parse_json_response(resp.text)
        except InvalidResponseError:
            # One structured-repair attempt, then give up loudly.
            repair = await self.generate(
                "把下面内容修复为合法 JSON，只输出 JSON：\n" + resp.text[:4000],
                json_mode=True)
            data = parse_json_response(repair.text)
        if schema:
            missing = [k for k in schema.get("required", [])
                       if not isinstance(data, dict) or k not in data]
            if missing:
                raise SchemaValidationError(f"结构化输出缺少字段: {missing}")
        return data

    async def list_models(self) -> list[str]:
        data = await self._request("GET", "/models")
        return [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]

    async def test_connection(self) -> dict[str, Any]:
        try:
            models = await self.list_models()
            return {"ok": True, "provider": self.profile.provider,
                    "model": self.profile.model, "models": models[:50],
                    "verified": True}
        except LLMError as e:
            return {"ok": False, "provider": self.profile.provider,
                    "model": self.profile.model, "error_code": e.code,
                    "message": str(e), "verified": False}
