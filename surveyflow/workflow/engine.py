"""Batch generation engine + workflow state machine.

Features: asyncio + Semaphore concurrency, pause/resume/cancel, per-sample
retry with exponential backoff on 429, budget pause, resume-from-completed
indices (断点续跑), unique sample persistence via callback, progress events.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Any

from surveyflow.llm.base import BaseLLMProvider
from surveyflow.llm.errors import BudgetExceededError, LLMError, RateLimitError
from surveyflow.schemas.models import Answer, Sample, Survey, TaskConfig
from surveyflow.validation.validator import repair_answers, validate_sample


class WorkflowStage(StrEnum):
    IMPORT = "IMPORT"
    PARSE = "PARSE"
    REVIEW = "REVIEW"
    CONFIGURE = "CONFIGURE"
    PLAN = "PLAN"
    ESTIMATE = "ESTIMATE"
    GENERATE = "GENERATE"
    VALIDATE = "VALIDATE"
    PERSIST = "PERSIST"
    FREEZE = "FREEZE"
    ANALYZE = "ANALYZE"
    REPORT = "REPORT"
    EXPORT = "EXPORT"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


_STAGE_ORDER = [s for s in WorkflowStage
                if s not in (WorkflowStage.FAILED, WorkflowStage.CANCELLED)]


class Orchestrator:
    """Simplified runnable state machine over the pipeline stages."""

    def __init__(self) -> None:
        self.stage = WorkflowStage.IMPORT
        self.history: list[dict[str, Any]] = [
            {"stage": self.stage.value, "at": time.time()}]

    def advance(self, target: WorkflowStage | None = None) -> WorkflowStage:
        if target is None:
            idx = _STAGE_ORDER.index(self.stage)
            if idx + 1 >= len(_STAGE_ORDER):
                raise ValueError("已是最后阶段")
            target = _STAGE_ORDER[idx + 1]
        if target in (WorkflowStage.FAILED, WorkflowStage.CANCELLED):
            pass
        elif _STAGE_ORDER.index(target) < _STAGE_ORDER.index(self.stage):
            raise ValueError(f"不能从 {self.stage} 回退到 {target}")
        self.stage = target
        self.history.append({"stage": target.value, "at": time.time()})
        return self.stage

    def fail(self) -> None:
        self.advance(WorkflowStage.FAILED)

    def cancel(self) -> None:
        self.advance(WorkflowStage.CANCELLED)


class TaskStatus(StrEnum):
    draft = "draft"
    queued = "queued"
    running = "running"
    paused = "paused"
    validating = "validating"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


PersistFn = Callable[[Sample, int], Awaitable[None] | None]
EventFn = Callable[[dict[str, Any]], Awaitable[None] | None]


class BatchEngine:
    def __init__(self, survey: Survey, config: TaskConfig,
                 provider: BaseLLMProvider,
                 persist: PersistFn | None = None,
                 on_event: EventFn | None = None,
                 completed_indices: set[int] | None = None,
                 task_id: str = "", keep_samples: bool = True):
        self.survey = survey
        self.config = config
        self.provider = provider
        self.persist = persist
        self.on_event = on_event
        self.completed: set[int] = set(completed_indices or set())
        self.task_id = task_id or uuid.uuid4().hex[:12]
        self.status = TaskStatus.draft
        # keep_samples=False for DB-backed runs: samples live in the DB,
        # retaining 10k+ Sample objects in RAM is pure overhead.
        self.keep_samples = keep_samples
        self.samples: list[Sample] = []
        self.events: list[dict[str, Any]] = []
        self.failed: dict[int, str] = {}
        self._pause = asyncio.Event()
        self._pause.set()  # set = running
        self._cancelled = False
        self._seen_sample_ids: set[str] = set()
        self.orchestrator = Orchestrator()

    # -- controls ------------------------------------------------------
    def pause(self) -> None:
        if self.status == TaskStatus.running:
            self.status = TaskStatus.paused
            self._pause.clear()
            self._emit_sync("paused")

    def resume(self) -> None:
        if self.status == TaskStatus.paused:
            self.status = TaskStatus.running
            self._pause.set()
            self._emit_sync("resumed")

    def cancel(self) -> None:
        self._cancelled = True
        self._pause.set()
        if self.status in (TaskStatus.running, TaskStatus.paused,
                           TaskStatus.queued):
            self.status = TaskStatus.cancelled
            self._emit_sync("cancelled")

    @property
    def progress(self) -> dict[str, Any]:
        total = self.config.sample_count
        done = len(self.completed)
        return {"task_id": self.task_id, "status": self.status.value,
                "total": total, "completed": done,
                "failed": len(self.failed),
                "percent": round(done / total * 100, 2) if total else 100.0,
                "usage": self.provider.get_usage().to_dict()}

    def _emit_sync(self, kind: str, **extra: Any) -> dict[str, Any]:
        event = {"type": kind, "task_id": self.task_id, "at": time.time(),
                 **self.progress, **extra}
        event["status"] = self.status.value
        self.events.append(event)
        return event

    async def _emit(self, kind: str, **extra: Any) -> None:
        event = self._emit_sync(kind, **extra)
        if self.on_event:
            result = self.on_event(event)
            if asyncio.iscoroutine(result):
                await result

    def _check_budget(self) -> None:
        budget = self.config.budget
        if not budget.enabled or budget.max_cost_usd is None:
            return
        cost = self.provider.get_usage().cost_usd
        if cost is not None and cost >= budget.max_cost_usd:
            raise BudgetExceededError(
                f"已达预算上限 ${budget.max_cost_usd}（已用 ${cost:.4f}），任务暂停")

    async def _one(self, index: int, semaphore: asyncio.Semaphore) -> None:
        if index in self.completed:
            return
        async with semaphore:
            await self._pause.wait()
            if self._cancelled:
                return
            self._check_budget()
            last_error: Exception | None = None
            for attempt in range(self.config.max_retries + 1):
                try:
                    raw = await self.provider.generate_answers(
                        self.survey, self.config, index)
                    break
                except RateLimitError as e:
                    last_error = e
                    await asyncio.sleep(min(30.0, 0.5 * (2 ** attempt)))
                except LLMError as e:
                    last_error = e
                    if not e.retryable:
                        raise
                    await asyncio.sleep(min(10.0, 0.25 * (2 ** attempt)))
            else:
                raise last_error or RuntimeError("generation failed")
            answers, repairs = repair_answers(self.survey, raw)
            sample = Sample(
                sample_id=f"sample_{self.task_id}_{index}",
                source="synthetic", survey_id=self.survey.id,
                survey_version=self.survey.version,
                answers=[Answer(question_id=q.id, type=q.type,
                                value=answers[q.id])
                         for q in sorted(self.survey.questions,
                                         key=lambda x: x.index)
                         if q.id in answers],
                metadata={"sample_index": index, "seed": self.config.random_seed,
                          "provider": self.provider.profile.provider,
                          "model": self.provider.profile.model,
                          "repairs": repairs})
            validate_sample(self.survey, sample,
                            self.config.subjective_max_length)
            if sample.sample_id in self._seen_sample_ids:
                return  # unique persistence guard
            self._seen_sample_ids.add(sample.sample_id)
            if self.persist:
                result = self.persist(sample, index)
                if asyncio.iscoroutine(result):
                    await result
            if self.keep_samples:
                self.samples.append(sample)
            self.completed.add(index)
            self.failed.pop(index, None)

    async def run(self) -> dict[str, Any]:
        self.status = TaskStatus.running
        self._cancelled = False
        self.orchestrator.stage = WorkflowStage.GENERATE
        await self._emit("started")
        semaphore = asyncio.Semaphore(max(1, self.config.concurrency))
        indices = [i for i in range(self.config.sample_count)
                   if i not in self.completed]
        # Process in batches so pause/cancel/budget are honoured promptly.
        try:
            for start in range(0, len(indices), max(1, self.config.batch_size)):
                if self._cancelled:
                    break
                await self._pause.wait()
                if self._cancelled:
                    break
                self._check_budget()
                batch = indices[start:start + max(1, self.config.batch_size)]
                results = await asyncio.gather(
                    *(self._one(i, semaphore) for i in batch),
                    return_exceptions=True)
                for i, res in zip(batch, results, strict=False):
                    if isinstance(res, BudgetExceededError):
                        raise res
                    if isinstance(res, Exception):
                        self.failed[i] = f"{type(res).__name__}: {res}"
                await self._emit("progress")
        except BudgetExceededError as e:
            self.status = TaskStatus.paused
            self._pause.clear()
            await self._emit("budget_paused", message=str(e))
            return self.progress
        if self._cancelled:
            self.status = TaskStatus.cancelled
            await self._emit("cancelled")
        elif self.failed and not self.completed:
            self.status = TaskStatus.failed
            await self._emit("failed", failed=self.failed)
        else:
            self.status = TaskStatus.completed
            self.orchestrator.advance(WorkflowStage.VALIDATE)
            self.orchestrator.advance(WorkflowStage.PERSIST)
            await self._emit("completed")
        return self.progress

    async def retry_failed(self) -> dict[str, Any]:
        """Re-run only failed / missing indices (断点续跑)."""
        self.failed.clear()
        self._pause.set()
        return await self.run()
