"""Alembic: empty DB upgrade, downgrade/upgrade round-trip, legacy stamp."""
from __future__ import annotations

from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from backend.app import models as dbm
from backend.app.migrate import APP_TABLES, alembic_config, run_migrations


def tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_empty_db_upgrade_head_creates_11_tables(tmp_path):
    url = f"sqlite:///{tmp_path}/empty.db"
    assert run_migrations(url) == "upgraded"
    assert APP_TABLES <= tables(url)
    assert "alembic_version" in tables(url)
    # Idempotent second run.
    assert run_migrations(url) == "upgraded"


def test_downgrade_upgrade_round_trip(tmp_path):
    url = f"sqlite:///{tmp_path}/rt.db"
    run_migrations(url)
    cfg = alembic_config(url)
    command.downgrade(cfg, "base")
    assert not (APP_TABLES & tables(url))
    command.upgrade(cfg, "head")
    assert APP_TABLES <= tables(url)
    engine = create_engine(url)
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    engine.dispose()
    assert version == "0001_initial"


def test_legacy_create_all_db_is_stamped_and_data_kept(tmp_path):
    url = f"sqlite:///{tmp_path}/legacy.db"
    engine = create_engine(url)
    dbm.Base.metadata.create_all(engine)  # pre-Alembic behaviour
    with Session(engine) as s:
        s.add(dbm.SurveyRow(id="s1", title="旧问卷", data={}))
        s.commit()
    engine.dispose()
    assert "alembic_version" not in tables(url)

    assert run_migrations(url) == "stamped"
    assert "alembic_version" in tables(url)
    engine = create_engine(url)
    with Session(engine) as s:
        assert s.get(dbm.SurveyRow, "s1").title == "旧问卷"
    engine.dispose()
    # After stamping, normal upgrade path is a no-op success.
    assert run_migrations(url) == "upgraded"
