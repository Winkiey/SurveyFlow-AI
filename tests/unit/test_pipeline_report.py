"""一站式流水线：自动结论 / 问卷星格式 / PDF+HTML 报告。"""
import random

import openpyxl
import pytest

from surveyflow.exporters import export_task, wjx_limits
from surveyflow.statistics import (
    analyze_dataset,
    build_conclusions,
    expand_scale_rows,
    reliability,
)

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


def _survey_25():
    """老大真实问卷形状：25 题，量表仅 q14-q19，其余单选/多选。"""
    questions = []
    for j in range(1, 26):
        if 14 <= j <= 19:
            questions.append({"id": f"q{j}", "type": "likert",
                              "title": f"量表题{j}"})
        elif j in (4, 7):
            questions.append({"id": f"q{j}", "type": "multiple_choice",
                              "title": f"多选题{j}"})
        else:
            questions.append({"id": f"q{j}", "type": "single_choice",
                              "title": f"单选题{j}"})
    return {"title": "算法推荐对大学生心理焦虑影响的问卷（测试）",
            "questions": questions}


def _rows_25(n=100, seed=11):
    """单选答案为数值编码（真实 DeepSeek 修复后形状），量表 1-5。"""
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        trait = rng.gauss(0, 1)
        answers = {}
        for j in range(1, 26):
            if 14 <= j <= 19:
                answers[f"q{j}"] = max(1, min(5, round(
                    3 + trait + rng.gauss(0, 0.9))))
            elif j in (4, 7):
                answers[f"q{j}"] = [rng.randint(1, 4)]
            else:  # 单选数值编码：与量表无关的随机编码
                answers[f"q{j}"] = rng.randint(1, 4)
        rows.append({"sample_id": f"s{i}", "source": "synthetic",
                     "answers": answers})
    return rows


def test_report_reliability_only_scale_items_25q():
    """回归：报告信度口径曾把单选数值编码当量表题，α 与单独接口不一致。"""
    survey, rows = _survey_25(), _rows_25()
    a = analyze_dataset(rows, {"survey": survey})
    a["conclusions"] = build_conclusions(a, survey)
    scale_ids = [f"q{j}" for j in range(14, 20)]
    rel = a["reliability"]
    assert rel["question_ids"] == scale_ids and rel["k"] == 6
    assert a["scale_question_ids"] == scale_ids
    assert a["correlation"]["question_ids"] == scale_ids
    assert a["kmo"]["question_ids"] == scale_ids
    assert a["bartlett"]["question_ids"] == scale_ids
    assert set(a["efa"]["loadings"]) == set(scale_ids)
    # 与单独 reliability（同口径展开）α 完全一致
    stat_rows, qids, _ = expand_scale_rows(rows, survey)
    direct = reliability(stat_rows, qids, [], 1, 5, None, auto_detect=False)
    assert rel["alpha"] == direct["alpha"]
    assert rel["citc"] == direct["citc"]
    # 描述统计仍含全部题
    assert "q1" in a["descriptive"] and "q25" in a["descriptive"]
    # 结论点名只针对量表题，绝不出现 q2/q3/q5 等单选题
    for c in a["conclusions"]:
        for item in c["params"].get("items", []):
            assert item in scale_ids, c
    citc_text = " ".join(c["text"] for c in a["conclusions"]
                         if c["code"].startswith("citc"))
    for j in (2, 3, 5, 6, 8):
        assert f"q{j}（" not in citc_text


def test_no_scale_questions_no_numeric_fallback():
    """有问卷结构但无量表题：信度不可计算，不拿单选编码兜底。"""
    survey = {"title": "纯单选", "questions": [
        {"id": f"q{j}", "type": "single_choice", "title": f"单选{j}"}
        for j in range(1, 7)]}
    rng = random.Random(1)
    rows = [{"sample_id": f"s{i}", "source": "synthetic",
             "answers": {f"q{j}": rng.randint(1, 5) for j in range(1, 7)}}
            for i in range(50)]
    a = analyze_dataset(rows, {"survey": survey})
    assert a["reliability"]["applicable"] is False
    assert a["reliability"]["alpha"] is None
    assert a["reliability"]["k"] == 0
    assert a["scale_question_ids"] == []


def test_matrix_likert_subitems_in_reliability():
    """矩阵量表题展开数值子题参与信度，单选编码不混入。"""
    survey = {"title": "矩阵", "questions": [
        {"id": "q1", "type": "single_choice", "title": "性别"},
        {"id": "q2", "type": "matrix_likert", "title": "焦虑矩阵",
         "rows": [{"id": f"r{j}", "text": f"子题{j}"} for j in range(1, 5)],
         "columns": [{"id": f"c{j}", "text": str(j), "value": j}
                     for j in range(1, 6)]}]}
    rng = random.Random(2)
    rows = []
    for i in range(80):
        trait = rng.gauss(0, 1)
        rows.append({"sample_id": f"s{i}", "source": "synthetic", "answers": {
            "q1": rng.randint(1, 2),
            "q2": {f"r{j}": f"c{max(1, min(5, round(3 + trait + rng.gauss(0, 0.6))))}"
                   for j in range(1, 5)}}})
    a = analyze_dataset(rows, {"survey": survey})
    assert a["reliability"]["question_ids"] == [f"q2:r{j}" for j in range(1, 5)]
    assert a["reliability"]["k"] == 4
    assert a["reliability"]["alpha"] is not None
    assert a["item_titles"]["q2:r1"] == "焦虑矩阵 · 子题1"
