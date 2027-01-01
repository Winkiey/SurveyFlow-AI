"""统计模块单元测试：固定数据集 + 独立手算公式 + pingouin/factor_analyzer 对拍。

对拍库未安装时相应测试 skip（核心实现不依赖它们）。
"""

import copy
import math
import random
import statistics

import pytest

from surveyflow.statistics import (
    alpha_if_item_deleted,
    analyze_dataset,
    bartlett,
    citc,
    correlation_matrix,
    cronbach_alpha,
    descriptive_stats,
    efa,
    kmo,
    mcdonalds_omega,
    normalize_rows,
    reliability,
    reverse_score,
    standardized_alpha,
)

# 固定数据集（手算对照用）
FIXED = [
    [4, 5, 4, 5],
    [3, 3, 4, 3],
    [5, 5, 5, 4],
    [2, 3, 2, 3],
    [4, 4, 3, 4],
    [1, 2, 2, 1],
    [5, 4, 5, 5],
    [3, 4, 3, 2],
]


def hand_alpha(data):
    """独立手算：statistics.variance（样本方差）实现标准公式。"""
    k = len(data[0])
    item_vars = [statistics.variance([r[j] for r in data]) for j in range(k)]
    total_var = statistics.variance([sum(r) for r in data])
    return k / (k - 1) * (1 - sum(item_vars) / total_var)


def test_alpha_perfect_correlation_is_one():
    data = [[i, i, i] for i in range(1, 11)]
    assert cronbach_alpha(data) == pytest.approx(1.0, abs=1e-9)
    assert standardized_alpha(data) == pytest.approx(1.0, abs=1e-9)
    assert mcdonalds_omega(data) == pytest.approx(1.0, abs=1e-9)
    assert citc(data) == pytest.approx([1.0, 1.0, 1.0], abs=1e-9)
    assert alpha_if_item_deleted(data) == pytest.approx([1.0, 1.0, 1.0], abs=1e-9)


def test_alpha_orthogonal_items_is_zero():
    # 三列两两正交（相关为 0）、方差相等 => alpha 与标准化 alpha 严格为 0
    q1 = [1, 1, 1, 1, -1, -1, -1, -1]
    q2 = [1, 1, -1, -1, 1, 1, -1, -1]
    q3 = [1, -1, 1, -1, 1, -1, 1, -1]
    data = [list(r) for r in zip(q1, q2, q3, strict=False)]
    assert cronbach_alpha(data) == pytest.approx(0.0, abs=1e-9)
    assert standardized_alpha(data) == pytest.approx(0.0, abs=1e-9)
    assert citc(data) == pytest.approx([0.0, 0.0, 0.0], abs=1e-9)


def test_alpha_matches_hand_formula():
    assert cronbach_alpha(FIXED) == pytest.approx(hand_alpha(FIXED), abs=1e-9)


def test_alpha_matches_pingouin():
    pg = pytest.importorskip("pingouin")
    pd = pytest.importorskip("pandas")
    expected = float(pg.cronbach_alpha(pd.DataFrame(FIXED, columns=list("abcd")))[0])
    assert cronbach_alpha(FIXED) == pytest.approx(expected, abs=1e-6)


def test_alpha_if_deleted_and_citc_hand_check():
    # 删第 j 题的 alpha 应等于对剩余矩阵手算
    result = alpha_if_item_deleted(FIXED)
    for j in range(4):
        rest = [[v for i, v in enumerate(r) if i != j] for r in FIXED]
        assert result[j] == pytest.approx(hand_alpha(rest), abs=1e-9)
    # CITC：题与“其余总分”的 Pearson 相关，独立实现对照
    def pearson(x, y):
        mx, my = statistics.mean(x), statistics.mean(y)
        num = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=False))
        den = math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
        return num / den

    totals = [sum(r) for r in FIXED]
    for j in range(4):
        item = [r[j] for r in FIXED]
        rest_total = [t - v for t, v in zip(totals, item, strict=False)]
        assert citc(FIXED)[j] == pytest.approx(pearson(item, rest_total), abs=1e-9)


def test_alpha_errors_are_chinese_value_error():
    with pytest.raises(ValueError, match="至少需要 2 道题"):
        cronbach_alpha([[1], [2], [3]])
    with pytest.raises(ValueError, match="总分方差为 0"):
        cronbach_alpha([[3, 3], [3, 3], [3, 3]])


def test_reverse_score():
    assert reverse_score(1, 1, 5) == 5
    assert reverse_score(5, 1, 5) == 1
    assert reverse_score(3, 1, 5) == 3
    assert reverse_score(None, 1, 5) is None
    assert reverse_score(2, 0, 10) == 8


def test_normalize_rows_both_formats():
    flat = [{"sample_id": "s1", "source": "synthetic_mock", "Q1": 4, "Q2": 5}]
    sample = [{"sample_id": "s1", "source": "synthetic_mock",
               "answers": [{"question_id": "Q1", "type": "likert", "value": 4},
                           {"question_id": "Q2", "type": "likert", "value": 5}]}]
    assert normalize_rows(flat) == normalize_rows(sample)
    assert descriptive_stats(sample, ["Q1"])["Q1"]["mean"] == 4


def test_descriptive_known_values():
    rows = [{"Q1": v} for v in (1, 2, 3, 4)] + [{"Q1": None}]
    d = descriptive_stats(rows, ["Q1"])["Q1"]
    assert d["n"] == 5 and d["valid"] == 4 and d["missing"] == 1
    assert d["missing_rate"] == pytest.approx(0.2)
    assert d["mean"] == pytest.approx(2.5)
    assert d["median"] == pytest.approx(2.5)
    assert d["var"] == pytest.approx(5 / 3)
    assert d["std"] == pytest.approx(math.sqrt(5 / 3))
    assert d["min"] == 1 and d["max"] == 4
    assert d["skew"] == pytest.approx(0.0, abs=1e-9)
    assert d["frequencies"]["1"]["count"] == 1


def _rows_from(data, qids, source="synthetic_mock"):
    return [{"sample_id": f"s{i}", "source": source,
             **dict(zip(qids, row, strict=False))} for i, row in enumerate(data)]


def test_reliability_with_reverse_item_and_dimensions():
    rng = random.Random(7)
    data = []
    for _ in range(120):
        trait = rng.gauss(0, 1)
        vals = [max(1, min(5, round(3 + trait + rng.gauss(0, 0.5)))) for _ in range(3)]
        # Q4 为反向题原始分
        vals.append(6 - max(1, min(5, round(3 + trait + rng.gauss(0, 0.5)))))
        data.append(vals)
    rows = _rows_from(data, ["Q1", "Q2", "Q3", "Q4"])
    with_rev = reliability(rows, ["Q1", "Q2", "Q3", "Q4"], reverse_ids=["Q4"],
                           dimensions=[{"id": "D1", "name": "维度一",
                                        "question_ids": ["Q1", "Q2"]}])
    without = reliability(rows, ["Q1", "Q2", "Q3", "Q4"])
    assert with_rev["applicable"] and with_rev["alpha"] > 0.7
    assert without["alpha"] < with_rev["alpha"] - 0.2
    assert set(with_rev["citc"]) == {"Q1", "Q2", "Q3", "Q4"}
    assert with_rev["per_dimension"]["维度一"]["alpha"] is not None
    assert with_rev["mcdonalds_omega"] > 0.7


def test_reliability_not_applicable_and_warnings():
    rows = _rows_from([[3, 3], [3, 3], [3, 3]], ["Q1", "Q2"])
    one = reliability(rows, ["Q1"])
    assert one["applicable"] is False and "至少需要 2" in one["error"]
    zero = reliability(rows, ["Q1", "Q2"])
    assert zero["applicable"] is False
    assert any("零方差" in w for w in zero["warnings"])


def test_correlation_pearson_and_spearman():
    rows = _rows_from([[1, 2, 5], [2, 4, 4], [3, 6, 3], [4, 8, 2], [5, 10, 1]],
                      ["Q1", "Q2", "Q3"])
    pearson = correlation_matrix(rows, ["Q1", "Q2", "Q3"], "pearson")
    assert pearson["matrix"][0][1] == pytest.approx(1.0)
    assert pearson["matrix"][0][2] == pytest.approx(-1.0)
    spearman = correlation_matrix(
        _rows_from([[1, 1], [2, 8], [3, 27], [4, 64]], ["Q1", "Q2"]),
        ["Q1", "Q2"], "spearman")
    assert spearman["matrix"][0][1] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        correlation_matrix(rows, ["Q1"], "kendall")


def _correlated_rows(n=200, seed=3):
    rng = random.Random(seed)
    data = []
    for _ in range(n):
        f1, f2 = rng.gauss(0, 1), rng.gauss(0, 1)
        row = [3 + f1 + rng.gauss(0, 0.4) for _ in range(3)] + \
              [3 + f2 + rng.gauss(0, 0.4) for _ in range(3)]
        data.append(row)
    return _rows_from(data, [f"Q{i}" for i in range(1, 7)]), data


def test_kmo_bartlett_properties_and_factor_analyzer():
    rows, data = _correlated_rows()
    qids = [f"Q{i}" for i in range(1, 7)]
    k = kmo(rows, qids)
    b = bartlett(rows, qids)
    assert k["applicable"] and k["overall"] > 0.6
    assert set(k["per_item"]) == set(qids)
    assert b["df"] == 15 and b["p_value"] < 0.001 and b["chi2"] > 0

    fa = pytest.importorskip("factor_analyzer")
    pd = pytest.importorskip("pandas")
    df = pd.DataFrame(data, columns=qids)
    _per_item, overall = fa.calculate_kmo(df)
    assert k["overall"] == pytest.approx(float(overall), abs=1e-6)
    chi2, p_value = fa.calculate_bartlett_sphericity(df)
    assert b["chi2"] == pytest.approx(float(chi2), abs=1e-4)
    assert b["p_value"] == pytest.approx(float(p_value), abs=1e-9)


def test_bartlett_orthogonal_items_not_significant():
    q1 = [1, 1, 1, 1, -1, -1, -1, -1] * 5
    q2 = [1, 1, -1, -1, 1, 1, -1, -1] * 5
    q3 = [1, -1, 1, -1, 1, -1, 1, -1] * 5
    rows = _rows_from([list(r) for r in zip(q1, q2, q3, strict=False)], ["Q1", "Q2", "Q3"])
    b = bartlett(rows, ["Q1", "Q2", "Q3"])
    assert b["chi2"] == pytest.approx(0.0, abs=1e-6)
    assert b["p_value"] == pytest.approx(1.0, abs=1e-6)


def test_efa_two_factor_structure():
    rows, _ = _correlated_rows()
    qids = [f"Q{i}" for i in range(1, 7)]
    result = efa(rows, qids, n_factors=2)
    assert result["applicable"] and result["n_factors"] == 2
    assert sum(result["eigenvalues"]) == pytest.approx(6.0, abs=1e-6)
    assert all(0 <= c <= 1.0001 for c in result["communalities"].values())
    # Q1-Q3 与 Q4-Q6 应分别在不同因子上载荷最高
    def top_factor(q):
        loadings = result["loadings"][q]
        return max(range(2), key=lambda j: abs(loadings[j]))
    assert top_factor("Q1") == top_factor("Q2") == top_factor("Q3")
    assert top_factor("Q4") == top_factor("Q5") == top_factor("Q6")
    assert top_factor("Q1") != top_factor("Q4")
    assert result["cumulative_variance"][-1] > 0.6


def test_analyze_dataset_summary_and_data_quality():
    rows, _ = _correlated_rows(n=60)
    rows.append(dict(rows[0]))  # 重复 sample_id + 重复回答
    rows.append({"sample_id": "straight", "source": "real",
                 **{f"Q{i}": 3 for i in range(1, 7)}})
    original = copy.deepcopy(rows)
    survey = {"id": "s", "title": "t",
              "questions": [{"id": f"Q{i}", "type": "likert", "title": f"Q{i}",
                             "scale_min": 1, "scale_max": 5} for i in range(1, 7)],
              "dimensions": [{"id": "D1", "name": "一",
                              "question_ids": ["Q1", "Q2", "Q3"]}]}
    result = analyze_dataset(rows, {"survey": survey, "efa": True})
    assert rows == original, "统计不得修改原始记录"
    for key in ("descriptive", "reliability", "correlation", "kmo",
                "bartlett", "efa", "data_quality"):
        assert key in result
    quality = result["data_quality"]
    assert quality["duplicate_sample_ids"]
    assert quality["straightline_count"] >= 1
    assert quality["synthetic_count"] == 61
    assert quality["real_or_unknown_count"] == 1
    assert "合成" in result["synthetic_data_notice"]

    off = analyze_dataset(rows, {"survey": survey, "efa": False, "kmo": False})
    assert "efa" not in off and "kmo" not in off


def _exported_dataset_rows(n=100):
    """与真实导出回导入同形状：元数据列 + 文本选项题 + q14-q19 数值量表。"""
    rng = random.Random(7)
    rows = []
    for i in range(n):
        latent = rng.gauss(0, 1)
        row = {"sample_id": f"sample_{i}", "source": "synthetic",
               "survey_id": "survey_x", "survey_version": 1,
               "validation": "ok", "created_at": "2027-01-01T00:00:00",
               "metadata": "{}"}
        for q in range(1, 26):
            if 14 <= q <= 19:
                row[f"q{q}"] = max(1, min(5, round(3 + latent + rng.gauss(0, 0.7))))
            else:
                row[f"q{q}"] = rng.choice(["男", "女", "大一", "大二"])
        rows.append(row)
    return rows


def test_reliability_auto_detects_numeric_items_in_exported_dataset():
    rows = _exported_dataset_rows()
    rel = reliability(rows, [], [], 1, 5, "")
    assert rel["applicable"] is True
    assert rel["question_ids"] == [f"q{q}" for q in range(14, 20)]
    assert rel["k"] == 6 and rel["alpha"] is not None and rel["alpha"] > 0.7
    assert rel["per_dimension"] == {}


def test_analyze_dataset_excludes_meta_columns_everywhere():
    rows = _exported_dataset_rows()
    out = analyze_dataset(rows, {})
    assert out["numeric_question_ids"] == [f"q{q}" for q in range(14, 20)]
    for meta in ("sample_id", "source", "survey_id", "survey_version",
                 "validation", "created_at", "metadata"):
        assert meta not in out["descriptive"]
        assert meta not in out["correlation"]["question_ids"]
        assert meta in out["excluded_meta_columns"]
    assert out["correlation"]["question_ids"] == out["numeric_question_ids"]
    assert out["kmo"]["overall"] is not None
    assert out["bartlett"]["p_value"] is not None
    assert out["reliability"]["alpha"] is not None
    # 描述统计保留文本题（频数），但不含元数据
    assert out["descriptive"]["q1"]["frequencies"]


def test_dimensions_string_config_and_reverse_filtering():
    rows = _exported_dataset_rows()
    rel = reliability(rows, [], ["q2"], 1, 5, "焦虑:q14,q15,q16；沉迷:q17,q18,q19")
    assert rel["reverse_ids"] == []  # q2 不在量表题内，不生效也不误报
    assert set(rel["per_dimension"]) == {"焦虑", "沉迷"}
    assert all(d["alpha"] is not None for d in rel["per_dimension"].values())
