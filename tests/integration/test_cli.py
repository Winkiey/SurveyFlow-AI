"""CLI / MCP 集成测试：--help、离线 Mock 闭环、analyze、API 不可达、MCP stdio。"""

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def run_cli(*args, timeout=120):
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    return subprocess.run(
        [sys.executable, "-m", "cli", *args],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=timeout,
    )


def test_cli_help():
    result = run_cli("--help")
    assert result.returncode == 0
    for cmd in ("init", "serve", "models", "parse", "validate", "estimate",
                "simulate", "task", "analyze", "export", "mcp"):
        assert cmd in result.stdout
    assert run_cli("simulate", "--help").returncode == 0
    assert run_cli().returncode == 2  # 无命令：用法错误


def test_cli_models_and_estimate_and_validate(tmp_path):
    result = run_cli("models", "list", "--json")
    assert result.returncode == 0
    models = json.loads(result.stdout)["models"]
    assert any(m["id"] == "mock" and m["offline"] for m in models)

    config = tmp_path / "config.json"
    config.write_text(json.dumps({"model": "mock", "sample_size": 50}), encoding="utf-8")
    assert run_cli("validate", "--config", str(config)).returncode == 0
    estimate = run_cli("estimate", "--config", str(config), "--json")
    assert json.loads(estimate.stdout)["estimated_cost"] == 0.0

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"sample_size": -1}), encoding="utf-8")
    assert run_cli("validate", "--config", str(bad)).returncode == 2


def test_cli_simulate_offline_loop_and_analyze(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"model": "mock", "sample_size": 80, "seed": 11}),
                      encoding="utf-8")
    out_dir = tmp_path / "out"
    result = run_cli("simulate", "--config", str(config),
                     "--output", str(out_dir), "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["sample_count"] == 80
    assert payload["alpha"] is not None and 0.5 < payload["alpha"] <= 1.0
    assert len(payload["files"]) == 4
    for path in payload["files"]:
        assert Path(path).exists()

    csv_path = [p for p in payload["files"] if p.endswith(".csv")][0]
    with open(csv_path, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 80
    assert {r["source"] for r in rows} == {"synthetic_mock"}

    analysis_out = tmp_path / "analysis.json"
    result = run_cli("analyze", "--input", csv_path,
                     "--output", str(analysis_out), "--json")
    assert result.returncode == 0, result.stderr
    analysis = json.loads(result.stdout)
    assert analysis["n"] == 80
    assert analysis["reliability"]["alpha"] is not None
    assert json.loads(analysis_out.read_text(encoding="utf-8"))["n"] == 80

    exported = run_cli("export", "--input", csv_path, "--format", "xlsx,html",
                       "--output", str(tmp_path / "exp"), "--json")
    assert exported.returncode == 0, exported.stderr
    assert len(json.loads(exported.stdout)["files"]) == 2


def test_cli_parse_text_survey(tmp_path):
    survey_txt = tmp_path / "survey.txt"
    survey_txt.write_text("学习满意度调查\n我对课程内容满意\n我对教师授课满意\n",
                          encoding="utf-8")
    result = run_cli("parse", "--input", str(survey_txt), "--json")
    assert result.returncode == 0
    assert json.loads(result.stdout)["question_count"] == 2


def test_cli_task_api_unreachable_clear_error():
    result = run_cli("task", "list", "--api-base", "http://127.0.0.1:9/api/v1")
    assert result.returncode == 3
    assert "无法连接本地 API" in result.stderr


def test_mcp_dispatch_offline_tools(tmp_path):
    sys.path.insert(0, str(REPO))
    from mcp_server.server import TOOLS, dispatch

    expected = {
        "list_models", "test_model_connection", "parse_survey",
        "get_survey_schema", "validate_survey", "parse_requirements",
        "validate_config", "estimate_cost", "create_simulation_task",
        "start_task", "get_task_status", "pause_task", "resume_task",
        "cancel_task", "get_samples", "analyze_reliability",
        "analyze_factor", "generate_report", "export_results",
    }
    assert set(TOOLS) == expected
    assert dispatch("list_models", {})["ok"] is True
    rows = [{"sample_id": i, "source": "synthetic_mock",
             "Q1": i % 5 + 1, "Q2": i % 5 + 1, "Q3": (i + 1) % 5 + 1}
            for i in range(40)]
    rel = dispatch("analyze_reliability",
                   {"rows": rows, "question_ids": ["Q1", "Q2", "Q3"]})
    assert rel["ok"] and rel["alpha"] is not None
    exported = dispatch("export_results",
                        {"rows": rows, "formats": ["csv"],
                         "out_dir": str(tmp_path / "mcp-out")})
    assert exported["ok"] and Path(exported["files"][0]).exists()
    assert dispatch("no_such_tool", {})["ok"] is False


def test_mcp_stdio_handshake_and_tools_list():
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "list_models", "arguments": {}}},
    ]
    # MCP 客户端会保持 stdin 打开等待响应；直接关 stdin 会与异步处理竞态，
    # 故用 Popen 逐行读到 3 条响应后再关闭。
    import select
    import time

    proc = subprocess.Popen(
        [sys.executable, "-m", "mcp_server.server"],
        cwd=REPO, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True,
    )
    try:
        for message in messages:
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()
        responses = []
        deadline = time.time() + 30
        while len(responses) < 3 and time.time() < deadline:
            ready, _, _ = select.select([proc.stdout], [], [], 1.0)
            if ready:
                line = proc.stdout.readline()
                if line.strip():
                    responses.append(json.loads(line))
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)
    by_id = {r["id"]: r for r in responses if "id" in r}
    assert by_id[1]["result"]["serverInfo"]["name"] == "surveyflow"
    tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
    assert {"list_models", "analyze_reliability", "export_results"} <= tool_names
    assert len(tool_names) == 19
    call_text = by_id[3]["result"]["content"][0]["text"]
    assert "mock" in call_text
