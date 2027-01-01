"""SurveyFlow AI FastAPI backend.

Local-first: binds 127.0.0.1:8000 by default, CORS limited to localhost,
unified {data, error, request_id} envelope, API keys never echoed.
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import hmac
import io
import json
import os
import uuid
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import SecretStr
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

import surveyflow
from backend.app import models as dbm
from backend.app.migrate import run_migrations
from backend.app.secrets import MasterKeyError, SecretBox
from backend.app.security import SecurityError, check_upload, escape_html, validate_public_url
from surveyflow.adapters.base import WJXAdapter, get_adapter
from surveyflow.llm import PROVIDER_PRESETS, create_provider
from surveyflow.parsers.core import (
    csv_template,
    excel_template_bytes,
    parse_csv,
    parse_excel,
    parse_html,
    parse_json,
    parse_text,
)
from surveyflow.rules.parser import parse_natural_language, validate_config
from surveyflow.schemas.models import (
    Answer,
    ModelProfile,
    Sample,
    Survey,
    TaskConfig,
)
from surveyflow.validation.validator import validate_sample
from surveyflow.workflow.engine import BatchEngine

API = "/api/v1"
MOCK_PROFILE_ID = "mock-default"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def ok(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse({"data": data, "error": None}, status_code=status)


def paginate(items: list, page: int, page_size: int, total: int) -> dict:
    return {"items": items, "total": total, "page": page,
            "page_size": page_size, "pages": -(-total // page_size) if page_size else 0}


def create_app(database_url: str | None = None,
               data_dir: str | Path | None = None,
               access_password: str | None = None,
               serve_frontend: bool | None = None,
               frontend_dist: str | Path | None = None) -> FastAPI:
    data_path = Path(data_dir or os.environ.get("SURVEYFLOW_DATA_DIR", "data"))
    data_path.mkdir(parents=True, exist_ok=True)
    url = database_url or os.environ.get(
        "SURVEYFLOW_DATABASE_URL", f"sqlite:///{data_path / 'surveyflow.db'}")
    engine = create_engine(url, connect_args={"check_same_thread": False}
                           if url.startswith("sqlite") else {})
    if url.startswith("sqlite") and ":memory:" not in url:
        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # WAL: faster commits/reads
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()
    run_migrations(url)  # Alembic upgrade head (legacy DBs are stamped)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    app = FastAPI(title="SurveyFlow AI", version=surveyflow.__version__)
    app.state.SessionLocal = SessionLocal
    app.state.data_dir = data_path
    secret_box = SecretBox(data_path)
    app.state.secret_box = secret_box
    app.state.engines: dict[str, BatchEngine] = {}
    app.state.async_tasks: dict[str, asyncio.Task] = {}
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
        allow_methods=["*"], allow_headers=["*"])

    # Optional access-password gate for public deployments. Unset = local
    # behavior unchanged. Password itself is never logged or echoed; the
    # cookie carries an HMAC token derived from it.
    _access_pw = access_password if access_password is not None else os.environ.get(
        "SURVEYFLOW_ACCESS_PASSWORD") or None
    _access_token = (hmac.new(_access_pw.encode(), b"surveyflow-access",
                               hashlib.sha256).hexdigest() if _access_pw else None)
    app.state.access_password_required = bool(_access_pw)

    def _authed(request: Request) -> bool:
        if not _access_pw:
            return True
        header_pw = request.headers.get("x-access-password") or ""
        if header_pw and hmac.compare_digest(header_pw, _access_pw):
            return True
        cookie = request.cookies.get("sf_access") or ""
        return bool(cookie) and hmac.compare_digest(cookie, _access_token or "")

    @app.middleware("http")
    async def access_gate_mw(request: Request, call_next):
        path = request.url.path
        if (_access_pw and path.startswith(API + "/")
                and path not in (API + "/health", API + "/auth/login",
                                 API + "/auth/status")
                and not _authed(request)):
            return JSONResponse(
                {"data": None,
                 "error": {"code": "unauthorized",
                           "message": "access password required"},
                 "request_id": getattr(request.state, "request_id", None)},
                status_code=401)
        return await call_next(request)

    @app.get(API + "/auth/status")
    def auth_status(request: Request):
        return ok({"auth_required": bool(_access_pw),
                   "authenticated": _authed(request)})

    @app.post(API + "/auth/login")
    async def auth_login(request: Request):
        if not _access_pw:
            return ok({"auth_required": False, "authenticated": True})
        try:
            body = await request.json()
        except Exception:
            body = {}
        supplied = str((body or {}).get("password") or "")
        if not supplied or not hmac.compare_digest(supplied, _access_pw):
            raise ApiError(401, "unauthorized", "wrong access password")
        resp = ok({"auth_required": True, "authenticated": True})
        resp.set_cookie("sf_access", _access_token, max_age=30 * 24 * 3600,
                        httponly=True, samesite="lax", path="/")
        return resp

    @app.middleware("http")
    async def request_id_mw(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["x-request-id"] = rid
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        return JSONResponse(
            {"data": None, "error": {"code": exc.code, "message": exc.message},
             "request_id": getattr(request.state, "request_id", None)},
            status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            {"data": None, "error": {"code": "http_error", "message": str(exc.detail)},
             "request_id": getattr(request.state, "request_id", None)},
            status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            {"data": None, "error": {"code": "validation_error",
                                     "message": "请求参数校验失败",
                                     "details": json.loads(json.dumps(
                                         exc.errors(), default=str))},
             "request_id": getattr(request.state, "request_id", None)},
            status_code=422)

    def db() -> Session:
        return SessionLocal()

    # ------------------------------------------------------------- seeding
    with db() as s:
        # Migrate legacy plaintext API keys to encrypted-at-rest form.
        migrated = 0
        for row in s.scalars(select(dbm.ModelProfileRow)).all():
            if row.api_key and not SecretBox.is_encrypted(row.api_key):
                row.api_key = secret_box.encrypt(row.api_key)
                migrated += 1
        if migrated:
            s.commit()
        if not s.get(dbm.ModelProfileRow, MOCK_PROFILE_ID):
            profile = ModelProfile(id=MOCK_PROFILE_ID, name="Mock (offline, 无需 Key)")
            s.add(dbm.ModelProfileRow(
                id=profile.id, name=profile.name, provider="mock",
                model=profile.model, api_key=None, data=profile.storage_dict()))
            s.commit()

    # ------------------------------------------------------------- helpers
    def profile_from_row(row: dbm.ModelProfileRow) -> ModelProfile:
        data = dict(row.data or {})
        data["id"] = row.id
        profile = ModelProfile.model_validate(data)
        if row.api_key:
            try:
                profile.api_key = SecretStr(secret_box.decrypt(row.api_key))
            except MasterKeyError as exc:
                raise ApiError(500, "master_key_error", str(exc)) from exc
        return profile

    def resolve_profile(s: Session, profile_id: str | None) -> ModelProfile:
        row = s.get(dbm.ModelProfileRow, profile_id or MOCK_PROFILE_ID)
        if row is None:
            row = s.get(dbm.ModelProfileRow, MOCK_PROFILE_ID)
        return profile_from_row(row)

    def survey_dict(row: dbm.SurveyRow) -> dict:
        return row.data

    def save_survey(s: Session, survey: Survey, changelog: str = "") -> dbm.SurveyRow:
        row = s.get(dbm.SurveyRow, survey.id)
        data = survey.model_dump(mode="json")
        if row is None:
            row = dbm.SurveyRow(id=survey.id, title=survey.title,
                                source=survey.source, version=survey.version,
                                data=data)
            s.add(row)
        else:
            row.title, row.source, row.version, row.data = (
                survey.title, survey.source, survey.version, data)
        s.add(dbm.SurveyVersionRow(survey_id=survey.id, version=survey.version,
                                   changelog=changelog, snapshot=data))
        s.commit()
        return row

    def get_survey_or_404(s: Session, survey_id: str) -> dbm.SurveyRow:
        row = s.get(dbm.SurveyRow, survey_id)
        if row is None:
            raise ApiError(404, "survey_not_found", "问卷不存在")
        return row

    def get_task_or_404(s: Session, task_id: str) -> dbm.TaskRow:
        row = s.get(dbm.TaskRow, task_id)
        if row is None:
            raise ApiError(404, "task_not_found", "任务不存在")
        return row

    def usage_summary(s: Session, task_id: str) -> dict:
        """任务级 token 汇总（llm_usage 逐次运行记录求和）。

        无记录（历史任务/未运行）recorded=False、总量 None，前端显示
        「未记录」，绝不编造 0；纯 Mock 显示 0 并标 offline 不计费。
        provider/model 取实际调用记录，暴露真实执行方。
        """
        rows = s.scalars(select(dbm.LLMUsageRow).where(
            dbm.LLMUsageRow.task_id == task_id).order_by(
            dbm.LLMUsageRow.id)).all()
        if not rows:
            return {"recorded": False, "provider": None, "model": None,
                    "prompt_tokens": None, "completion_tokens": None,
                    "total_tokens": None, "requests": None,
                    "cost_usd": None, "offline": False}
        offline = all(r.provider == "mock" for r in rows)
        prompt = sum(r.prompt_tokens or 0 for r in rows)
        completion = sum(r.completion_tokens or 0 for r in rows)
        costs = [r.cost_usd for r in rows if r.cost_usd is not None]
        return {"recorded": True, "provider": rows[-1].provider,
                "model": rows[-1].model,
                "prompt_tokens": 0 if offline else prompt,
                "completion_tokens": 0 if offline else completion,
                "total_tokens": 0 if offline else prompt + completion,
                "requests": sum(r.requests or 0 for r in rows),
                "cost_usd": 0.0 if offline else (
                    sum(costs) if len(costs) == len(rows) else None),
                "offline": offline}

    def task_dict(row: dbm.TaskRow, s: Session | None = None) -> dict:
        usage = usage_summary(s, row.id) if s is not None else {
            "recorded": False, "provider": None, "model": None,
            "prompt_tokens": None, "completion_tokens": None,
            "total_tokens": None, "requests": None, "cost_usd": None,
            "offline": False}
        snapshot_model = (row.config_snapshot or {}).get("model") or {}
        return {"id": row.id, "survey_id": row.survey_id, "name": row.name,
                "status": row.status, "config": row.config,
                "total": row.total, "completed": row.completed,
                "failed": row.failed, "error": row.error,
                "percent": round(row.completed / row.total * 100, 2) if row.total else 0,
                "source": "synthetic",
                # 实际 provider/model：有用量记录以记录为准（防静默 fallback
                # 假装真模型），无记录回退创建时快照并标 usage 未记录。
                "provider": usage["provider"] or snapshot_model.get("provider"),
                "model": usage["model"] or snapshot_model.get("model"),
                "usage": usage,
                "total_tokens": usage["total_tokens"],
                "prompt_tokens": usage["prompt_tokens"],
                "completion_tokens": usage["completion_tokens"],
                "call_count": usage["requests"],
                "cost_usd": usage["cost_usd"],
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None}

    def parse_by_format(fmt: str, content: bytes, title: str | None = None) -> Survey:
        fmt = fmt.lower().lstrip(".")
        if fmt == "json":
            return parse_json(content)
        if fmt in ("xlsx", "xlsm", "excel"):
            return parse_excel(content, title or "Excel 导入问卷")
        if fmt == "csv":
            return parse_csv(content, title or "CSV 导入问卷")
        if fmt in ("html", "htm"):
            return parse_html(content, title)
        if fmt in ("txt", "text", "md"):
            return parse_text(content.decode("utf-8", errors="replace"),
                              title or "粘贴导入问卷")
        if fmt == "wjx":
            return WJXAdapter().parse(content)
        raise ApiError(400, "unsupported_format", f"不支持的格式: {fmt}")

    # -------------------------------------------------------- health/misc
    @app.get(f"{API}/health")
    @app.get("/health")
    def health():
        return ok({"status": "ok", "version": surveyflow.__version__,
                   "synthetic_data_notice": "所有生成样本均为合成数据 source=synthetic"})

    @app.get(f"{API}/version")
    def version():
        return ok({"version": surveyflow.__version__, "api": "v1"})

    @app.get(f"{API}/settings")
    def get_settings():
        with db() as s:
            rows = s.scalars(select(dbm.SystemSettingRow)).all()
            settings = {r.key: r.value for r in rows}
        settings.setdefault("language", "zh-CN")
        settings.setdefault("default_model_profile_id", MOCK_PROFILE_ID)
        return ok(settings)

    @app.patch(f"{API}/settings")
    async def patch_settings(request: Request):
        body = await request.json()
        if not isinstance(body, dict):
            raise ApiError(400, "invalid_body", "settings 必须是对象")
        for key in body:
            if any(x in key.lower() for x in ("api_key", "password", "secret")):
                raise ApiError(400, "secret_in_settings",
                               "密钥不得存入普通设置，请用模型配置")
        with db() as s:
            for key, value in body.items():
                row = s.get(dbm.SystemSettingRow, key)
                if row is None:
                    s.add(dbm.SystemSettingRow(key=key, value=value))
                else:
                    row.value = value
            s.commit()
        return get_settings()

    # ------------------------------------------------------------- models
    @app.get(f"{API}/models/presets")
    def model_presets():
        return ok(PROVIDER_PRESETS)

    @app.get(f"{API}/models")
    def list_models(page: int = 1, page_size: int = 50):
        with db() as s:
            rows = s.scalars(select(dbm.ModelProfileRow)).all()
            items = [profile_from_row(r).public_dict() for r in rows]
        return ok(paginate(items[(page - 1) * page_size:page * page_size],
                           page, page_size, len(items)))

    @app.post(f"{API}/models", status_code=201)
    async def create_model(request: Request):
        body = await request.json()
        profile = ModelProfile.model_validate(body)
        preset = PROVIDER_PRESETS.get(profile.provider, {})
        if not profile.base_url and preset.get("base_url"):
            profile.base_url = preset["base_url"]
        with db() as s:
            if s.get(dbm.ModelProfileRow, profile.id):
                raise ApiError(409, "model_exists", "模型配置 id 已存在")
            s.add(dbm.ModelProfileRow(
                id=profile.id, name=profile.name, provider=profile.provider,
                model=profile.model,
                api_key=(secret_box.encrypt(profile.api_key.get_secret_value())
                         if profile.api_key else None),
                data=profile.storage_dict()))
            s.commit()
        return ok(profile.public_dict(), 201)

    @app.get(f"{API}/models/{{model_id}}")
    def get_model(model_id: str):
        with db() as s:
            row = s.get(dbm.ModelProfileRow, model_id)
            if row is None:
                raise ApiError(404, "model_not_found", "模型配置不存在")
            return ok(profile_from_row(row).public_dict())

    @app.patch(f"{API}/models/{{model_id}}")
    async def patch_model(model_id: str, request: Request):
        body = await request.json()
        with db() as s:
            row = s.get(dbm.ModelProfileRow, model_id)
            if row is None:
                raise ApiError(404, "model_not_found", "模型配置不存在")
            current = profile_from_row(row)
            merged = current.storage_dict()
            new_key = body.pop("api_key", None)
            merged.update({k: v for k, v in body.items() if k != "id"})
            profile = ModelProfile.model_validate(merged)
            profile.id = model_id
            if new_key and "***" not in str(new_key):
                row.api_key = secret_box.encrypt(str(new_key))
            row.name, row.provider, row.model = profile.name, profile.provider, profile.model
            row.data = profile.storage_dict()
            s.commit()
            profile.api_key = (SecretStr(secret_box.decrypt(row.api_key))
                               if row.api_key else None)
            return ok(profile.public_dict())

    @app.delete(f"{API}/models/{{model_id}}")
    def delete_model(model_id: str):
        if model_id == MOCK_PROFILE_ID:
            raise ApiError(400, "mock_protected", "内置 Mock 配置不可删除")
        with db() as s:
            row = s.get(dbm.ModelProfileRow, model_id)
            if row is None:
                raise ApiError(404, "model_not_found", "模型配置不存在")
            s.delete(row)
            s.commit()
        return ok({"deleted": model_id})

    @app.post(f"{API}/models/{{model_id}}/test")
    async def test_model(model_id: str):
        with db() as s:
            profile = resolve_profile(s, model_id)
            if profile.id != model_id and model_id != MOCK_PROFILE_ID:
                raise ApiError(404, "model_not_found", "模型配置不存在")
        result = await create_provider(profile).test_connection()
        if profile.provider != "mock" and not result.get("ok"):
            result["note"] = "UNVERIFIED: 无有效 Key/网络时无法验证真实供应商"
        return ok(result)

    @app.get(f"{API}/models/{{model_id}}/capabilities")
    def model_capabilities(model_id: str):
        with db() as s:
            row = s.get(dbm.ModelProfileRow, model_id)
            if row is None:
                raise ApiError(404, "model_not_found", "模型配置不存在")
            profile = profile_from_row(row)
        return ok(create_provider(profile).get_capabilities())

    # ------------------------------------------------------------ surveys
    @app.get(f"{API}/surveys/templates/csv")
    def template_csv():
        return StreamingResponse(io.BytesIO(csv_template().encode("utf-8-sig")),
                                 media_type="text/csv", headers={
                                     "Content-Disposition": "attachment; filename=survey_template.csv"})

    @app.get(f"{API}/surveys/templates/xlsx")
    def template_xlsx():
        return StreamingResponse(io.BytesIO(excel_template_bytes()),
                                 media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 headers={"Content-Disposition": "attachment; filename=survey_template.xlsx"})

    @app.get(f"{API}/surveys")
    def list_surveys(page: int = 1, page_size: int = 50, q: str = ""):
        with db() as s:
            stmt = select(dbm.SurveyRow).order_by(dbm.SurveyRow.created_at.desc())
            rows = s.scalars(stmt).all()
            items = [{"id": r.id, "title": r.title, "source": r.source,
                      "version": r.version,
                      "question_count": len((r.data or {}).get("questions", [])),
                      "created_at": r.created_at.isoformat() if r.created_at else None}
                     for r in rows if q.lower() in r.title.lower()]
        return ok(paginate(items[(page - 1) * page_size:page * page_size],
                           page, page_size, len(items)))

    @app.post(f"{API}/surveys", status_code=201)
    async def create_survey(request: Request):
        body = await request.json()
        try:
            survey = Survey.model_validate(body)
        except Exception as e:
            raise ApiError(422, "invalid_survey", f"问卷结构不合法: {e}") from e
        with db() as s:
            save_survey(s, survey, "create")
        return ok(survey.model_dump(mode="json"), 201)

    @app.post(f"{API}/surveys/parse")
    async def parse_survey(request: Request):
        body = await request.json()
        fmt = str(body.get("format") or body.get("source_type") or "text")
        content = body.get("content")
        if fmt == "url" or (content is None and body.get("url")):
            if not body.get("explicit_fetch"):
                raise ApiError(400, "explicit_fetch_required",
                               "URL 抓取需显式确认 explicit_fetch=true（仅限你有权访问的问卷）")
            return await import_survey_url(request)
        if content is None:
            raise ApiError(400, "missing_content", "需要 content")
        raw = content if isinstance(content, (dict, list)) else str(content).encode()
        if isinstance(raw, (dict, list)):
            survey = parse_json(raw if isinstance(raw, dict) else {"questions": raw})
        else:
            survey = parse_by_format(fmt, raw, body.get("title"))
        adapter = get_adapter(str(content)[:200])
        with db() as s:
            save_survey(s, survey, "parse")
        return ok({"survey": survey.model_dump(mode="json"),
                   "preview": adapter.preview(survey)})

    @app.post(f"{API}/surveys/import", status_code=201)
    async def import_survey(file: UploadFile = File(...)):  # noqa: B008 - FastAPI idiom
        content = await file.read()
        try:
            suffix = check_upload(file.filename or "", len(content),
                                  {".json", ".xlsx", ".xlsm", ".csv",
                                   ".html", ".htm", ".txt", ".md"})
        except SecurityError as e:
            raise ApiError(400, "upload_rejected", str(e)) from e
        try:
            survey = parse_by_format(suffix, content)
        except ApiError:
            raise
        except Exception as e:
            raise ApiError(422, "parse_failed", f"解析失败: {e}") from e
        with db() as s:
            save_survey(s, survey, f"import {suffix}")
        return ok({"survey": survey.model_dump(mode="json"),
                   "preview": get_adapter(file.filename).preview(survey)}, 201)

    @app.post(f"{API}/surveys/import-url", status_code=201)
    async def import_survey_url(request: Request):
        body = await request.json()
        url = str(body.get("url") or "")
        if not body.get("explicit_fetch"):
            raise ApiError(400, "explicit_fetch_required",
                           "URL 抓取需显式确认 explicit_fetch=true；默认请粘贴/上传")
        try:
            validate_public_url(url)
        except SecurityError as e:
            raise ApiError(400, "ssrf_blocked", str(e)) from e
        # Fetch with per-redirect SSRF re-validation; never submit anything.
        # Browser-like headers: some survey hosts (WJX) reject bare clients.
        headers = {
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/120.0 Safari/537.36"),
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml",
        }
        current = url
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=False,
                                         headers=headers) as client:
                for _ in range(4):
                    resp = await client.get(current)
                    if resp.status_code in (301, 302, 303, 307, 308):
                        current = str(resp.headers.get("location") or "")
                        try:
                            validate_public_url(current)
                        except SecurityError as e:
                            raise ApiError(400, "ssrf_blocked", str(e)) from e
                        continue
                    break
                else:
                    raise ApiError(400, "too_many_redirects", "重定向过多")
        except ApiError:
            raise
        except httpx.HTTPError as e:
            raise ApiError(502, "fetch_failed",
                           f"抓取失败: {type(e).__name__}: {e}") from e
        if resp.status_code >= 400:
            raise ApiError(502, "fetch_failed", f"抓取失败 HTTP {resp.status_code}")
        if len(resp.content) > 10 * 1024 * 1024:
            raise ApiError(400, "too_large", "页面超过 10MB")
        try:
            survey = parse_html(resp.content, source="url_snapshot")
        except Exception as e:
            raise ApiError(422, "parse_failed", f"页面解析失败: {e}") from e
        if not survey.questions:
            raise ApiError(422, "parse_failed",
                           "未从页面解析出题目（可能需登录/验证码，或页面结构不支持）；"
                           "可改用文本粘贴或文件上传导入")
        survey.metadata["source_url_host"] = httpx.URL(url).host
        try:
            with db() as s:
                save_survey(s, survey, "import-url")
        except Exception as e:
            raise ApiError(500, "save_failed", f"保存问卷失败: {e}") from e
        return ok({"survey": survey.model_dump(mode="json"),
                   "note": "仅解析公开页面结构，未提交任何数据"}, 201)

    @app.post(f"{API}/surveys/validate")
    async def validate_survey_body(request: Request):
        body = await request.json()
        survey = Survey.model_validate(body.get("survey") or body)
        return ok(get_adapter("").validate(survey))

    @app.get(f"{API}/surveys/{{survey_id}}")
    def get_survey(survey_id: str):
        with db() as s:
            return ok(survey_dict(get_survey_or_404(s, survey_id)))

    @app.patch(f"{API}/surveys/{{survey_id}}")
    async def patch_survey(survey_id: str, request: Request):
        body = await request.json()
        with db() as s:
            row = get_survey_or_404(s, survey_id)
            merged = {**row.data, **body, "id": survey_id}
            survey = Survey.model_validate(merged)
            survey.version = row.version + 1
            save_survey(s, survey, "patch")
            return ok(survey.model_dump(mode="json"))

    @app.delete(f"{API}/surveys/{{survey_id}}")
    def delete_survey(survey_id: str):
        with db() as s:
            row = get_survey_or_404(s, survey_id)
            for v in s.scalars(select(dbm.SurveyVersionRow).where(
                    dbm.SurveyVersionRow.survey_id == survey_id)).all():
                s.delete(v)
            s.delete(row)
            s.commit()
        return ok({"deleted": survey_id})

    @app.post(f"{API}/surveys/{{survey_id}}/validate")
    def validate_survey(survey_id: str):
        with db() as s:
            survey = Survey.model_validate(survey_dict(get_survey_or_404(s, survey_id)))
        return ok(get_adapter("").validate(survey))

    @app.get(f"{API}/surveys/{{survey_id}}/versions")
    def survey_versions(survey_id: str):
        with db() as s:
            get_survey_or_404(s, survey_id)
            rows = s.scalars(select(dbm.SurveyVersionRow).where(
                dbm.SurveyVersionRow.survey_id == survey_id)
                .order_by(dbm.SurveyVersionRow.version)).all()
            items = [{"id": r.id, "survey_id": r.survey_id, "version": r.version,
                      "changelog": r.changelog,
                      "created_at": r.created_at.isoformat() if r.created_at else None}
                     for r in rows]
        return ok(paginate(items, 1, len(items) or 1, len(items)))

    # -------------------------------------------------------------- rules
    @app.post(f"{API}/rules/parse")
    async def rules_parse(request: Request):
        body = await request.json()
        text = str(body.get("text") or body.get("natural_language") or "")
        base = TaskConfig.model_validate(body["config"]) if body.get("config") else None
        result = parse_natural_language(text, base)
        return ok({"config": result["config"].model_dump(mode="json"),
                   "extracted": result["extracted"],
                   "warnings": result["warnings"]})

    @app.post(f"{API}/rules/validate")
    async def rules_validate(request: Request):
        body = await request.json()
        config = TaskConfig.model_validate(body.get("config") or body)
        survey = None
        if body.get("survey_id"):
            with db() as s:
                survey = Survey.model_validate(
                    survey_dict(get_survey_or_404(s, body["survey_id"])))
        elif body.get("survey"):
            survey = Survey.model_validate(body["survey"])
        return ok(validate_config(config, survey))

    # -------------------------------------------------------------- tasks
    def estimate(config: TaskConfig, survey: Survey, profile: ModelProfile) -> dict:
        per_prompt = 300 + len(survey.questions) * 90
        per_completion = 80 + len(survey.questions) * 25
        prompt_tokens = per_prompt * config.sample_count
        completion_tokens = per_completion * config.sample_count
        cost = None
        if profile.input_price_per_1k is not None and profile.output_price_per_1k is not None:
            cost = (prompt_tokens / 1000 * profile.input_price_per_1k
                    + completion_tokens / 1000 * profile.output_price_per_1k)
        elif profile.provider == "mock":
            cost = 0.0
        return {"sample_count": config.sample_count,
                "estimated_requests": config.sample_count,
                "estimated_prompt_tokens": prompt_tokens,
                "estimated_completion_tokens": completion_tokens,
                "estimated_cost_usd": cost, "cost_known": cost is not None,
                "provider": profile.provider, "model": profile.model,
                "note": "估算值；无价格配置时成本标未知，不伪造"}

    @app.get(f"{API}/tasks")
    def list_tasks(page: int = 1, page_size: int = 50, status: str = ""):
        with db() as s:
            rows = s.scalars(select(dbm.TaskRow).order_by(
                dbm.TaskRow.created_at.desc())).all()
            items = [task_dict(r, s) for r in rows if not status or r.status == status]
        return ok(paginate(items[(page - 1) * page_size:page * page_size],
                           page, page_size, len(items)))

    @app.post(f"{API}/tasks", status_code=201)
    async def create_task(request: Request):
        body = await request.json()
        survey_id = body.get("survey_id")
        if not survey_id:
            raise ApiError(400, "missing_survey", "需要 survey_id")
        config_data = body.get("config") or {}
        if body.get("natural_language") and not config_data.get("natural_language"):
            parsed = parse_natural_language(str(body["natural_language"]),
                                            TaskConfig.model_validate(config_data)
                                            if config_data else None)
            config = parsed["config"]
        else:
            config = TaskConfig.model_validate(config_data)
        if body.get("name"):
            config.name = str(body["name"])
        with db() as s:
            survey_row = get_survey_or_404(s, survey_id)
            survey = Survey.model_validate(survey_row.data)
            check = validate_config(config, survey)
            if not check["valid"]:
                raise ApiError(422, "config_conflict",
                               "; ".join(i["message"] for i in check["issues"]
                                         if i["severity"] == "error"))
            profile = resolve_profile(
                s, config.model_profile_id or config.objective_model_id)
            snapshot = {"config": config.model_dump(mode="json"),
                        "survey_version": survey.version,
                        "model": {"id": profile.id, "provider": profile.provider,
                                  "model": profile.model}}  # never the key
            row = dbm.TaskRow(survey_id=survey_id, name=config.name,
                              status="draft", config=config.model_dump(mode="json"),
                              config_snapshot=snapshot, total=config.sample_count)
            s.add(row)
            s.commit()
            return ok(task_dict(row, s), 201)

    @app.get(f"{API}/tasks/{{task_id}}")
    def get_task(task_id: str):
        with db() as s:
            return ok(task_dict(get_task_or_404(s, task_id), s))

    @app.delete(f"{API}/tasks/{{task_id}}")
    def delete_task(task_id: str):
        engine = app.state.engines.pop(task_id, None)
        if engine:
            engine.cancel()
        with db() as s:
            row = get_task_or_404(s, task_id)
            for model in (dbm.SampleRow, dbm.TaskEventRow):
                for r in s.scalars(select(model).where(model.task_id == task_id)).all():
                    s.delete(r)
            s.delete(row)
            s.commit()
        return ok({"deleted": task_id})

    @app.post(f"{API}/tasks/{{task_id}}/estimate")
    def task_estimate(task_id: str):
        with db() as s:
            row = get_task_or_404(s, task_id)
            survey = Survey.model_validate(
                survey_dict(get_survey_or_404(s, row.survey_id)))
            config = TaskConfig.model_validate(row.config)
            profile = resolve_profile(
                s, config.model_profile_id or config.objective_model_id)
        return ok(estimate(config, survey, profile))

    @app.post(f"{API}/tasks/{{task_id}}/preview")
    async def task_preview(task_id: str, request: Request):
        body = {}
        try:
            body = await request.json()
        except Exception:
            body = {}
        count = min(int((body or {}).get("count") or 3), 10)
        with db() as s:
            row = get_task_or_404(s, task_id)
            survey = Survey.model_validate(
                survey_dict(get_survey_or_404(s, row.survey_id)))
            config = TaskConfig.model_validate(row.config)
            profile = resolve_profile(
                s, config.model_profile_id or config.objective_model_id)
        provider = create_provider(profile)
        samples = []
        for i in range(count):
            raw = await provider.generate_answers(survey, config, i)
            sample = Sample(sample_id=f"preview_{i}", survey_id=survey.id,
                            survey_version=survey.version,
                            answers=[Answer(question_id=q.id, type=q.type,
                                            value=raw[q.id])
                                     for q in survey.questions if q.id in raw],
                            metadata={"preview": True})
            validate_sample(survey, sample, config.subjective_max_length)
            samples.append(sample.model_dump(mode="json"))
        return ok({"samples": samples, "source": "synthetic",
                   "note": "预览样本未落库"})

    def start_engine(task_id: str) -> BatchEngine:
        existing = app.state.engines.get(task_id)
        if existing and existing.status.value in ("running", "paused"):
            return existing
        with db() as s:
            row = get_task_or_404(s, task_id)
            survey = Survey.model_validate(
                survey_dict(get_survey_or_404(s, row.survey_id)))
            config = TaskConfig.model_validate(row.config)
            profile = resolve_profile(
                s, config.model_profile_id or config.objective_model_id)
            completed = set(s.scalars(select(dbm.SampleRow.sample_index).where(
                dbm.SampleRow.task_id == task_id)).all())
            row.status = "running"
            row.error = None
            s.commit()
        provider = create_provider(profile)

        # 本次运行的用量行先落库、随进度事件逐批更新：进程被杀/重启
        # 也不丢已消耗 token 的记录（旧实现只在 finally 写一行）。
        with db() as s:
            usage_row = dbm.LLMUsageRow(
                task_id=task_id, model_profile_id=profile.id,
                provider=profile.provider, model=profile.model,
                prompt_tokens=0, completion_tokens=0, requests=0,
                cost_usd=0.0 if profile.provider == "mock" else None)
            s.add(usage_row)
            s.commit()
            usage_row_id = usage_row.id

        def sync_usage(s: Session) -> None:
            usage = provider.get_usage()
            row_u = s.get(dbm.LLMUsageRow, usage_row_id)
            if row_u is not None:
                row_u.prompt_tokens = usage.prompt_tokens
                row_u.completion_tokens = usage.completion_tokens
                row_u.requests = usage.requests
                row_u.cost_usd = usage.cost_usd

        # Buffered batch persistence: one transaction per PERSIST_BATCH
        # samples instead of session+COUNT+commit per sample (the 10k
        # bottleneck, see docs/PERFORMANCE.md). Unflushed samples are not
        # in the DB, so a crash simply regenerates those indices on resume
        # — no duplicates (sample_id PK + existence check on flush).
        persist_buffer: list[dict] = []
        PERSIST_BATCH = 200

        def flush_persist() -> None:
            if not persist_buffer:
                return
            rows = persist_buffer[:]
            persist_buffer.clear()
            with db() as s:
                existing = set(s.scalars(select(dbm.SampleRow.sample_id).where(
                    dbm.SampleRow.sample_id.in_(
                        [r["sample_id"] for r in rows]))).all())
                fresh = [r for r in rows if r["sample_id"] not in existing]
                if fresh:
                    s.execute(dbm.SampleRow.__table__.insert(), fresh)
                task = s.get(dbm.TaskRow, task_id)
                if task:
                    task.completed = s.scalar(select(func.count()).select_from(
                        dbm.SampleRow).where(dbm.SampleRow.task_id == task_id)) or 0
                s.commit()

        def persist(sample: Sample, index: int) -> None:
            persist_buffer.append({
                "sample_id": sample.sample_id, "task_id": task_id,
                "survey_id": sample.survey_id, "sample_index": index,
                "source": "synthetic", "valid": sample.validation.valid,
                "data": sample.model_dump(mode="json")})
            if len(persist_buffer) >= PERSIST_BATCH:
                flush_persist()

        def on_event(event: dict) -> None:
            with db() as s:
                s.add(dbm.TaskEventRow(task_id=task_id, type=event["type"],
                                       data=event))
                task = s.get(dbm.TaskRow, task_id)
                if task:
                    task.status = event.get("status", task.status)
                    task.completed = event.get("completed", task.completed)
                    task.failed = event.get("failed", task.failed)
                sync_usage(s)
                s.commit()

        engine = BatchEngine(survey, config, provider, persist=persist,
                             on_event=on_event, completed_indices=completed,
                             task_id=task_id, keep_samples=False)
        app.state.engines[task_id] = engine

        async def runner() -> None:
            try:
                await engine.run()
            except Exception as e:  # surfaced on the task row, not swallowed
                with db() as s:
                    task = s.get(dbm.TaskRow, task_id)
                    if task:
                        task.status = "failed"
                        task.error = f"{type(e).__name__}: {e}"
                        s.commit()
            finally:
                flush_persist()
                with db() as s:
                    sync_usage(s)
                    task = s.get(dbm.TaskRow, task_id)
                    if task and engine.status.value in (
                            "completed", "failed", "cancelled", "paused"):
                        task.status = engine.status.value
                        task.completed = len(engine.completed)
                        task.failed = len(engine.failed)
                    s.commit()

        app.state.async_tasks[task_id] = asyncio.create_task(runner())
        return engine

    @app.post(f"{API}/tasks/{{task_id}}/start")
    async def task_start(task_id: str):
        with db() as s:
            row = get_task_or_404(s, task_id)
            if row.status == "completed":
                raise ApiError(409, "already_completed", "任务已完成，可用 retry 补跑失败项")
        engine = start_engine(task_id)
        return ok(engine.progress)

    @app.post(f"{API}/tasks/{{task_id}}/pause")
    async def task_pause(task_id: str):
        engine = app.state.engines.get(task_id)
        if engine is None:
            raise ApiError(409, "not_running", "任务未在运行")
        engine.pause()
        with db() as s:
            row = get_task_or_404(s, task_id)
            row.status = engine.status.value
            s.commit()
            return ok(task_dict(row, s))

    @app.post(f"{API}/tasks/{{task_id}}/resume")
    async def task_resume(task_id: str):
        engine = app.state.engines.get(task_id)
        if engine is not None and engine.status.value == "paused":
            engine.resume()
            with db() as s:
                row = get_task_or_404(s, task_id)
                row.status = "running"
                s.commit()
                return ok(task_dict(row, s))
        # Budget-paused / restarted process: resume from persisted indices.
        engine = start_engine(task_id)
        return ok(engine.progress)

    @app.post(f"{API}/tasks/{{task_id}}/cancel")
    async def task_cancel(task_id: str):
        engine = app.state.engines.get(task_id)
        if engine:
            engine.cancel()
        with db() as s:
            row = get_task_or_404(s, task_id)
            row.status = "cancelled"
            s.commit()
            return ok(task_dict(row, s))

    @app.post(f"{API}/tasks/{{task_id}}/retry")
    async def task_retry(task_id: str):
        with db() as s:
            row = get_task_or_404(s, task_id)
            row.status = "queued"
            s.commit()
        app.state.engines.pop(task_id, None)
        engine = start_engine(task_id)
        return ok(engine.progress)

    @app.get(f"{API}/tasks/{{task_id}}/events")
    async def task_events(task_id: str, follow: bool = False):
        with db() as s:
            get_task_or_404(s, task_id)

        async def stream():
            seen = 0
            for _ in range(120 if follow else 1):
                with db() as s:
                    rows = s.scalars(select(dbm.TaskEventRow).where(
                        dbm.TaskEventRow.task_id == task_id,
                        dbm.TaskEventRow.id > seen).order_by(
                        dbm.TaskEventRow.id)).all()
                    status = get_task_or_404(s, task_id).status
                for r in rows:
                    seen = r.id
                    yield f"event: {r.type}\ndata: {json.dumps(r.data, ensure_ascii=False)}\n\n"
                if not follow or status in ("completed", "failed", "cancelled"):
                    break
                await asyncio.sleep(0.5)
            yield "event: heartbeat\ndata: {}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get(f"{API}/tasks/{{task_id}}/samples")
    def task_samples(task_id: str, page: int = 1, page_size: int = 50,
                     valid: bool | None = None):
        with db() as s:
            get_task_or_404(s, task_id)
            stmt = select(dbm.SampleRow).where(dbm.SampleRow.task_id == task_id)
            if valid is not None:
                stmt = stmt.where(dbm.SampleRow.valid == valid)
            rows = s.scalars(stmt.order_by(dbm.SampleRow.sample_index)).all()
            items = [r.data for r in rows]
        return ok(paginate(items[(page - 1) * page_size:page * page_size],
                           page, page_size, len(items)))

    @app.get(f"{API}/tasks/{{task_id}}/logs")
    def task_logs(task_id: str, page: int = 1, page_size: int = 100):
        with db() as s:
            get_task_or_404(s, task_id)
            rows = s.scalars(select(dbm.TaskEventRow).where(
                dbm.TaskEventRow.task_id == task_id).order_by(
                dbm.TaskEventRow.id)).all()
            items = [{"id": r.id, "type": r.type, "data": r.data,
                      "created_at": r.created_at.isoformat() if r.created_at else None}
                     for r in rows]
        return ok(paginate(items[(page - 1) * page_size:page * page_size],
                           page, page_size, len(items)))

    # ----------------------------------------------------------- datasets
    @app.post(f"{API}/datasets/import", status_code=201)
    async def dataset_import(file: UploadFile = File(...),  # noqa: B008 - FastAPI idiom
                             name: str = Query(default="")):
        content = await file.read()
        try:
            suffix = check_upload(file.filename or "", len(content),
                                  {".csv", ".xlsx", ".xlsm", ".json"})
        except SecurityError as e:
            raise ApiError(400, "upload_rejected", str(e)) from e
        rows: list[dict] = []
        if suffix == ".csv":
            text = content.decode("utf-8-sig", errors="replace")
            rows = list(csv.DictReader(io.StringIO(text)))
        elif suffix in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            ws = wb[wb.sheetnames[0]]
            all_rows = list(ws.iter_rows(values_only=True))
            headers = [str(h) for h in all_rows[0]] if all_rows else []
            rows = [dict(zip(headers, r, strict=False)) for r in all_rows[1:]]
        else:
            data = json.loads(content)
            rows = data if isinstance(data, list) else data.get("rows", [])
        columns = list(rows[0].keys()) if rows else []
        with db() as s:
            row = dbm.DatasetRow(name=name or (file.filename or "dataset"),
                                 source="imported", columns=columns, rows=rows,
                                 row_count=len(rows))
            s.add(row)
            s.commit()
            return ok({"id": row.id, "name": row.name, "columns": columns,
                       "row_count": len(rows)}, 201)

    @app.get(f"{API}/datasets")
    def dataset_list(page: int = 1, page_size: int = 50):
        with db() as s:
            rows = s.scalars(select(dbm.DatasetRow).order_by(
                dbm.DatasetRow.created_at.desc())).all()
            items = [{"id": r.id, "name": r.name, "source": r.source,
                      "columns": r.columns, "row_count": r.row_count}
                     for r in rows]
        return ok(paginate(items[(page - 1) * page_size:page * page_size],
                           page, page_size, len(items)))

    @app.get(f"{API}/datasets/{{dataset_id}}/preview")
    def dataset_preview(dataset_id: str, limit: int = 20):
        with db() as s:
            row = s.get(dbm.DatasetRow, dataset_id)
            if row is None:
                raise ApiError(404, "dataset_not_found", "数据集不存在")
            return ok({"id": row.id, "name": row.name, "columns": row.columns,
                       "row_count": row.row_count,
                       "rows": (row.rows or [])[:limit]})

    # ----------------------------------------------------------- analysis
    def resolve_rows(body: dict) -> tuple[list, dict | None]:
        if body.get("rows") is not None:
            return body["rows"], body.get("survey")
        with db() as s:
            if body.get("dataset_id"):
                row = s.get(dbm.DatasetRow, body["dataset_id"])
                if row is None:
                    raise ApiError(404, "dataset_not_found", "数据集不存在")
                return row.rows or [], body.get("survey")
            if body.get("task_id"):
                task = get_task_or_404(s, body["task_id"])
                samples = s.scalars(select(dbm.SampleRow).where(
                    dbm.SampleRow.task_id == task.id).order_by(
                    dbm.SampleRow.sample_index)).all()
                survey = survey_dict(get_survey_or_404(s, task.survey_id))
                return [r.data for r in samples], survey
        raise ApiError(400, "missing_data", "需要 rows / dataset_id / task_id 之一")

    def run_analysis(kind: str, body: dict) -> dict:
        try:
            from surveyflow import statistics as stats
        except ImportError as e:
            raise ApiError(501, "statistics_unavailable",
                           f"surveyflow.statistics 不可用: {e}") from e
        rows, survey = resolve_rows(body)
        config = dict(body.get("config") or {})
        if survey and "survey" not in config:
            config["survey"] = survey
        if body.get("reverse_items") is not None and not body.get("reverse_ids"):
            body["reverse_ids"] = body["reverse_items"]
        for key in ("question_ids", "reverse_ids", "scale_min", "scale_max",
                    "dimensions", "n_factors", "correlation_method",
                    "missing_strategy"):
            if body.get(key) is not None:
                config[key] = body[key]
        # 维度留空 = 不拆维度按全部数值题算总信度（统计层自动识别）
        if isinstance(config.get("dimensions"), str) and not config["dimensions"].strip():
            config.pop("dimensions", None)
        if kind == "reliability":
            # 与报告同一口径：有问卷结构只用量表题（矩阵展开子题），
            # 单选数值编码不混入；无结构才自动识别数值列。
            qids = config.get("question_ids") or []
            reverse_ids = config.get("reverse_ids")
            if reverse_ids is None and survey:
                reverse_ids = [q["id"] for q in survey.get("questions", [])
                               if q.get("reverse_scored")]
            stat_rows, auto_detect = rows, True
            if not qids and survey and survey.get("questions"):
                stat_rows, qids, _ = stats.expand_scale_rows(rows, survey)
                auto_detect = False
                reverse_ids = [i for i in qids
                               if i in (reverse_ids or [])
                               or i.split(":", 1)[0] in (reverse_ids or [])]
            result = stats.reliability(
                stat_rows, qids, reverse_ids or [],
                config.get("scale_min", 1), config.get("scale_max", 5),
                config.get("dimensions"), auto_detect=auto_detect)
        else:
            flags = {"descriptive": {"descriptive": True, "reliability": False,
                                     "correlation": False, "kmo": False,
                                     "bartlett": False, "efa": False},
                     "correlation": {"descriptive": False, "reliability": False,
                                     "correlation": True, "kmo": False,
                                     "bartlett": False, "efa": False},
                     "factor": {"descriptive": False, "reliability": False,
                                "correlation": False, "kmo": True,
                                "bartlett": True, "efa": True},
                     "full": {}}[kind]
            result = stats.analyze_dataset(rows, {**flags, **config})
        with db() as s:
            s.add(dbm.StatisticsReportRow(
                task_id=body.get("task_id"), dataset_id=body.get("dataset_id"),
                kind=kind, config={k: v for k, v in config.items() if k != "survey"},
                result=json.loads(json.dumps(result, default=str))))
            s.commit()
        return result

    for _kind in ("descriptive", "reliability", "correlation", "factor", "full"):
        def _make(kind=_kind):
            async def handler(request: Request):
                body = await request.json()
                return ok(run_analysis(kind, body))
            return handler
        app.post(f"{API}/analysis/{_kind}")(_make())

    # ------------------------------------------------- one-stop report
    def build_task_report(task_id: str, body: dict | None = None) -> dict:
        """一站式报告聚合：任务+用量+问卷+全量统计+自动结论+问卷星限制。

        流水线页与已有任务「生成报告」共用；统计现算现存（kind=full），
        不依赖用户先导出再导入。样本为 0 时明确报错，不出空报告。
        """
        body = body or {}
        with db() as s:
            task = get_task_or_404(s, task_id)
            survey = survey_dict(get_survey_or_404(s, task.survey_id))
            task_info = task_dict(task, s)
            sample_count = s.scalar(select(func.count()).select_from(
                dbm.SampleRow).where(dbm.SampleRow.task_id == task_id)) or 0
        if sample_count == 0:
            raise ApiError(400, "no_samples",
                           "该任务还没有合成样本，先运行生成再出报告。")
        analysis_body: dict[str, Any] = {"task_id": task_id}
        for key in ("dimensions", "reverse_ids", "reverse_items",
                    "missing_strategy", "n_factors"):
            if body.get(key) is not None:
                analysis_body[key] = body[key]
        analysis = run_analysis("full", analysis_body)
        from surveyflow.statistics import build_conclusions
        conclusions = build_conclusions(analysis, survey)
        analysis = {**analysis, "conclusions": conclusions}
        from surveyflow.exporters import wjx_limits
        include_source = bool(body.get("include_source_col", True))
        return {
            "task": task_info,
            "survey": survey,
            "sample_count": sample_count,
            "analysis": analysis,
            "conclusions": conclusions,
            "wjx_limits": wjx_limits(len(survey.get("questions", [])),
                                     sample_count, include_source),
            "source": "synthetic",
            "synthetic_data_notice": (
                "全部样本为 LLM 合成模拟数据（source=synthetic），"
                "不得冒充真实受访者。"),
        }

    @app.get(f"{API}/tasks/{{task_id}}/report")
    def task_report(task_id: str):
        return ok(build_task_report(task_id))

    @app.post(f"{API}/tasks/{{task_id}}/report")
    async def task_report_with_config(task_id: str, request: Request):
        body = await request.json() if await request.body() else {}
        return ok(build_task_report(task_id, body or {}))

    # ------------------------------------------------------------ exports
    @app.post(f"{API}/exports", status_code=201)
    async def create_export(request: Request):
        body = await request.json()
        task_id = body.get("task_id")
        formats = body.get("formats") or ([body["format"]] if body.get("format") else ["csv", "json"])
        formats = [("xlsx" if f in ("excel",) else "wjx" if f in ("wjx_xlsx", "wjx-excel") else f) for f in formats]
        if not task_id and body.get("dataset_id"):
            if any(f in ("wjx", "pdf") for f in formats):
                raise ApiError(400, "export_format",
                               "问卷星格式与 PDF 报告需要任务的问卷结构，"
                               "请从任务/流水线页导出。")
            with db() as s:
                ds = s.get(dbm.DatasetRow, body["dataset_id"])
                if ds is None:
                    raise ApiError(404, "dataset_not_found", "数据集不存在")
                rows = ds.rows or []
            out_dir = data_path / "exports" / f"dataset-{body['dataset_id']}"
            out_dir.mkdir(parents=True, exist_ok=True)
            from surveyflow.exporters import export_task as _et
            # 数据集 rows 是单 JSON 列、入库时已全量驻留（无法 DB 分批），
            # 导出器侧流式写、不再复制；同步写文件放线程池不堵事件循环。
            paths = await asyncio.to_thread(
                _et, {"id": body["dataset_id"], "name": "dataset-export",
                      "source": "user_uploaded"}, rows, {"questions": []},
                None, list(formats), out_dir)
            created = []
            with db() as s:
                for path in paths:
                    p = Path(path)
                    row = dbm.ExportRow(task_id=None, format=p.suffix.lstrip("."),
                                        file_path=str(p), file_name=p.name)
                    s.add(row)
                    s.flush()
                    created.append({"id": row.id, "format": row.format,
                                    "file_name": p.name,
                                    "download_url": f"{API}/exports/{row.id}/download"})
                s.commit()
            return ok({"id": created[0]["id"] if created else None,
                       "exports": created}, 201)
        if not task_id:
            raise ApiError(400, "missing_task", "需要 task_id 或 dataset_id")
        with db() as s:
            task = get_task_or_404(s, task_id)
            survey = survey_dict(get_survey_or_404(s, task.survey_id))
            report = s.scalars(select(dbm.StatisticsReportRow).where(
                dbm.StatisticsReportRow.task_id == task_id).order_by(
                dbm.StatisticsReportRow.created_at.desc())).first()
            analysis = report.result if report else None
            task_info = task_dict(task, s)
            sample_count = s.scalar(select(func.count()).select_from(
                dbm.SampleRow).where(dbm.SampleRow.task_id == task_id)) or 0
        # 报告类格式（pdf/html）与 xlsx 统计 sheet 需要完整分析+结论：
        # 现算一份 full 保证报告齐全，不依赖用户先手动跑分析。
        if any(f in ("pdf", "html", "xlsx") for f in formats) and sample_count:
            full = build_task_report(task_id, body)
            analysis = full["analysis"]

        def sample_factory():
            # 流式导出（KI-007）：每种格式各调用一次，按 yield_per 分批
            # 只取 data 列迭代，不再 .all() 全量驻留样本。
            with db() as s:
                stmt = (select(dbm.SampleRow.data)
                        .where(dbm.SampleRow.task_id == task_id)
                        .order_by(dbm.SampleRow.sample_index)
                        .execution_options(yield_per=500))
                yield from s.scalars(stmt)

        out_dir = data_path / "exports" / task_id
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            from surveyflow.exporters import export_task
            # 同步流式写文件放线程池，避免堵事件循环（契约不变：仍先
            # 落盘生成文件、返回导出元数据，下载走下方 FileResponse）。
            paths = await asyncio.to_thread(
                export_task, task_info, sample_factory, survey, analysis,
                list(formats), out_dir,
                {"include_source_col": bool(
                    body.get("include_source_col", True))})
        except ImportError:
            paths = _fallback_export(task_info, sample_factory,
                                     list(formats), out_dir)
        except ValueError as e:
            raise ApiError(400, "export_format", str(e)) from e
        created = []
        with db() as s:
            for path in paths:
                p = Path(path)
                row = dbm.ExportRow(task_id=task_id,
                                    format=p.suffix.lstrip("."),
                                    file_path=str(p), file_name=p.name)
                s.add(row)
                s.flush()
                created.append({"id": row.id, "task_id": task_id,
                                "format": row.format, "file_name": p.name,
                                "download_url": f"{API}/exports/{row.id}/download"})
            s.commit()
        warnings: list[str] = []
        if "wjx" in formats:
            from surveyflow.exporters import wjx_limits
            warnings = wjx_limits(
                len(survey.get("questions", [])), sample_count,
                bool(body.get("include_source_col", True)))["warnings"]
        return ok({"id": created[0]["id"] if created else None,
                   "exports": created, "source": "synthetic",
                   "warnings": warnings}, 201)

    @app.get(f"{API}/exports")
    def list_exports(page: int = 1, page_size: int = 50, task_id: str = ""):
        with db() as s:
            rows = s.scalars(select(dbm.ExportRow).order_by(
                dbm.ExportRow.created_at.desc())).all()
            items = [{"id": r.id, "task_id": r.task_id, "format": r.format,
                      "file_name": r.file_name,
                      "download_url": f"{API}/exports/{r.id}/download"}
                     for r in rows if not task_id or r.task_id == task_id]
        return ok(paginate(items[(page - 1) * page_size:page * page_size],
                           page, page_size, len(items)))

    @app.get(f"{API}/exports/{{export_id}}/download")
    def download_export(export_id: str):
        with db() as s:
            row = s.get(dbm.ExportRow, export_id)
            if row is None:
                raise ApiError(404, "export_not_found", "导出不存在")
            path = Path(row.file_path).resolve()
            name = row.file_name
        if data_path.resolve() not in path.parents or not path.exists():
            raise ApiError(404, "export_file_missing", "导出文件不存在或路径不合法")
        # FileResponse 本身即分块流式下发（Starlette 按块读文件、支持
        # Range），不把整个导出文件读进内存；保留它而非手写
        # StreamingResponse，前端下载契约不变。
        return FileResponse(path, filename=name)

    # ------------------------------------------------------- local test page
    @app.get("/test-survey", response_class=HTMLResponse)
    def test_survey_page():
        # Local authorized-test target only. All text escaped (XSS-safe).
        questions = [
            ("q_gender", "您的性别", "radio", [("male", "男"), ("female", "女")]),
            ("q_satisfaction", "总体满意度（1-5）", "radio",
             [(str(i), str(i)) for i in range(1, 6)]),
            ("q_comment", "其他建议", "textarea", []),
        ]
        blocks = []
        for qid, title, kind, options in questions:
            if kind == "radio":
                opts = "".join(
                    f'<label><input type="radio" name="{qid}" '
                    f'value="{escape_html(v)}"> {escape_html(t)}</label>'
                    for v, t in options)
                blocks.append(f"<fieldset><legend>{escape_html(title)}</legend>{opts}</fieldset>")
            else:
                blocks.append(
                    f'<label>{escape_html(title)}'
                    f'<textarea name="{qid}"></textarea></label>')
        body = "".join(blocks)
        return HTMLResponse(
            "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            "<title>SurveyFlow 本地测试问卷</title></head><body>"
            "<h1>本地测试问卷（授权自动化测试专用）</h1>"
            "<p>本页仅供 localhost 授权测试；提交内容为合成数据 "
            "(source=synthetic)，不代表真实受访者。</p>"
            f"<form method='post' action='/test-survey/submit'>{body}"
            "<button type='submit'>提交</button></form></body></html>")

    @app.post("/test-survey/submit", response_class=HTMLResponse)
    async def test_survey_submit(request: Request):
        form = await request.form()
        items = "".join(
            f"<li>{escape_html(k)}: {escape_html(v)}</li>"
            for k, v in form.items())
        return HTMLResponse(
            "<!doctype html><html lang='zh-CN'><body>"
            "<h1>已收到（本地测试）</h1>"
            "<p>source=synthetic，仅本地记录，不外发。</p>"
            f"<ul>{items}</ul></body></html>")

    @app.get("/test-survey/schema")
    def test_survey_schema():
        survey = Survey(title="本地测试问卷", source="local_test", questions=[])
        from surveyflow.schemas.models import Option, Question, QuestionType
        survey.questions = [
            Question(id="q_gender", index=0, type=QuestionType.single_choice,
                     title="您的性别", required=True,
                     options=[Option(id="male", text="男"),
                              Option(id="female", text="女")]),
            Question(id="q_satisfaction", index=1, type=QuestionType.likert,
                     title="总体满意度", required=True, scale_min=1, scale_max=5),
            Question(id="q_comment", index=2, type=QuestionType.text_long,
                     title="其他建议"),
        ]
        return ok(survey.model_dump(mode="json"))

    # Single-port production mode: serve the built frontend from this process
    # (SURVEYFLOW_SERVE_FRONTEND=1). Local dev keeps Vite on :3000 untouched.
    _serve = serve_frontend if serve_frontend is not None else (
        os.environ.get("SURVEYFLOW_SERVE_FRONTEND") == "1")
    if _serve:
        dist = Path(frontend_dist or os.environ.get(
            "SURVEYFLOW_FRONTEND_DIST",
            Path(__file__).resolve().parents[2] / "frontend" / "dist"))
        index = dist / "index.html"
        if index.is_file():
            assets = dist / "assets"
            if assets.is_dir():
                app.mount("/assets", StaticFiles(directory=assets),
                          name="frontend-assets")

            @app.get("/{full_path:path}", include_in_schema=False)
            def spa_fallback(full_path: str):
                # API/docs/test-survey routes are registered earlier and win;
                # unknown API paths must stay JSON 404, not SPA HTML.
                if full_path.startswith(("api/", "docs", "openapi.json",
                                         "redoc", "test-survey")):
                    raise ApiError(404, "not_found", "not found")
                candidate = (dist / full_path).resolve()
                if (full_path and candidate.is_file()
                        and dist.resolve() in candidate.parents):
                    return FileResponse(candidate)
                return FileResponse(index)
        else:
            print(f"[surveyflow] SURVEYFLOW_SERVE_FRONTEND=1 but no build at "
                  f"{index}; run `npm --prefix frontend run build` first")

    return app


def _fallback_export(task_info: dict, samples, formats: list,
                     out_dir: Path) -> list[str]:
    """Minimal CSV/JSON export if surveyflow.exporters is unavailable.

    ``samples`` 可为 list 或工厂函数（流式导出路径）；兜底实现本身
    会物化，仅在导出器不可用时走。
    """
    if callable(samples):
        samples = list(samples())
    paths: list[str] = []
    flat = []
    for sample in samples:
        row = {"sample_id": sample.get("sample_id"), "source": "synthetic"}
        for ans in sample.get("answers", []):
            row[ans["question_id"]] = ans.get("value")
        flat.append(row)
    for fmt in formats:
        if fmt == "json":
            p = out_dir / f"{task_info['id']}_export.json"
            p.write_text(json.dumps(
                {"task": task_info, "samples": samples,
                 "synthetic_data_notice": "合成数据 source=synthetic"},
                ensure_ascii=False, indent=2), encoding="utf-8")
            paths.append(str(p))
        elif fmt == "csv":
            p = out_dir / f"{task_info['id']}_samples.csv"
            fields = list(flat[0].keys()) if flat else ["sample_id", "source"]
            with p.open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                for row in flat:
                    writer.writerow({k: (json.dumps(v, ensure_ascii=False)
                                         if isinstance(v, (list, dict)) else v)
                                     for k, v in row.items()})
            paths.append(str(p))
        else:
            raise ApiError(501, "exporter_unavailable",
                           f"导出器不可用，无法导出 {fmt}")
    return paths


app = create_app()


def main() -> None:
    import uvicorn
    uvicorn.run(app, host=os.environ.get("SURVEYFLOW_HOST", "127.0.0.1"),
                port=int(os.environ.get("SURVEYFLOW_PORT", "8000")))


if __name__ == "__main__":
    main()
