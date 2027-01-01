"""API-key encryption at rest: ciphertext in DB, migration, wrong-key error."""
from __future__ import annotations

import os
import sqlite3
import stat

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app import models as dbm
from backend.app.main import create_app
from backend.app.secrets import MasterKeyError, SecretBox

PLAIN = "sk-test-plaintext-must-not-appear"


def raw_api_key(db_path, model_id):
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT api_key FROM model_profiles WHERE id=?", (model_id,)).fetchone()
    return row[0] if row else None


def test_secretbox_roundtrip_and_key_file_permissions(tmp_path, monkeypatch):
    monkeypatch.delenv("SURVEYFLOW_MASTER_KEY", raising=False)
    monkeypatch.delenv("SURVEYFLOW_MASTER_KEY_FILE", raising=False)
    box = SecretBox(tmp_path)
    enc = box.encrypt(PLAIN)
    assert enc.startswith("enc:v1:") and PLAIN not in enc
    assert box.decrypt(enc) == PLAIN
    key_file = tmp_path / ".master_key"
    assert key_file.is_file()
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    # Fresh instance (restart) decrypts via the same key file.
    assert SecretBox(tmp_path).decrypt(enc) == PLAIN


def test_secretbox_env_key_and_wrong_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SURVEYFLOW_MASTER_KEY", Fernet.generate_key().decode())
    enc = SecretBox(tmp_path).encrypt(PLAIN)
    monkeypatch.setenv("SURVEYFLOW_MASTER_KEY", Fernet.generate_key().decode())
    with pytest.raises(MasterKeyError, match="不匹配"):
        SecretBox(tmp_path).decrypt(enc)


def test_secretbox_missing_key_for_ciphertext(tmp_path, monkeypatch):
    monkeypatch.setenv("SURVEYFLOW_MASTER_KEY", Fernet.generate_key().decode())
    enc = SecretBox(tmp_path).encrypt(PLAIN)
    monkeypatch.delenv("SURVEYFLOW_MASTER_KEY")
    monkeypatch.delenv("SURVEYFLOW_MASTER_KEY_FILE", raising=False)
    with pytest.raises(MasterKeyError, match="找不到主密钥"):
        SecretBox(tmp_path / "elsewhere").decrypt(enc)


def test_api_stores_ciphertext_and_never_echoes(tmp_path, monkeypatch):
    monkeypatch.delenv("SURVEYFLOW_MASTER_KEY", raising=False)
    db_path = tmp_path / "t.db"
    app = create_app(database_url=f"sqlite:///{db_path}", data_dir=tmp_path / "data")
    with TestClient(app) as client:
        created = client.post("/api/v1/models", json={
            "id": "enc-model", "name": "enc", "provider": "openai",
            "model": "gpt-x", "api_key": PLAIN})
        assert created.status_code == 201, created.text
        assert PLAIN not in created.text
        assert created.json()["data"]["has_api_key"] is True
        listed = client.get("/api/v1/models")
        assert PLAIN not in listed.text
        # PATCH rotates the key; still ciphertext, still no echo.
        patched = client.patch("/api/v1/models/enc-model",
                               json={"api_key": PLAIN + "-2"})
        assert patched.status_code == 200 and PLAIN not in patched.text
    stored = raw_api_key(db_path, "enc-model")
    assert stored.startswith("enc:v1:") and PLAIN not in stored
    # Decryptable for provider use with the app's master key.
    assert app.state.secret_box.decrypt(stored) == PLAIN + "-2"


def test_startup_migrates_legacy_plaintext(tmp_path, monkeypatch):
    monkeypatch.delenv("SURVEYFLOW_MASTER_KEY", raising=False)
    db_path = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{db_path}")
    dbm.Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(dbm.ModelProfileRow(
            id="legacy", name="legacy", provider="openai", model="gpt-x",
            api_key=PLAIN, data={"id": "legacy", "provider": "openai",
                                 "model": "gpt-x"}))
        s.commit()
    engine.dispose()
    assert raw_api_key(db_path, "legacy") == PLAIN  # pre-migration fixture

    app = create_app(database_url=f"sqlite:///{db_path}", data_dir=tmp_path / "data")
    stored = raw_api_key(db_path, "legacy")
    assert stored.startswith("enc:v1:") and PLAIN not in stored
    with TestClient(app) as client:
        got = client.get("/api/v1/models/legacy")
        assert got.status_code == 200
        assert got.json()["data"]["has_api_key"] is True
        assert PLAIN not in got.text
    assert app.state.secret_box.decrypt(stored) == PLAIN


def test_wrong_master_key_surfaces_clear_api_error(tmp_path, monkeypatch):
    db_path = tmp_path / "t.db"
    monkeypatch.setenv("SURVEYFLOW_MASTER_KEY", Fernet.generate_key().decode())
    app = create_app(database_url=f"sqlite:///{db_path}", data_dir=tmp_path / "data")
    with TestClient(app) as client:
        assert client.post("/api/v1/models", json={
            "id": "m1", "provider": "openai", "model": "gpt-x",
            "api_key": PLAIN}).status_code == 201
    monkeypatch.setenv("SURVEYFLOW_MASTER_KEY", Fernet.generate_key().decode())
    app2 = create_app(database_url=f"sqlite:///{db_path}", data_dir=tmp_path / "data")
    with TestClient(app2, raise_server_exceptions=False) as client:
        resp = client.get("/api/v1/models/m1")
    assert resp.status_code == 500
    body = resp.json()
    assert body["error"]["code"] == "master_key_error"
    assert "主密钥" in body["error"]["message"]
    assert PLAIN not in resp.text
    assert os.environ["SURVEYFLOW_MASTER_KEY"] not in resp.text
