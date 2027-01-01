"""Thin agent roles over the core services (no duplicated business logic)."""
from __future__ import annotations

from typing import Any

from surveyflow.llm.base import BaseLLMProvider
from surveyflow.rules.parser import parse_natural_language, validate_config
from surveyflow.schemas.models import Survey, TaskConfig
from surveyflow.validation.validator import validate_sample
from surveyflow.workflow.engine import BatchEngine


class RequirementAgent:
    def run(self, text: str) -> dict[str, Any]:
        return parse_natural_language(text)


class PlannerAgent:
    def run(self, config: TaskConfig, survey: Survey) -> dict[str, Any]:
        check = validate_config(config, survey)
        batches = -(-config.sample_count // max(1, config.batch_size))
        return {"valid": check["valid"], "issues": check["issues"],
                "batches": batches,
                "estimated_requests": config.sample_count}


class GenerationAgent:
    def __init__(self, provider: BaseLLMProvider):
        self.provider = provider

    def engine(self, survey: Survey, config: TaskConfig, **kwargs: Any) -> BatchEngine:
        return BatchEngine(survey, config, self.provider, **kwargs)


class ValidationAgent:
    def run(self, survey: Survey, samples: list) -> dict[str, Any]:
        valid = sum(1 for s in samples if validate_sample(survey, s).validation.valid)
        return {"total": len(samples), "valid": valid,
                "invalid": len(samples) - valid}


__all__ = ["RequirementAgent", "PlannerAgent", "GenerationAgent", "ValidationAgent"]
