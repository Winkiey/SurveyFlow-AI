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


def test_dataset_analysis_auto_detects_likert_items(client):
    """导出文件回导入形状：元数据列+文本题+q14-q19 数值量表。"""
    import io as _io
    import random as _random

    rng = _random.Random(7)
    lines = ["sample_id,source,survey_id,survey_version,validation,"
             "created_at,metadata," + ",".join(f"q{q}" for q in range(1, 26))]
    for i in range(100):
        latent = rng.gauss(0, 1)
        cells = [f"s{i}", "synthetic", "survey_x", "1", "ok",
                 "2027-01-01", "{}"]
        for q in range(1, 26):
            if 14 <= q <= 19:
                cells.append(str(max(1, min(5, round(3 + latent + rng.gauss(0, 0.7))))))
            else:
                cells.append(rng.choice(["A", "B", "C"]))
        lines.append(",".join(cells))
    content = ("\n".join(lines)).encode()
    imported = client.post("/api/v1/datasets/import", files={
        "file": ("export.csv", _io.BytesIO(content), "text/csv")})
    assert imported.status_code == 201, imported.text
    dataset_id = imported.json()["data"]["id"]

    rel = client.post("/api/v1/analysis/reliability", json={
        "dataset_id": dataset_id, "reverse_items": [], "dimensions": "",
    }).json()["data"]
    assert rel["applicable"] is True
    assert rel["question_ids"] == [f"q{q}" for q in range(14, 20)]
    assert rel["alpha"] is not None and rel["alpha"] > 0.7

    corr = client.post("/api/v1/analysis/correlation", json={
        "dataset_id": dataset_id}).json()["data"]
    assert corr["correlation"]["question_ids"] == [f"q{q}" for q in range(14, 20)]
    desc = client.post("/api/v1/analysis/descriptive", json={
        "dataset_id": dataset_id}).json()["data"]
    assert "survey_id" not in desc["descriptive"]


def test_task_usage_exposed_mock_offline_and_unrecorded(client):
    content = (FIXTURES / "example_survey.json").read_bytes()
    imported = client.post("/api/v1/surveys/import", files={
        "file": ("example_survey.json", content, "application/json")})
    survey_id = imported.json()["data"]["survey"]["id"]
    task = client.post("/api/v1/tasks", json={
        "survey_id": survey_id,
        "config": {"name": "usage任务", "sample_count": 5, "batch_size": 5},
    }).json()["data"]
    # 未运行：未记录，不编造 0
    assert task["usage"]["recorded"] is False
    assert task["total_tokens"] is None

    client.post(f"/api/v1/tasks/{task['id']}/start")
    done = wait_task(client, task["id"])
    assert done["status"] == "completed"
    assert done["usage"]["recorded"] is True
    assert done["usage"]["offline"] is True
    assert done["provider"] == "mock"
    assert done["total_tokens"] == 0
    assert done["call_count"] == 5
    listed = client.get("/api/v1/tasks").json()["data"]["items"]
    mine = [x for x in listed if x["id"] == task["id"]][0]
    assert mine["total_tokens"] == 0 and mine["usage"]["offline"] is True


def test_pipeline_one_stop_report_and_exports(client):
    """一站式：Mock 100 条 → 自动统计报告 → PDF/HTML/Excel/CSV/问卷星下载。"""
    survey = {"title": "一站式测试问卷", "questions": [
        {"id": "q1", "type": "single_choice", "title": "性别",
         "options": [{"id": "m", "text": "男", "value": 1},
                     {"id": "f", "text": "女", "value": 2}]},
        *[{"id": f"q{j}", "type": "likert", "title": f"量表题{j}",
           "scale_min": 1, "scale_max": 5} for j in range(2, 8)],
    ]}
    created = client.post("/api/v1/surveys", json=survey)
    assert created.status_code == 201, created.text
    survey_id = created.json()["data"]["id"]
    task = client.post("/api/v1/tasks", json={
        "survey_id": survey_id,
        "config": {"name": "一站式任务", "sample_count": 100, "batch_size": 20,
                   "concurrency": 4, "random_seed": 11,
                   "model_profile_id": "mock-default"}})
    assert task.status_code == 201, task.text
    task_id = task.json()["data"]["id"]

    # 没样本时报告明确报错，不出空报告
    empty = client.get(f"/api/v1/tasks/{task_id}/report")
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "no_samples"

    assert client.post(f"/api/v1/tasks/{task_id}/start").status_code == 200
    done = wait_task(client, task_id)
    assert done["status"] == "completed" and done["completed"] == 100
    assert done["usage"]["offline"] is True and done["total_tokens"] == 0

    report = client.get(f"/api/v1/tasks/{task_id}/report")
    assert report.status_code == 200, report.text
    data = report.json()["data"]
    assert data["sample_count"] == 100 and data["source"] == "synthetic"
    assert data["survey"]["title"] == "一站式测试问卷"
    assert data["task"]["usage"]["recorded"] is True
    analysis = data["analysis"]
    for key in ("descriptive", "reliability", "correlation", "kmo",
                "bartlett", "efa", "data_quality", "conclusions"):
        assert key in analysis, key
    assert analysis["reliability"]["alpha"] is not None
    assert data["conclusions"][-1]["code"] == "synthetic_notice"
    assert data["wjx_limits"]["columns"] == 8  # 7 题 + 数据来源列
    assert data["wjx_limits"]["warnings"] == []

    exported = client.post("/api/v1/exports", json={
        "task_id": task_id,
        "formats": ["pdf", "html", "xlsx", "csv", "wjx"]})
    assert exported.status_code == 201, exported.text
    exports = exported.json()["data"]["exports"]
    assert len(exports) == 5
    by_name = {e["file_name"]: e for e in exports}
    pdf_name = next(n for n in by_name if n.endswith(".pdf"))
    pdf = client.get(by_name[pdf_name]["download_url"])
    assert pdf.content[:5] == b"%PDF-"
    wjx_name = next(n for n in by_name if "wjx" in n)
    assert "synthetic" in wjx_name
    wjx = client.get(by_name[wjx_name]["download_url"])
    assert wjx.status_code == 200 and len(wjx.content) > 1000
