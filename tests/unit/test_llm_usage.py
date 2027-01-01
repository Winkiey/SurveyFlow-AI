"""Provider usage 解析/汇总：mock HTTP 返回带 usage，验证真实消耗被记录。"""
import asyncio

import httpx
import pytest

from surveyflow.llm import create_provider
from surveyflow.llm.openai_compatible import OpenAICompatibleProvider
from surveyflow.schemas.models import ModelProfile


def _profile(provider="deepseek", model="deepseek-flash"):
    return ModelProfile(id="p1", name="t", provider=provider, model=model,
                        base_url="https://api.deepseek.com/v1",
                        api_key="sk-test-not-real")


def _fake_client_factory(calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"answers": {}}'},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1234, "completion_tokens": 567,
                      "total_tokens": 1801},
        })
    transport = httpx.MockTransport(handler)

    class FakeAsyncClient(httpx.AsyncClient):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    return FakeAsyncClient


def test_openai_compatible_parses_and_accumulates_usage(monkeypatch):
    calls = []
    monkeypatch.setattr(httpx, "AsyncClient", _fake_client_factory(calls))
    provider = OpenAICompatibleProvider(_profile())

    async def run():
        r1 = await provider.generate("prompt one")
        r2 = await provider.generate("prompt two")
        return r1, r2

    r1, r2 = asyncio.run(run())
    assert r1.usage.prompt_tokens == 1234
    assert r1.usage.completion_tokens == 567
    total = provider.get_usage()
    assert total.prompt_tokens == 2468
    assert total.completion_tokens == 1134
    assert total.requests == 2
    assert len(calls) == 2
    assert str(calls[0].url) == "https://api.deepseek.com/v1/chat/completions"


def test_no_silent_mock_fallback_for_real_provider():
    provider = create_provider(_profile())
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.profile.provider == "deepseek"


def test_usage_missing_in_response_falls_back_to_estimate(monkeypatch):
    def handler(request):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "hello"},
                         "finish_reason": "stop"}]})
    transport = httpx.MockTransport(handler)

    class FakeAsyncClient(httpx.AsyncClient):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    provider = OpenAICompatibleProvider(_profile())
    resp = asyncio.run(provider.generate("你好世界这是一个提示"))
    assert resp.usage.prompt_tokens > 0
    assert resp.usage.requests == 1


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
