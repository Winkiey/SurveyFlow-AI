"""流式导出测试（KI-007）：迭代器/工厂输入与 list 旧行为一致。

覆盖：11 sheet 名/行数/抽查值、公式注入转义、合成标识、密钥过滤
（含样本行敏感键）、描述统计流式收集对拍 descriptive_stats、
CSV/JSON 流式格式、export_task 多格式工厂、后端 API 导出下载。
"""
from __future__ import annotations

import csv
import json

import pytest
from openpyxl import load_workbook

from surveyflow.exporters import (
    export_csv,
    export_json,
    export_task,
    export_xlsx,
    strip_secrets,
)
from surveyflow.statistics import analyze_dataset, descriptive_stats

SURVEY = {
    "id": "sv1", "title": "满意度",
    "questions": [
        {"id": f"Q{i}", "type": "likert", "title": f"题{i}", "scale_min": 1,
         "scale_max": 5, "reverse_scored": i == 3,
         "options": [{"id": str(v), "text": f"{v}分", "value": v}
                     for v in range(1, 6)]}
        for i in range(1, 5)
    ] + [{"id": "Q5", "type": "text_short", "title": "建议"}],
}
ROWS = [
    {"sample_id": f"s{i}", "source": "synthetic_mock",
     "answers": [{"question_id": "Q1", "value": i % 5 + 1},
                 {"question_id": "Q2", "value": i % 5 + 1},
                 {"question_id": "Q3", "value": 5 - i % 5},
                 {"question_id": "Q4", "value": (i + 1) % 5 + 1},
                 {"question_id": "Q5", "value": "希望增加练习" if i % 3 else None}]}
    for i in range(40)
]
EXPECTED_SHEETS = ["原始回答", "数值编码", "题目选项映射", "描述性统计",
                   "信度分析", "题项分析", "相关性矩阵", "因子分析",
                   "数据质量", "任务配置信息", "数据来源说明"]


def _sheet_values(wb, name):
    return [[c.value for c in row] for row in wb[name].iter_rows()]


def test_xlsx_factory_matches_list(tmp_path):
    analysis = analyze_dataset(ROWS, {"survey": SURVEY})
    cfg = {"id": "t1", "model": "mock", "api_key": "sk-topsecret"}
    p_list = export_xlsx(list(ROWS), SURVEY, analysis, cfg,
                         tmp_path / "list.xlsx")
    calls = []

    def factory():
        calls.append(1)
        return (r for r in ROWS)

    p_stream = export_xlsx(factory, SURVEY, analysis, cfg,
                           tmp_path / "stream.xlsx")
    assert calls == [1]  # 单遍迭代，不重复拉取
    wb_list, wb_stream = load_workbook(p_list), load_workbook(p_stream)
    assert wb_stream.sheetnames == EXPECTED_SHEETS == wb_list.sheetnames
    for name in EXPECTED_SHEETS:
        assert _sheet_values(wb_stream, name) == _sheet_values(wb_list, name), name
    raw = wb_stream["原始回答"]
    assert raw.max_row == 41  # 表头 + 40 条
    assert raw.freeze_panes == "A2"
    assert raw.auto_filter.ref == "A1:G41"
    header = raw["A1"]
    assert header.font.bold and "FFFFFF" in str(header.font.color.rgb)
    assert "2F5597" in str(header.fill.fgColor.rgb)
    # 密钥不进任何 sheet；合成标识在来源说明
    for ws in wb_stream.worksheets:
        for row in ws.iter_rows(values_only=True):
            assert all("sk-topsecret" not in str(v) for v in row if v is not None)
    source_text = " ".join(str(v) for row in _sheet_values(wb_stream, "数据来源说明")
                           for v in row if v is not None)
    assert "合成" in source_text and "synthetic_mock" in source_text


def test_xlsx_one_shot_iterator_injection_and_secret_row_key(tmp_path):
    rows = (r for r in [
        {"sample_id": "evil", "source": "synthetic", "api_key": "sk-row",
         "Q1": "=SUM(A1:A9)", "Q2": "@cmd", "Q3": 3, "Q4": 3, "Q5": "+x"},
        {"sample_id": "s2", "source": "real", "Q1": 2, "Q2": 2, "Q3": 2,
         "Q4": 2, "Q5": "正常"},
    ])
    path = export_xlsx(rows, SURVEY, None, {"id": "t"}, tmp_path / "o.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == EXPECTED_SHEETS
    values = _sheet_values(wb, "原始回答")
    assert "api_key" not in values[0]
    flat = [str(v) for row in values for v in row if v is not None]
    assert "'=SUM(A1:A9)" in flat and "'@cmd" in flat and "'+x" in flat
    assert all("sk-row" not in v for v in flat)
    source = {r[0]: r[1] for r in _sheet_values(wb, "数据来源说明")[1:]}
    assert source["样本总数"] == 2 and source["合成样本数"] == 1


def test_xlsx_descriptive_fallback_matches_descriptive_stats(tmp_path):
    """无 analysis 时流式收集的描述统计与 descriptive_stats 对拍。"""
    rows = [
        {"sample_id": f"s{i}", "source": "synthetic",
         "Q1": (i % 5 + 1) if i % 7 else None,          # 数值+缺失
         "Q2": str(i % 5 + 1),                          # 数字字符串
         "Q3": ["a", "b"][i % 2],                       # 文本（众数）
         "Q4": True if i % 2 else False,                # 布尔
         "Q5": ["x", "y"] if i % 3 else ""}             # 列表+空串缺失
        for i in range(60)
    ]
    path = export_xlsx((r for r in rows), SURVEY, None, None,
                       tmp_path / "d.xlsx")
    wb = load_workbook(path)
    desc = {r[0]: r for r in _sheet_values(wb, "描述性统计")[1:]}
    expected = descriptive_stats(rows, ["Q1", "Q2", "Q3", "Q4", "Q5"])
    headers = _sheet_values(wb, "描述性统计")[0]
    for qid, exp in expected.items():
        for idx, field in enumerate(headers[1:], start=1):
            got = desc[qid][idx]
            if isinstance(exp[field], float):
                assert got == pytest.approx(exp[field]), (qid, field)
            else:
                assert got == exp[field], (qid, field)


def test_xlsx_empty_iterator_notes(tmp_path):
    path = export_xlsx(iter(()), None, None, None, tmp_path / "e.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == EXPECTED_SHEETS
    assert "暂无" in str(wb["原始回答"]["A1"].value)
    assert "暂无" in str(wb["数值编码"]["A1"].value)


def test_csv_streaming_matches_list_and_drops_secret_key(tmp_path):
    rows = [{"sample_id": "s1", "source": "synthetic", "token": "sk-t",
             "Q1": "=HYPERLINK(\"http://evil\")"},
            {"sample_id": "s2", "source": "synthetic", "Q1": 3, "extra": "x"}]
    p_list = export_csv(list(rows), tmp_path / "a.csv")
    p_stream = export_csv((r for r in rows), tmp_path / "b.csv")
    text_list = open(p_list, encoding="utf-8-sig").read()
    assert open(p_stream, encoding="utf-8-sig").read() == text_list
    assert "sk-t" not in text_list and "token" not in text_list.splitlines()[0]
    with open(p_stream, encoding="utf-8-sig") as fh:
        read = list(csv.DictReader(fh))
    assert read[0]["Q1"].startswith("'=")
    assert read[1]["extra"] == "x"  # peek 内异构键保留


def test_csv_iterator_late_heterogeneous_key_dropped_but_list_exact(tmp_path):
    """取舍锁定：迭代器 peek（200 行）后才出现的键丢弃；list 全量扫键保留。"""
    rows = [{"sample_id": f"s{i}", "source": "synthetic", "Q1": 1}
            for i in range(250)]
    rows.append({"sample_id": "late", "source": "synthetic", "Q1": 1,
                 "late_field": "v"})
    p_stream = export_csv((r for r in rows), tmp_path / "s.csv")
    assert "late_field" not in open(p_stream, encoding="utf-8-sig").readline()
    p_list = export_csv(list(rows), tmp_path / "l.csv")
    assert "late_field" in open(p_list, encoding="utf-8-sig").readline()
    # columns= 可显式钉住，迭代器也不丢
    p_cols = export_csv((r for r in rows), tmp_path / "c.csv",
                        columns=["sample_id", "source", "Q1", "late_field"])
    with open(p_cols, encoding="utf-8-sig") as fh:
        assert list(csv.DictReader(fh))[-1]["late_field"] == "v"


def test_json_streaming_format_and_secrets(tmp_path):
    data = {"task": {"id": "t1", "api_key": "sk-x"},
            "samples": ({"sample_id": f"s{i}", "source": "synthetic",
                         "nested": {"token": "sk-y", "v": i}}
                        for i in range(3)),
            "empty_dict": {}, "empty_list": [], "pair": (1, "二"),
            "nothing": None}
    path = export_json(data, tmp_path / "o.json")
    text = open(path, encoding="utf-8").read()
    expected = json.dumps(strip_secrets({
        "task": {"id": "t1", "api_key": "sk-x"},
        "samples": [{"sample_id": f"s{i}", "source": "synthetic",
                     "nested": {"token": "sk-y", "v": i}} for i in range(3)],
        "empty_dict": {}, "empty_list": [], "pair": [1, "二"],
        "nothing": None}), ensure_ascii=False, indent=2)
    assert text == expected
    assert "sk-x" not in text and "sk-y" not in text


def test_export_task_factory_multi_format(tmp_path):
    analysis = analyze_dataset(ROWS, {"survey": SURVEY})
    calls = []

    def factory():
        calls.append(1)
        return iter(ROWS)

    paths = export_task({"id": "task-1", "api_key": "sk-x"}, factory, SURVEY,
                        analysis, ["csv", "json", "xlsx", "html"],
                        tmp_path / "out")
    assert len(paths) == 4 and len(calls) == 3  # html 不吃样本
    payload = json.loads(open([p for p in paths if p.endswith(".json")][0],
                              encoding="utf-8").read())
    assert len(payload["samples"]) == 40
    assert payload["samples"][0]["Q1"] == ROWS[0]["answers"][0]["value"]
    assert "合成" in payload["synthetic_data_notice"]
    wb = load_workbook([p for p in paths if p.endswith(".xlsx")][0])
    assert wb["原始回答"].max_row == 41


def test_export_task_one_shot_iterator_multi_format(tmp_path):
    paths = export_task({"id": "t"}, (r for r in ROWS), SURVEY, None,
                        ["csv", "json"], tmp_path / "out")
    payload = json.loads(open(paths[1], encoding="utf-8").read())
    assert len(payload["samples"]) == 40
    with open(paths[0], encoding="utf-8-sig") as fh:
        assert len(list(csv.DictReader(fh))) == 40


def test_backend_export_xlsx_download(tmp_path):
    """API 契约不变：POST /exports 落盘生成，download 流式下发可读回。"""
    from fastapi.testclient import TestClient

    from backend.app.main import create_app

    app = create_app(database_url=f"sqlite:///{tmp_path}/t.db",
                     data_dir=tmp_path / "data")
    with TestClient(app) as client:
        survey = client.post("/api/v1/surveys/parse", json={
            "format": "json",
            "content": json.dumps({"survey": SURVEY}),
        }).json()["data"]["survey"]
        task = client.post("/api/v1/tasks", json={
            "name": "stream-export", "survey_id": survey["id"],
            "config": {"name": "stream-export", "sample_count": 30,
                       "batch_size": 10, "concurrency": 2,
                       "random_seed": 3}}).json()["data"]
        client.post(f"/api/v1/tasks/{task['id']}/start", json={})
        for _ in range(200):
            state = client.get(f"/api/v1/tasks/{task['id']}").json()["data"]
            if state["status"] in ("completed", "failed", "cancelled"):
                break
        assert state["status"] == "completed", state
        exported = client.post("/api/v1/exports", json={
            "task_id": task["id"], "formats": ["xlsx", "csv", "json"]})
        assert exported.status_code == 201, exported.text
        exports = exported.json()["data"]["exports"]
        assert [e["format"] for e in exports] == ["xlsx", "csv", "json"]
        dl = client.get(exports[0]["download_url"])
        assert dl.status_code == 200
        xlsx_path = tmp_path / "dl.xlsx"
        xlsx_path.write_bytes(dl.content)
        wb = load_workbook(xlsx_path)
        assert wb.sheetnames == EXPECTED_SHEETS
        assert wb["原始回答"].max_row == 31
        assert wb["原始回答"].auto_filter.ref
        payload = json.loads(client.get(exports[2]["download_url"]).content)
        assert len(payload["samples"]) == 30
        assert all(s["source"] == "synthetic" for s in payload["samples"])
