"""一站式流水线：自动结论 / 问卷星格式 / PDF+HTML 报告。"""
import random

import openpyxl
import pytest

from surveyflow.exporters import export_task, wjx_limits
from surveyflow.statistics import analyze_dataset, build_conclusions

SURVEY = {"title": "算法推荐与焦虑（测试）", "questions": [
    {"id": "q1", "type": "single_choice", "title": "性别",
     "options": [{"id": "m", "text": "男", "value": 1},
                 {"id": "f", "text": "女", "value": 2}]},
    {"id": "q2", "type": "multiple_choice", "title": "常用平台",
     "options": [{"id": "a", "text": "抖音", "value": 1},
                 {"id": "b", "text": "小红书", "value": 2}]},
    *[{"id": f"q{j}", "type": "likert", "title": f"焦虑量表{j}"}
      for j in range(3, 9)],
]}


def make_rows(n=100, seed=3):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        trait = rng.gauss(0, 1)
        rows.append({
            "sample_id": f"s{i}", "source": "synthetic",
            "answers": {"q1": "m" if i % 2 else "f", "q2": ["a", "b"],
                        **{f"q{j}": max(1, min(5, round(3 + trait + rng.gauss(0, 0.6))))
                           for j in range(3, 9)}}})
    return rows


def full_analysis(rows):
    a = analyze_dataset(rows, {"survey": SURVEY})
    a["conclusions"] = build_conclusions(a, SURVEY)
    return a


def test_conclusions_cover_alpha_kmo_bartlett_synthetic():
    a = full_analysis(make_rows())
    codes = [c["code"] for c in a["conclusions"]]
    assert any(c.startswith("alpha_") for c in codes)
    assert any(c.startswith("kmo_") for c in codes)
    assert any(c.startswith("bartlett_") for c in codes)
    assert codes[-1] == "synthetic_notice"
    assert all(c["text"] and c["level"] in ("ok", "warn", "bad", "info")
               for c in a["conclusions"])


def test_conclusions_name_low_citc_and_negative():
    analysis = {"reliability": {"applicable": True, "alpha": 0.49,
                                "citc": {"q3": 0.42, "q4": 0.02, "q5": -0.31},
                                "per_dimension": {}},
                "kmo": {"overall": 0.55}, "bartlett": {"p_value": 0.2},
                "data_quality": {"n": 100, "duplicate_answer_rows": 0}}
    conclusions = build_conclusions(analysis, SURVEY)
    by_code = {c["code"]: c for c in conclusions}
    assert by_code["alpha_low"]["level"] == "bad"
    assert "q4" in by_code["citc_low"]["text"]
    assert "焦虑量表4" in by_code["citc_low"]["text"]  # 点名带题目标题
    assert by_code["citc_negative"]["params"]["items"] == ["q5"]
    assert by_code["kmo_low"]["level"] == "bad"
    assert by_code["bartlett_ns"]["level"] == "bad"
    # 不许建议删数据凑指标
    assert "不要靠删数据" in by_code["alpha_low"]["text"]


def test_wjx_export_structure(tmp_path):
    rows = make_rows(100)
    paths = export_task({"id": "t1"}, rows, SURVEY, None, ["wjx"], tmp_path)
    assert len(paths) == 1 and "wjx_synthetic_import" in paths[0]
    ws = openpyxl.load_workbook(paths[0]).active
    headers = [c.value for c in ws[1]]
    assert headers[0] == "1.性别" and headers[1] == "2.常用平台"
    assert headers[-1] == "数据来源"
    assert not any("sample_id" in str(h) for h in headers)  # 无元数据列
    assert ws.max_row == 101  # 表头 + 100 份答卷
    first = [c.value for c in ws[2]]
    assert first[0] in ("男", "女")          # 选项文本，不是编码
    assert first[1] == "抖音、小红书"        # 多选文本连接
    assert all(isinstance(v, int) and 1 <= v <= 5 for v in first[2:8])  # 量表分值
    assert first[-1] == "synthetic 合成模拟"


def test_wjx_source_col_optional(tmp_path):
    paths = export_task({"id": "t1"}, make_rows(5), SURVEY, None, ["wjx"],
                        tmp_path, {"include_source_col": False})
    ws = openpyxl.load_workbook(paths[0]).active
    assert ws.max_column == len(SURVEY["questions"])


def test_wjx_limits_warnings():
    over_cols = wjx_limits(25, 100)  # 老大 25 题问卷 + 来源列 = 26 列
    assert over_cols["columns"] == 26 and over_cols["cols_over_free_limit"]
    assert "免费版导不进去" in over_cols["warnings"][0]
    assert "破坏答卷完整性" in over_cols["warnings"][0]
    over_rows = wjx_limits(8, 25000)
    assert over_rows["rows_over_limit"] and over_rows["split_files"] == 3
    ok = wjx_limits(8, 100)
    assert ok["warnings"] == [] and not ok["cols_over_free_limit"]


def test_wjx_row_split_files(tmp_path):
    rows = make_rows(10001, seed=5)
    paths = export_task({"id": "big"}, rows, SURVEY, None, ["wjx"], tmp_path)
    assert len(paths) == 2
    counts = [openpyxl.load_workbook(p, read_only=True).active.max_row - 1
              for p in paths]
    assert counts == [10000, 1]


def test_wjx_requires_survey_structure(tmp_path):
    with pytest.raises(ValueError, match="问卷结构"):
        export_task({"id": "t"}, make_rows(3), {"questions": []}, None,
                    ["wjx"], tmp_path)


def test_pdf_and_html_report_complete(tmp_path):
    rows = make_rows()
    task = {"id": "t1", "name": "演示任务",
            "usage": {"recorded": True, "provider": "deepseek",
                      "model": "deepseek-flash", "prompt_tokens": 1000,
                      "completion_tokens": 200, "total_tokens": 1200,
                      "requests": 100}}
    paths = export_task(task, rows, SURVEY, full_analysis(rows),
                        ["pdf", "html"], tmp_path)
    pdf = [p for p in paths if p.endswith(".pdf")][0]
    assert open(pdf, "rb").read(5) == b"%PDF-"
    html_text = open([p for p in paths if p.endswith(".html")][0],
                     encoding="utf-8").read()
    for needle in ("合成数据声明", "概览", "自动结论", "Token 用量",
                   "deepseek-flash", "1200", "描述性统计", "信度分析",
                   "CITC", "效度分析", "KMO", "Bartlett", "相关性矩阵",
                   "数据质量"):
        assert needle in html_text, needle
