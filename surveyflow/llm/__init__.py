from surveyflow.llm.base import BaseLLMProvider, LLMResponse, Usage, parse_json_response
from surveyflow.llm.errors import *  # noqa: F401,F403
from surveyflow.llm.mock import MockProvider
from surveyflow.llm.openai_compatible import OpenAICompatibleProvider
from surveyflow.llm.presets import PROVIDER_PRESETS
from surveyflow.schemas.models import ModelProfile


def create_provider(profile: ModelProfile) -> BaseLLMProvider:
    if profile.provider == "mock":
        return MockProvider(profile)
    return OpenAICompatibleProvider(profile)


__all__ = ["BaseLLMProvider", "LLMResponse", "Usage", "MockProvider",
           "OpenAICompatibleProvider", "PROVIDER_PRESETS", "create_provider",
           "parse_json_response"]
