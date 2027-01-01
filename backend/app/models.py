"""SQLAlchemy 2 models (SQLite default). JSON columns hold schema snapshots;
timestamps are UTC. API keys live in a dedicated column, never in JSON blobs
returned to clients, and are never logged."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _uid(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:16]}"


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SurveyRow(Base, TimestampMixin):
    __tablename__ = "surveys"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: _uid("survey_"))
    title: Mapped[str] = mapped_column(String, default="")
    source: Mapped[str] = mapped_column(String, default="imported")
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class SurveyVersionRow(Base, TimestampMixin):
    __tablename__ = "survey_versions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: _uid("ver_"))
    survey_id: Mapped[str] = mapped_column(ForeignKey("surveys.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    changelog: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)


class ModelProfileRow(Base, TimestampMixin):
    __tablename__ = "model_profiles"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: _uid("model_"))
    name: Mapped[str] = mapped_column(String, default="")
    provider: Mapped[str] = mapped_column(String, default="mock")
    model: Mapped[str] = mapped_column(String, default="")
    # Fernet-encrypted at rest (backend.app.secrets, "enc:v1:" prefix);
    # never serialised in API responses, logs or exports.
    api_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # profile minus key


class TaskRow(Base, TimestampMixin):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: _uid("task_"))
    survey_id: Mapped[str] = mapped_column(ForeignKey("surveys.id"), index=True)
    name: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(String, default="draft", index=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    total: Mapped[int] = mapped_column(Integer, default=0)
    completed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class TaskEventRow(Base):
    __tablename__ = "task_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    type: Mapped[str] = mapped_column(String)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SampleRow(Base):
    __tablename__ = "samples"
    sample_id: Mapped[str] = mapped_column(String, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    survey_id: Mapped[str] = mapped_column(String, index=True)
    sample_index: Mapped[int] = mapped_column(Integer, index=True)
    source: Mapped[str] = mapped_column(String, default="synthetic")
    valid: Mapped[bool] = mapped_column(Boolean, default=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LLMUsageRow(Base):
    __tablename__ = "llm_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    model_profile_id: Mapped[str | None] = mapped_column(String, nullable=True)
    provider: Mapped[str] = mapped_column(String, default="")
    model: Mapped[str] = mapped_column(String, default="")
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DatasetRow(Base, TimestampMixin):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: _uid("dataset_"))
    name: Mapped[str] = mapped_column(String, default="")
    source: Mapped[str] = mapped_column(String, default="imported")
    columns: Mapped[list] = mapped_column(JSON, default=list)
    rows: Mapped[list] = mapped_column(JSON, default=list)
    row_count: Mapped[int] = mapped_column(Integer, default=0)


class StatisticsReportRow(Base, TimestampMixin):
    __tablename__ = "statistics_reports"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: _uid("report_"))
    task_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    dataset_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String, default="analysis")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict] = mapped_column(JSON, default=dict)


class ExportRow(Base, TimestampMixin):
    __tablename__ = "exports"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: _uid("export_"))
    task_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    format: Mapped[str] = mapped_column(String)
    file_path: Mapped[str] = mapped_column(Text)
    file_name: Mapped[str] = mapped_column(String)


class SystemSettingRow(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow)
