"""API integration: health/models/import/task run/samples/analysis/export."""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture()
def client(tmp_path):
    app = create_app(database_url=f"sqlite:///{tmp_path}/test.db",
                     data_dir=tmp_path / "data")
    with TestClient(app) as c:
        yield c


def wait_task(client, task_id, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/v1/tasks/{task_id}").json()["data"]
        if data["status"] in ("completed", "failed", "cancelled"):
            return data
        time.sleep(0.05)
    raise AssertionError(f"task not finished: {data}")


def test_health_and_mock_model(client):
    assert client.get("/api/v1/health").json()["data"]["status"] == "ok"
    models = client.get("/api/v1/models").json()["data"]["items"]
    assert any(m["id"] == "mock-default" for m in models)
    created = client.post("/api/v1/models", json={
        "name": "test", "provider": "openai", "model": "gpt-x",
        "api_key": "sk-should-not-echo-123"})
    assert created.status_code == 201
    assert "sk-should-not-echo-123" not in created.text
    assert created.json()["data"]["has_api_key"] is True
    test = client.post("/api/v1/models/mock-default/test").json()["data"]
    assert test["ok"] is True


def test_full_flow_import_run_samples_analysis_export(client):
    content = (FIXTURES / "example_survey.json").read_bytes()
    imported = client.post("/api/v1/surveys/import", files={
        "file": ("example_survey.json", content, "application/json")})
    assert imported.status_code == 201, imported.text
    survey_id = imported.json()["data"]["survey"]["id"]

    parsed = client.post("/api/v1/rules/parse", json={
        "text": "生成30份样本，主观题不超过40字，做信度分析，导出CSV"})
    assert parsed.json()["data"]["config"]["sample_count"] == 30

    task = client.post("/api/v1/tasks", json={
        "survey_id": survey_id,
        "config": {"name": "集成任务", "sample_count": 30, "batch_size": 10,
                   "concurrency": 4, "random_seed": 7,
                   "statistics": {"descriptive": True, "cronbach_alpha": True}}})
    assert task.status_code == 201, task.text
    task_id = task.json()["data"]["id"]

    estimate = client.post(f"/api/v1/tasks/{task_id}/estimate").json()["data"]
    assert estimate["estimated_cost_usd"] == 0.0  # mock
    preview = client.post(f"/api/v1/tasks/{task_id}/preview",
                          json={"count": 2}).json()["data"]
    assert len(preview["samples"]) == 2
    assert preview["samples"][0]["source"] == "synthetic"

    assert client.post(f"/api/v1/tasks/{task_id}/start").status_code == 200
    done = wait_task(client, task_id)
    assert done["status"] == "completed" and done["completed"] == 30

    samples = client.get(f"/api/v1/tasks/{task_id}/samples",
                         params={"page_size": 5}).json()["data"]
    assert samples["total"] == 30 and len(samples["items"]) == 5
    assert all(s["source"] == "synthetic" for s in samples["items"])
    assert all(s["validation"]["valid"] for s in samples["items"])

    events = client.get(f"/api/v1/tasks/{task_id}/events")
    assert "text/event-stream" in events.headers["content-type"]
    assert "completed" in events.text

    pytest.importorskip("surveyflow.statistics")
    analysis = client.post("/api/v1/analysis/reliability",
                           json={"task_id": task_id})
    assert analysis.status_code == 200, analysis.text
    assert "alpha" in analysis.json()["data"]

    exported = client.post("/api/v1/exports", json={
        "task_id": task_id, "formats": ["csv", "json"]})
    assert exported.status_code == 201, exported.text
    first = exported.json()["data"]["exports"][0]
    download = client.get(first["download_url"])
    assert download.status_code == 200
    assert b"synthetic" in download.content


def test_ssrf_and_upload_guards(client):
    blocked = client.post("/api/v1/surveys/import-url", json={
        "url": "http://127.0.0.1:8000/test-survey", "explicit_fetch": True})
    assert blocked.status_code == 400
    assert blocked.json()["error"]["code"] == "ssrf_blocked"
    bad = client.post("/api/v1/surveys/import", files={
        "file": ("evil.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 400
    page = client.get("/test-survey")
    assert page.status_code == 200 and "synthetic" in page.text


def test_pause_resume_cancel_endpoints(client):
    content = (FIXTURES / "example_survey.json").read_bytes()
    survey_id = client.post("/api/v1/surveys/import", files={
        "file": ("s.json", content, "application/json")}
    ).json()["data"]["survey"]["id"]
    task_id = client.post("/api/v1/tasks", json={
        "survey_id": survey_id,
        "config": {"sample_count": 5, "batch_size": 5}}).json()["data"]["id"]
    cancelled = client.post(f"/api/v1/tasks/{task_id}/cancel").json()["data"]
    assert cancelled["status"] == "cancelled"
    client.post(f"/api/v1/tasks/{task_id}/retry")
    assert wait_task(client, task_id)["status"] == "completed"
