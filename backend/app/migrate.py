"""Run Alembic migrations programmatically (app startup + CLI).

Compatibility: a pre-Alembic database (tables exist, no ``alembic_version``)
is stamped at head instead of re-creating tables, then future upgrades apply
normally. In-memory SQLite falls back to ``create_all`` (a separate migration
connection could not see it). PostgreSQL uses the same path but is UNVERIFIED
in this environment (no PG instance available).
"""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

ROOT = Path(__file__).resolve().parents[2]
APP_TABLES = {
    "surveys", "survey_versions", "model_profiles", "tasks", "task_events",
    "samples", "llm_usage", "datasets", "statistics_reports", "exports",
    "system_settings",
}


def alembic_config(database_url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return cfg


def run_migrations(database_url: str) -> str:
    """Upgrade to head; returns 'upgraded' | 'stamped' | 'create_all'."""
    if ":memory:" in database_url:
        from backend.app import models as dbm
        engine = create_engine(database_url)
        dbm.Base.metadata.create_all(engine)
        engine.dispose()
        return "create_all"
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False}
        if database_url.startswith("sqlite") else {})
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    cfg = alembic_config(database_url)
    if tables & APP_TABLES and "alembic_version" not in tables:
        command.stamp(cfg, "head")  # legacy DB created by create_all
        return "stamped"
    command.upgrade(cfg, "head")
    return "upgraded"
