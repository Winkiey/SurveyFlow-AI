"""Survey adapters. Adapters only *parse* user-provided material.

No adapter submits answers to third-party surveys or bypasses login walls,
captchas or anti-abuse mechanisms. Authorized submission exists only for the
local test survey (localhost) behind an explicit flag.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from surveyflow.parsers.core import parse_csv, parse_excel, parse_html, parse_json, parse_text
from surveyflow.schemas.models import Question, Survey


class BaseSurveyAdapter(ABC):
    name = "base"

    @abstractmethod
    def can_handle(self, source: Any) -> bool: ...

    @abstractmethod
    def load(self, source: Any) -> Any: ...

    @abstractmethod
    def parse(self, raw: Any) -> Survey: ...

    def extract_questions(self, survey: Survey) -> list[Question]:
        return survey.questions

    def extract_constraints(self, survey: Survey) -> dict[str, Any]:
        return {q.id: {"required": q.required, "min_select": q.min_select,
                       "max_select": q.max_select, "min_value": q.min_value,
                       "max_value": q.max_value, "scale_min": q.scale_min,
                       "scale_max": q.scale_max}
                for q in survey.questions}

    def extract_logic(self, survey: Survey) -> dict[str, Any]:
        return {q.id: {"visibility_conditions": q.visibility_conditions,
                       "skip_logic": [r.model_dump(mode="json") for r in q.skip_logic]}
                for q in survey.questions
                if q.visibility_conditions or q.skip_logic}

    def validate(self, survey: Survey) -> dict[str, Any]:
        issues = []
        if not survey.questions:
            issues.append({"code": "no_questions", "message": "未解析到任何题目"})
        for q in survey.questions:
            if q.parse_status.value != "confirmed":
                issues.append({"code": "needs_review", "question_id": q.id,
                               "message": f"题目待确认: {q.title}"})
            if q.type.value in ("single_choice", "multiple_choice", "dropdown",
                                "ranking") and len(q.options) < 2:
                issues.append({"code": "few_options", "question_id": q.id,
                               "message": "选择题选项少于 2 个"})
        return {"valid": not any(i["code"] == "no_questions" for i in issues),
                "issues": issues, "question_count": len(survey.questions)}

    def preview(self, survey: Survey) -> dict[str, Any]:
        return {"title": survey.title, "source": survey.source,
                "question_count": len(survey.questions),
                "questions": [{"id": q.id, "type": q.type.value, "title": q.title,
                               "required": q.required,
                               "parse_status": q.parse_status.value,
                               "option_count": len(q.options)}
                              for q in survey.questions],
                "validation": self.validate(survey)}

    def close(self) -> None:
        return None

    def import_survey(self, source: Any) -> Survey:
        return self.parse(self.load(source))


def _read(source: Any) -> bytes:
    if isinstance(source, bytes):
        return source
    if isinstance(source, (str, Path)) and Path(str(source)).exists():
        return Path(str(source)).read_bytes()
    return str(source).encode("utf-8")


class JSONAdapter(BaseSurveyAdapter):
    name = "json"

    def can_handle(self, source: Any) -> bool:
        return isinstance(source, dict) or str(source).strip().startswith(("{", "[")) \
            or str(source).lower().endswith(".json")

    def load(self, source: Any) -> Any:
        return source if isinstance(source, dict) else _read(source)

    def parse(self, raw: Any) -> Survey:
        return parse_json(raw)


class TextAdapter(BaseSurveyAdapter):
    name = "text"

    def can_handle(self, source: Any) -> bool:
        return isinstance(source, str) and not source.strip().startswith(("<", "{"))

    def load(self, source: Any) -> str:
        return _read(source).decode("utf-8", errors="replace")

    def parse(self, raw: str) -> Survey:
        return parse_text(raw)


class HTMLAdapter(BaseSurveyAdapter):
    name = "html"

    def can_handle(self, source: Any) -> bool:
        s = str(source).strip().lower()
        return s.startswith("<") or s.endswith((".html", ".htm"))

    def load(self, source: Any) -> bytes:
        return _read(source)

    def parse(self, raw: bytes) -> Survey:
        return parse_html(raw)


class ExcelAdapter(BaseSurveyAdapter):
    name = "excel"

    def can_handle(self, source: Any) -> bool:
        return str(source).lower().endswith((".xlsx", ".xlsm")) or isinstance(source, bytes)

    def load(self, source: Any) -> bytes:
        return _read(source)

    def parse(self, raw: bytes) -> Survey:
        return parse_excel(raw)


class CSVAdapter(BaseSurveyAdapter):
    name = "csv"

    def can_handle(self, source: Any) -> bool:
        return str(source).lower().endswith(".csv")

    def load(self, source: Any) -> bytes:
        return _read(source)

    def parse(self, raw: bytes) -> Survey:
        return parse_csv(raw)


class LocalFileAdapter(BaseSurveyAdapter):
    """Dispatch by file extension for local files the user provides."""
    name = "local"

    def can_handle(self, source: Any) -> bool:
        return isinstance(source, (str, Path)) and Path(str(source)).exists()

    def load(self, source: Any) -> tuple[str, bytes]:
        path = Path(str(source))
        return path.suffix.lower(), path.read_bytes()

    def parse(self, raw: tuple[str, bytes]) -> Survey:
        suffix, data = raw
        if suffix == ".json":
            return parse_json(data)
        if suffix in (".xlsx", ".xlsm"):
            return parse_excel(data)
        if suffix == ".csv":
            return parse_csv(data)
        if suffix in (".html", ".htm"):
            return parse_html(data)
        return parse_text(data.decode("utf-8", errors="replace"))


class WJXAdapter(BaseSurveyAdapter):
    """问卷星 (WJX) *preview-page HTML* parser — UNVERIFIED against the live
    platform. It only parses HTML the user supplies (their own authorized
    preview/export). It never fetches, logs in, submits, or bypasses any
    anti-abuse mechanism."""
    name = "wjx"
    verified = False

    def can_handle(self, source: Any) -> bool:
        s = str(source)
        return "wjx.cn" in s or "wenjuan" in s or "div_question" in s

    def load(self, source: Any) -> bytes:
        if isinstance(source, str) and source.startswith(("http://", "https://")):
            raise PermissionError(
                "WJX adapter 不抓取远程页面：请粘贴/上传您有权使用的预览页 HTML")
        return _read(source)

    def parse(self, raw: bytes) -> Survey:
        survey = parse_html(raw, source="wjx_preview")
        survey.metadata.update({"adapter": "wjx", "verified": False,
                                "note": "UNVERIFIED: 仅解析用户提供的预览页 HTML 结构，"
                                        "未验证真实平台能力，绝不提交/绕过"})
        return survey


class AuthorizedTestAdapter(BaseSurveyAdapter):
    """Interface for authorized testing against a survey the user owns.

    Implementations must refuse non-localhost targets unless the user has
    explicitly authorized their own survey, and must default to dry-run.
    """
    name = "authorized_test"

    def __init__(self, base_url: str, authorized: bool = False,
                 dry_run: bool = True):
        self.base_url = base_url
        self.authorized = authorized
        self.dry_run = dry_run

    def can_handle(self, source: Any) -> bool:
        return str(source).startswith(self.base_url)

    def load(self, source: Any) -> Any:
        return source

    def parse(self, raw: Any) -> Survey:
        raise NotImplementedError

    def assert_allowed(self, url: str) -> None:
        host = urlparse(url).hostname or ""
        if host in ("localhost", "127.0.0.1", "::1"):
            return
        if not self.authorized:
            raise PermissionError(
                "拒绝非 localhost 目标：需要用户对自有问卷的显式授权")


def get_adapter(source: Any) -> BaseSurveyAdapter:
    for cls in (WJXAdapter, LocalFileAdapter, JSONAdapter, HTMLAdapter,
                ExcelAdapter, CSVAdapter, TextAdapter):
        adapter = cls()
        if adapter.can_handle(source):
            return adapter
    return TextAdapter()


def survey_to_json(survey: Survey) -> str:
    return json.dumps(survey.model_dump(mode="json"), ensure_ascii=False, indent=2)
