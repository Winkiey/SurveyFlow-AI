"""导出模块单元测试：多 sheet 读回、公式注入防护、敏感字段过滤、合成标识。"""

import csv
import json

import pytest
from openpyxl import load_workbook

from surveyflow.exporters import (
    export_csv,
    export_html_report,
    export_json,
    export_task,
    export_xlsx,
    sanitize_cell,
    strip_secrets,
)
from surveyflow.statistics import analyze_dataset

SURVEY = {
    "id": "sv1",
    "title": "满意度<script>alert(1)</script>",
    "questions": [
        {"id": f"Q{i}", "type": "likert", "title": f"题{i}", "scale_min": 1,
         "scale_max": 5, "reverse_scored": i == 3,
         "options": [{"id": str(v), "text": f"{v}分", "value": v} for v in range(1, 6)]}
        for i in range(1, 5)
    ],
    "dimensions": [{"id": "D1", "name": "维度一", "question_ids": ["Q1", "Q2", "Q3", "Q4"]}],
}

ROWS = [
    {"sample_id": f"s{i}", "source": "synthetic_mock",
     "Q1": i % 5 + 1, "Q2": i % 5 + 1, "Q3": 5 - i % 5, "Q4": (i + 1) % 5 + 1}
    for i in range(40)
]

EXPECTED_SHEETS = ["原始回答", "数值编码", "题目选项映射", "描述性统计", "信度分析",
                   "题项分析", "相关性矩阵", "因子分析", "数据质量", "任务配置信息",
                   "数据来源说明"]


def test_sanitize_cell_formula_injection():
    for dangerous in ("=SUM(A1:A2)", "+cmd", "-2+3", "@import", "\t=1+1"):
        assert sanitize_cell(dangerous).startswith("'")
    assert sanitize_cell("正常文本") == "正常文本"
    assert sanitize_cell(-3) == -3  # 数值不加前缀
    assert sanitize_cell(3.5) == 3.5


def test_strip_secrets_recursive():
    data = {"api_key": "sk-x", "nested": {"token": "t", "keep": 1},
            "list": [{"password": "p", "v": 2}], "model": "mock"}
    cleaned = strip_secrets(data)
    assert cleaned == {"nested": {"keep": 1}, "list": [{"v": 2}], "model": "mock"}
    assert "sk-x" not in json.dumps(cleaned)


def test_export_csv_injection_and_readback(tmp_path):
    rows = [{"sample_id": "s1", "source": "synthetic_mock",
             "Q1": "=HYPERLINK(\"http://evil\")", "Q2": -3}]
    path = export_csv(rows, tmp_path / "out.csv")
    with open(path, encoding="utf-8-sig") as fh:
        read = list(csv.DictReader(fh))
    assert read[0]["Q1"].startswith("'=")
    assert read[0]["Q2"] == "-3"
    assert read[0]["source"] == "synthetic_mock"


def test_export_json_no_secrets(tmp_path):
    path = export_json({"task": {"api_key": "sk-secret", "id": "t1"}}, tmp_path / "o.json")
    text = open(path, encoding="utf-8").read()
    assert "sk-secret" not in text and "t1" in text


def test_export_xlsx_sheets_readback_and_safety(tmp_path):
    analysis = analyze_dataset(ROWS, {"survey": SURVEY})
    rows = ROWS + [{"sample_id": "evil", "source": "synthetic_mock",
                    "Q1": "=SUM(A1:A9)", "Q2": 3, "Q3": 3, "Q4": 3}]
    path = export_xlsx(rows, SURVEY, analysis,
                       {"id": "t1", "model": "mock", "api_key": "sk-topsecret"},
                       tmp_path / "report.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == EXPECTED_SHEETS

    raw = wb["原始回答"]
    assert raw.freeze_panes == "A2"
    assert raw.auto_filter.ref
    values = [[c.value for c in row] for row in raw.iter_rows()]
    assert values[0][:2] == ["sample_id", "source"]
    assert any(str(v).startswith("'=") for row in values for v in row if v)

    # 全工作簿扫描：不得出现 API Key
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            for v in row:
                assert "sk-topsecret" not in str(v)

    source_text = " ".join(str(v) for row in wb["数据来源说明"].iter_rows(values_only=True)
                           for v in row if v is not None)
    assert "合成" in source_text and "synthetic_mock" in source_text

    rel_text = " ".join(str(v) for row in wb["信度分析"].iter_rows(values_only=True)
                        for v in row if v is not None)
    assert "alpha" in rel_text


def test_export_xlsx_missing_data_does_not_crash(tmp_path):
    path = export_xlsx([], None, None, None, tmp_path / "empty.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == EXPECTED_SHEETS
    note = wb["原始回答"]["A1"].value
    assert "暂无" in str(note)


def test_export_html_report(tmp_path):
    analysis = analyze_dataset(ROWS, {"survey": SURVEY})
    path = export_html_report(analysis, SURVEY, tmp_path / "report.html")
    text = open(path, encoding="utf-8").read()
    assert "合成数据声明" in text
    assert "<svg" in text
    assert "<script>alert(1)</script>" not in text  # 标题已转义
    assert "Cronbach" in text


def test_export_task_formats(tmp_path):
    analysis = analyze_dataset(ROWS, {"survey": SURVEY})
    paths = export_task({"id": "task-1", "api_key": "sk-x"}, ROWS, SURVEY,
                        analysis, ["csv", "json", "xlsx", "html"], tmp_path / "out")
    assert len(paths) == 4
    for p in paths:
        assert open(p, "rb").read(1)
    json_text = open([p for p in paths if p.endswith(".json")][0], encoding="utf-8").read()
    assert "sk-x" not in json_text
    assert "合成" in json_text
    with pytest.raises(ValueError, match="不支持的导出格式"):
        export_task({}, ROWS, SURVEY, analysis, ["docx"], tmp_path / "out2")
