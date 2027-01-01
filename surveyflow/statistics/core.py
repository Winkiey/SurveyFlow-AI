"""SurveyFlow AI 统计模块（自研实现，可独立验证）。

硬边界
------
* 只读输入数据，绝不反向修改/篡改原始记录以满足信效度指标；
* 所有数值由确定性公式计算，LLM 不参与生成统计数值；
* 合成/真实来源在 ``analyze_dataset`` 的 ``source_summary`` 中明确区分。

错误处理约定（二选一，本模块统一采用此约定）
--------------------------------------------
* 低层纯函数（``cronbach_alpha`` / ``standardized_alpha`` /
  ``mcdonalds_omega`` / ``citc`` / ``alpha_if_item_deleted``）在数学上
  不可计算时抛 ``ValueError`` 并附中文说明；
* 高层函数（``reliability`` / ``kmo`` / ``bartlett`` / ``efa`` /
  ``analyze_dataset``）不抛裸异常，而是返回带 ``applicable=False`` /
  ``error`` / ``warnings`` 字段的结果 dict，说明不适用原因。

缺失值策略：``missing="listwise"``（整行删除，默认用于信度/因子）或
``missing="pairwise"``（成对删除，用于相关矩阵）。

样本行两种格式均可（见 ``normalize_rows``）：
1. 扁平 dict：``{sample_id, source, Q1: value, Q2: value, ...}``
2. Sample dict：``{sample_id, source, answers: [{question_id, type, value}]}``
也接受带 ``model_dump()`` 的 pydantic 对象或普通对象属性。
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

import numpy as np

try:  # scipy 仅用于分布函数（p 值）；缺失时 p 值返回 None，不影响点估计
    from scipy import stats as _sp_stats
except Exception:  # pragma: no cover
    _sp_stats = None

__all__ = [
    "normalize_rows",
    "infer_question_ids",
    "detect_numeric_question_ids",
    "survey_scale_item_ids",
    "expand_scale_rows",
    "parse_dimensions",
    "descriptive_stats",
    "cronbach_alpha",
    "standardized_alpha",
    "mcdonalds_omega",
    "citc",
    "alpha_if_item_deleted",
    "reverse_score",
    "reliability",
    "correlation_matrix",
    "kmo",
    "bartlett",
    "efa",
    "analyze_dataset",
]

_META_KEYS = {
    "sample_id", "source", "task_id", "id", "created_at", "updated_at",
    "metadata", "persona_id", "model", "status",
    # 导出文件回导入时携带的元数据列，绝不能当题目参与统计
    "survey_id", "survey_version", "validation", "valid", "sample_index",
    "task_name", "provider", "seed", "repairs", "preview",
}
SYNTHETIC_SOURCES = {"synthetic", "synthetic_mock", "mock", "llm", "llm_generated", "simulated"}


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def _to_plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "__dict__") and not isinstance(obj, dict):
        return vars(obj)
    return obj


def normalize_rows(rows: Iterable[Any] | None) -> list[dict[str, Any]]:
    """把两种样本行格式统一成扁平 dict 列表（不修改输入）。"""
    out: list[dict[str, Any]] = []
    for raw in rows or []:
        row = _to_plain(raw)
        if not isinstance(row, dict):
            continue
        flat: dict[str, Any] = {}
        for k, v in row.items():
            if k == "answers":
                continue
            flat[k] = v
        answers = row.get("answers")
        if isinstance(answers, dict):
            for qid, v in answers.items():
                flat.setdefault(qid, v)
        elif isinstance(answers, (list, tuple)):
            for ans in answers:
                ans = _to_plain(ans)
                if isinstance(ans, dict) and "question_id" in ans:
                    flat[ans["question_id"]] = ans.get("value")
        out.append(flat)
    return out


def _is_missing(v: Any) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or v == ""


def _as_float(v: Any) -> float | None:
    if _is_missing(v) or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, (list, tuple)):  # 多选等：不参与数值统计
        return None
    try:
        return float(str(v).strip())
    except (ValueError, TypeError):
        return None


def infer_question_ids(rows: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for r in rows:
        for k in r:
            if k not in _META_KEYS and k not in seen:
                seen.append(k)
    return seen


def detect_numeric_question_ids(
    rows: Any, candidate_ids: Sequence[str] | None = None
) -> list[str]:
    """自动识别数值型题目列（量表/评分题），排除元数据与文本选项列。

    判定：一列非缺失值中 ≥80% 可转数值、且至少 2 个有效值。导出文件
    回导入的数据集里单选/多选题是选项文本，会被自然排除，只剩量表题。
    """
    flat = normalize_rows(rows)
    candidates = [q for q in (candidate_ids or infer_question_ids(flat))
                  if q not in _META_KEYS]
    out: list[str] = []
    for q in candidates:
        valid = [r.get(q) for r in flat if not _is_missing(r.get(q))]
        if len(valid) < 2:
            continue
        numeric = sum(1 for v in valid if _as_float(v) is not None)
        if numeric / len(valid) >= 0.8:
            out.append(q)
    return out


# 信度/效度/相关只认问卷结构里的量表类题。单选等题目的数值编码
# （如选项修复后的 "1"/"2"）不是量表分值，混进去会把 α 算错并误导结论；
# 只有无问卷结构的数据集才退回 detect_numeric_question_ids 自动识别。
SCALE_QUESTION_TYPES = {
    "likert", "likert7", "rating_scale", "rating", "slider", "matrix_likert",
}


def _question_type(q: dict[str, Any]) -> str:
    t = q.get("type")
    return str(getattr(t, "value", t) or "").strip().lower()


def _is_scale_question(q: dict[str, Any]) -> bool:
    t = _question_type(q)
    if t in SCALE_QUESTION_TYPES:
        return True
    # matrix_single 只有列带明确数值分值时才是数值子题（如矩阵量表被
    # 解析成 matrix_single 且列 value=1..5）；无分值的分类矩阵不算量表。
    if t == "matrix_single":
        cols = [c for c in (q.get("columns") or []) if isinstance(c, dict)]
        return bool(cols) and all(_as_float(c.get("value")) is not None
                                  for c in cols)
    return False


def _scale_items(survey: dict[str, Any] | None) -> list[dict[str, Any]]:
    """问卷结构 → 量表题项列表（矩阵题展开为子题项）。

    每项 {id, question_id, title, question, row}；矩阵子题 id 为
    ``{题号}:{行id}``，与结论点名/前端展示共用同一口径。
    """
    items: list[dict[str, Any]] = []
    for q in (survey or {}).get("questions") or []:
        if not isinstance(q, dict) or not q.get("id") or not _is_scale_question(q):
            continue
        rows = [r for r in (q.get("rows") or []) if isinstance(r, dict)]
        if _question_type(q).startswith("matrix") and rows:
            for r in rows:
                rid = str(r.get("id") or r.get("text") or "")
                if not rid:
                    continue
                title = " · ".join(x for x in (q.get("title"), r.get("text")) if x)
                items.append({"id": f"{q['id']}:{rid}", "question_id": q["id"],
                              "title": title or f"{q['id']}:{rid}",
                              "question": q, "row": r})
        else:
            items.append({"id": q["id"], "question_id": q["id"],
                          "title": q.get("title") or q["id"],
                          "question": q, "row": None})
    return items


def survey_scale_item_ids(survey: dict[str, Any] | None) -> list[str]:
    """问卷结构中的量表题项 id（矩阵展开子题）；无结构返回 []。"""
    return [it["id"] for it in _scale_items(survey)]


def _resolve_scale_value(value: Any, choices: list[dict[str, Any]]) -> float | None:
    """量表答案 → 数值：数值本身 / 选项 id / 选项文本 → 分值或序号。"""
    num = _as_float(value)
    if num is not None:
        return num
    if _is_missing(value):
        return None
    for i, c in enumerate(choices):
        if str(value) in (str(c.get("id")), str(c.get("text"))):
            v = _as_float(c.get("value"))
            return v if v is not None else float(i + 1)
    return None


def expand_scale_rows(
    rows: Any, survey: dict[str, Any] | None
) -> tuple[list[dict[str, Any]], list[str], dict[str, str]]:
    """按问卷结构把样本展开成量表题项数值行。

    返回 (rows, item_ids, item_titles)。非量表题不出现在结果里；
    矩阵量表题按行展开子题，列 id/文本解析为分值。无问卷结构或
    无量表题时 item_ids 为空，调用方不得再自动识别数值列兜底。
    """
    flat = normalize_rows(rows)
    items = _scale_items(survey)
    out: list[dict[str, Any]] = []
    for r in flat:
        nr: dict[str, Any] = {}
        for it in items:
            q, row = it["question"], it["row"]
            raw = r.get(it["question_id"])
            if row is not None:
                sub = None
                if isinstance(raw, dict):
                    sub = raw.get(row.get("id"), raw.get(row.get("text")))
                choices = [c for c in (q.get("columns") or [])
                           if isinstance(c, dict)]
                nr[it["id"]] = _resolve_scale_value(sub, choices)
            else:
                choices = [c for c in (q.get("options") or [])
                           if isinstance(c, dict)]
                nr[it["id"]] = _resolve_scale_value(raw, choices)
        out.append(nr)
    return out, [it["id"] for it in items], {it["id"]: it["title"] for it in items}


def parse_dimensions(dimensions: Any) -> dict[str, list[str]]:
    """维度配置归一化：支持 dict / [{name,question_ids}] / 文本串。

    文本串格式（前端输入）：``维度名:q14,q15;另一维度:q16,q17``
    （中英文冒号/分号/逗号、换行分隔均可）。空配置返回 {}，
    表示不拆维度、按全部数值题算总信度。
    """
    if not dimensions:
        return {}
    if isinstance(dimensions, str):
        out: dict[str, list[str]] = {}
        for part in dimensions.replace("；", ";").replace("\n", ";").split(";"):
            part = part.strip()
            if not part:
                continue
            name, sep, items = part.replace("：", ":").partition(":")
            if not sep:  # 无维度名时整段当题号列表
                name, items = "维度", part
            qids = [q.strip() for q in items.replace("，", ",").split(",")
                    if q.strip()]
            if qids:
                out[name.strip() or "维度"] = qids
        return out
    if isinstance(dimensions, dict):
        return {str(k): [str(q) for q in v]
                for k, v in dimensions.items() if v}
    if isinstance(dimensions, (list, tuple)):
        out = {}
        for d in dimensions:
            d = _to_plain(d)
            if isinstance(d, dict) and d.get("question_ids"):
                out[str(d.get("name") or d.get("id") or "dimension")] = [
                    str(q) for q in d["question_ids"]]
        return out
    return {}


def reverse_score(value: Any, scale_min: float = 1, scale_max: float = 5) -> float | None:
    """反向计分：``scale_min + scale_max - value``；缺失/非数值返回 None。"""
    v = _as_float(value)
    if v is None:
        return None
    return float(scale_min) + float(scale_max) - v


def _matrix(
    rows: Any,
    question_ids: Sequence[str] | None = None,
    reverse_ids: Iterable[str] | None = None,
    scale_min: float = 1,
    scale_max: float = 5,
) -> tuple[np.ndarray, list[str]]:
    """rows（dict 列表或二维数值矩阵）-> float ndarray（缺失为 nan）。"""
    if rows is None:
        raise ValueError("数据为空，无法计算")
    rows = list(rows)
    if rows and isinstance(rows[0], (list, tuple, np.ndarray)):
        arr = np.array(
            [[(_as_float(v) if _as_float(v) is not None else np.nan) for v in r] for r in rows],
            dtype=float,
        )
        qids = list(question_ids) if question_ids else [f"Q{i + 1}" for i in range(arr.shape[1])]
        return arr, qids
    flat = normalize_rows(rows)
    qids = list(question_ids) if question_ids else infer_question_ids(flat)
    rev = set(reverse_ids or [])
    data = []
    for r in flat:
        line = []
        for q in qids:
            v = _as_float(r.get(q))
            if v is not None and q in rev:
                v = float(scale_min) + float(scale_max) - v
            line.append(v if v is not None else np.nan)
        data.append(line)
    arr = np.array(data, dtype=float) if data else np.empty((0, len(qids)))
    return arr, qids


def _listwise(arr: np.ndarray) -> np.ndarray:
    if arr.size == 0:
        return arr.reshape(0, arr.shape[1] if arr.ndim == 2 else 0)
    return arr[~np.isnan(arr).any(axis=1)]


def _clean(x: Any) -> Any:
    """numpy / nan / inf -> JSON 可序列化值。"""
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.floating, np.integer)):
        x = x.item()
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return x


def _pearson(x: np.ndarray, y: np.ndarray) -> float | None:
    mask = ~np.isnan(x) & ~np.isnan(y)
    x, y = x[mask], y[mask]
    if len(x) < 3 or np.std(x, ddof=1) == 0 or np.std(y, ddof=1) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def _rankdata(a: np.ndarray) -> np.ndarray:
    """平均秩（处理并列），等价 scipy.stats.rankdata。"""
    order = np.argsort(a, kind="mergesort")
    ranks = np.empty(len(a), dtype=float)
    sorted_a = a[order]
    i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and sorted_a[j + 1] == sorted_a[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


# --------------------------------------------------------------------------- #
# 描述性统计
# --------------------------------------------------------------------------- #
def _skew_kurtosis(vals: np.ndarray) -> tuple[float | None, float | None]:
    """样本校正 Fisher-Pearson 偏度 / 超额峰度（与 pandas/scipy bias=False 一致）。"""
    n = len(vals)
    if n < 3:
        return None, None
    m = vals.mean()
    d = vals - m
    m2 = float((d**2).mean())
    if m2 == 0:
        return 0.0, None
    m3 = float((d**3).mean())
    m4 = float((d**4).mean())
    skew = math.sqrt(n * (n - 1)) / (n - 2) * (m3 / m2**1.5)
    kurt = None
    if n >= 4:
        kurt = ((n - 1) / ((n - 2) * (n - 3))) * ((n + 1) * (m4 / m2**2 - 3) + 6)
    return float(skew), (float(kurt) if kurt is not None else None)


def descriptive_stats(
    rows: Any, question_ids: Sequence[str] | None = None
) -> dict[str, Any]:
    """逐题描述性统计。

    返回 ``{question_id: {n, valid, missing, missing_rate, mean, median,
    mode, std, var, min, max, skew, kurtosis, frequencies}}``。
    std/var 为样本估计（ddof=1）；非数值题数值字段为 None，
    ``frequencies`` 给出各选项计数与占比。
    """
    flat = normalize_rows(rows) if not (
        rows and isinstance(list(rows)[0] if not isinstance(rows, list) else rows[0], (list, tuple))
    ) else None
    if flat is None:  # 二维矩阵输入
        arr, qids = _matrix(rows, question_ids)
        flat = [
            {q: (None if np.isnan(arr[i, j]) else float(arr[i, j])) for j, q in enumerate(qids)}
            for i in range(arr.shape[0])
        ]
    qids = list(question_ids) if question_ids else infer_question_ids(flat)
    result: dict[str, Any] = {}
    for q in qids:
        raw_vals = [r.get(q) for r in flat]
        valid_raw = [v for v in raw_vals if not _is_missing(v)]
        nums = [f for f in (_as_float(v) for v in valid_raw) if f is not None]
        n = len(flat)
        valid = len(valid_raw)
        freq_counter: Counter[str] = Counter()
        for v in valid_raw:
            if isinstance(v, (list, tuple)):
                for item in v:
                    freq_counter[str(item)] += 1
            else:
                freq_counter[str(v)] += 1
        frequencies = {
            k: {"count": c, "proportion": (c / valid if valid else None)}
            for k, c in sorted(freq_counter.items(), key=lambda kv: -kv[1])
        }
        entry: dict[str, Any] = {
            "n": n,
            "valid": valid,
            "missing": n - valid,
            "missing_rate": ((n - valid) / n if n else None),
            "frequencies": frequencies,
            "mean": None, "median": None, "mode": None, "std": None,
            "var": None, "min": None, "max": None, "skew": None, "kurtosis": None,
        }
        if nums:
            a = np.array(nums, dtype=float)
            skew, kurt = _skew_kurtosis(a)
            mode_val = Counter(nums).most_common(1)[0][0]
            entry.update(
                mean=float(a.mean()),
                median=float(np.median(a)),
                mode=float(mode_val),
                std=float(a.std(ddof=1)) if len(a) > 1 else 0.0,
                var=float(a.var(ddof=1)) if len(a) > 1 else 0.0,
                min=float(a.min()),
                max=float(a.max()),
                skew=skew,
                kurtosis=kurt,
            )
        elif valid_raw:
            entry["mode"] = Counter(str(v) for v in valid_raw).most_common(1)[0][0]
        result[q] = _clean(entry)
    return result


# --------------------------------------------------------------------------- #
# 信度：alpha / omega / CITC / 删题 alpha
# --------------------------------------------------------------------------- #
def _prepare(data: Any, question_ids=None, reverse_ids=None,
             scale_min=1, scale_max=5) -> tuple[np.ndarray, list[str]]:
    arr, qids = _matrix(data, question_ids, reverse_ids, scale_min, scale_max)
    return _listwise(arr), qids


def cronbach_alpha(data: Any, question_ids: Sequence[str] | None = None) -> float:
    """Cronbach's alpha，标准公式 k/(k-1)*(1-Σσ²_i/σ²_total)，样本方差 ddof=1。

    ``data`` 为 respondents×items 二维矩阵（或样本行 + question_ids）。
    缺失 listwise 删除。题数<2、样本<2 或总分方差为 0 时抛 ValueError（中文）。
    """
    arr, _ = _prepare(data, question_ids)
    n, k = arr.shape
    if k < 2:
        raise ValueError("Cronbach's alpha 至少需要 2 道题")
    if n < 2:
        raise ValueError("有效样本量不足 2，无法计算 Cronbach's alpha")
    item_vars = arr.var(axis=0, ddof=1)
    total_var = arr.sum(axis=1).var(ddof=1)
    if total_var == 0:
        raise ValueError("总分方差为 0（所有受访者总分相同），alpha 不可计算")
    return float(k / (k - 1) * (1.0 - item_vars.sum() / total_var))


def standardized_alpha(data: Any, question_ids: Sequence[str] | None = None) -> float:
    """标准化 alpha：k*r̄/(1+(k-1)r̄)，r̄ 为题间相关均值。"""
    arr, _ = _prepare(data, question_ids)
    n, k = arr.shape
    if k < 2:
        raise ValueError("标准化 alpha 至少需要 2 道题")
    if n < 3:
        raise ValueError("有效样本量不足 3，无法计算标准化 alpha")
    if np.any(arr.std(axis=0, ddof=1) == 0):
        raise ValueError("存在零方差题项，题间相关不可计算，标准化 alpha 不可计算")
    corr = np.corrcoef(arr, rowvar=False)
    off = corr[np.triu_indices(k, 1)]
    rbar = float(off.mean())
    denom = 1.0 + (k - 1) * rbar
    if denom == 0:
        raise ValueError("题间平均相关导致分母为 0，标准化 alpha 不可计算")
    return float(k * rbar / denom)


def mcdonalds_omega(data: Any, question_ids: Sequence[str] | None = None) -> float:
    """McDonald's omega（单因子近似）。

    方法：对题间相关矩阵做主成分提取，取第一主成分载荷 λ_i
    （λ = √特征值 × 特征向量，符号统一为载荷和为正，|λ| 截断至 1），
    再按 ω = (Σλ)² / ((Σλ)² + Σ(1-λ²)) 计算。
    注：这是单因子/主成分近似，不等同于 CFA 估计的 omega_total，
    报告时须注明方法。
    """
    arr, _ = _prepare(data, question_ids)
    n, k = arr.shape
    if k < 2:
        raise ValueError("McDonald's omega 至少需要 2 道题")
    if n < 3:
        raise ValueError("有效样本量不足 3，无法计算 McDonald's omega")
    if np.any(arr.std(axis=0, ddof=1) == 0):
        raise ValueError("存在零方差题项，omega 不可计算")
    corr = np.corrcoef(arr, rowvar=False)
    eigvals, eigvecs = np.linalg.eigh(corr)
    idx = int(np.argmax(eigvals))
    loadings = math.sqrt(max(float(eigvals[idx]), 0.0)) * eigvecs[:, idx]
    if loadings.sum() < 0:
        loadings = -loadings
    loadings = np.clip(loadings, -1.0, 1.0)
    s = float(loadings.sum())
    return float(s**2 / (s**2 + float(np.sum(1.0 - loadings**2))))


def citc(data: Any, question_ids: Sequence[str] | None = None) -> list[float | None]:
    """校正题总相关（Corrected Item-Total Correlation），逐题返回列表。

    每题与“其余题总分”的 Pearson 相关；不可计算（零方差等）返回 None。
    """
    arr, _ = _prepare(data, question_ids)
    n, k = arr.shape
    if k < 2:
        raise ValueError("CITC 至少需要 2 道题")
    if n < 3:
        raise ValueError("有效样本量不足 3，无法计算 CITC")
    total = arr.sum(axis=1)
    return [_pearson(arr[:, j], total - arr[:, j]) for j in range(k)]


def alpha_if_item_deleted(
    data: Any, question_ids: Sequence[str] | None = None
) -> list[float | None]:
    """逐题删除后的 alpha 列表；剩余题数<2 或不可计算时对应项为 None。"""
    arr, _ = _prepare(data, question_ids)
    n, k = arr.shape
    if k < 2:
        raise ValueError("删题 alpha 至少需要 2 道题")
    out: list[float | None] = []
    for j in range(k):
        rest = np.delete(arr, j, axis=1)
        if rest.shape[1] < 2:
            out.append(None)
            continue
        try:
            out.append(cronbach_alpha(rest.tolist()))
        except ValueError:
            out.append(None)
    return out


def _interpret_alpha(alpha: float | None) -> str:
    if alpha is None:
        return "不可计算：请查看 warnings/error 说明适用条件。"
    if alpha < 0:
        return "alpha 为负，题项间平均相关为负，可能存在未反向计分的反向题或维度混杂。"
    if alpha < 0.6:
        return "内部一致性不足（<0.60），量表需修订。"
    if alpha < 0.7:
        return "内部一致性偏低（0.60–0.70），探索性研究可勉强接受，建议修订。"
    if alpha < 0.8:
        return "内部一致性可接受（0.70–0.80）。"
    if alpha < 0.9:
        return "内部一致性良好（0.80–0.90）。"
    return "内部一致性很高（≥0.90），注意题项可能冗余。"


def reliability(
    rows: Any,
    question_ids: Sequence[str],
    reverse_ids: Iterable[str] | None = None,
    scale_min: float = 1,
    scale_max: float = 5,
    dimensions: Any = None,
    missing: str = "listwise",
    auto_detect: bool = True,
) -> dict[str, Any]:
    """信度分析汇总（不抛裸异常；不适用时 applicable=False 并说明）。

    dimensions 可为 ``[{id, name, question_ids}]`` 或 ``{名称: [题号]}``。
    返回 alpha / standardized_alpha / mcdonalds_omega / citc /
    alpha_if_deleted / per_dimension / interpretation / warnings 等。
    auto_detect=False 表示题项已由问卷结构确定（哪怕不足 2 道），
    不得再自动识别数值列把单选编码等混进来。
    """
    qids = [q for q in (question_ids or []) if q not in _META_KEYS]
    auto_detected = False
    if auto_detect and len(qids) < 2:
        # 未指定题目（如导出文件回导入的数据集无问卷结构）：自动识别
        # 数值型题目列，避免把元数据/文本选项列当题或直接 k=0。
        detected = detect_numeric_question_ids(rows, qids or None)
        if len(detected) > len(qids):
            qids = detected
            auto_detected = True
    rev = [r for r in (reverse_ids or []) if r in qids]
    warnings: list[str] = []
    if auto_detected:
        warnings.append(
            f"未指定量表题，已自动识别数值型题目列 {', '.join(qids)} 计算信度；"
            "如需按维度拆分或排除某题，请在维度配置中填写。")
    result: dict[str, Any] = {
        "applicable": True,
        "question_ids": qids,
        "auto_detected_items": auto_detected,
        "reverse_ids": rev,
        "scale_min": scale_min,
        "scale_max": scale_max,
        "missing_strategy": missing,
        "k": len(qids),
        "n": 0,
        "alpha": None,
        "standardized_alpha": None,
        "mcdonalds_omega": None,
        "omega_method": "单因子主成分载荷近似（非 CFA omega_total）",
        "citc": {},
        "alpha_if_deleted": {},
        "per_dimension": {},
        "warnings": warnings,
        "interpretation": "",
        "error": None,
    }
    if len(qids) < 2:
        result.update(applicable=False, error=(
            "信度分析至少需要 2 道数值型量表题，当前只识别到 "
            f"{len(qids)} 道（{', '.join(qids) or '无'}）。请确认数据中量表题"
            "为数值（如 1–5）而非选项文本，或在维度配置中写明题号，"
            "例如「焦虑:q14,q15,q16」。"))
        result["interpretation"] = _interpret_alpha(None)
        return result
    arr, _ = _matrix(rows, qids, rev, scale_min, scale_max)
    clean = _listwise(arr)
    n = int(clean.shape[0])
    result["n"] = n
    result["n_total"] = int(arr.shape[0])
    if n < 2:
        result.update(applicable=False, error=f"listwise 删除缺失后有效样本量为 {n}，不足以计算信度。")
        result["interpretation"] = _interpret_alpha(None)
        return result
    if n < 30:
        warnings.append(f"有效样本量 n={n} 较小（<30），alpha 估计不稳定，仅供参考。")
    if n <= len(qids):
        warnings.append("样本量不大于题数，相关矩阵可能奇异，结果不可靠。")
    zero_var = [qids[j] for j in range(len(qids)) if clean[:, j].std(ddof=1) == 0]
    if zero_var:
        warnings.append(f"以下题项零方差（所有人同分）：{', '.join(zero_var)}，相关类指标受影响。")
    data = clean.tolist()
    for name, fn in (
        ("alpha", cronbach_alpha),
        ("standardized_alpha", standardized_alpha),
        ("mcdonalds_omega", mcdonalds_omega),
    ):
        try:
            result[name] = fn(data)
        except ValueError as exc:
            warnings.append(f"{name} 不可计算：{exc}")
    try:
        result["citc"] = dict(zip(qids, citc(data), strict=False))
        low = [q for q, v in result["citc"].items() if v is not None and v < 0.3]
        if low:
            warnings.append(f"以下题项 CITC<0.30，与总分一致性弱：{', '.join(low)}。")
    except ValueError as exc:
        warnings.append(f"CITC 不可计算：{exc}")
    try:
        result["alpha_if_deleted"] = dict(zip(qids, alpha_if_item_deleted(data), strict=False))
    except ValueError as exc:
        warnings.append(f"删题 alpha 不可计算：{exc}")
    if result["alpha"] is None:
        result["applicable"] = False
        result["error"] = "alpha 不可计算，详见 warnings。"
    result["interpretation"] = _interpret_alpha(result["alpha"])

    # 分维度（留空则不拆，只算总信度）
    dim_map = parse_dimensions(dimensions)
    for name, dq in dim_map.items():
        # 维度题号严格限定在参与信度的题项内，非量表题不借维度混入
        dq = [q for q in dq if q in qids]
        if len(dq) >= 2:
            result["per_dimension"][name] = reliability(
                rows, dq, [r for r in rev if r in dq], scale_min, scale_max
            )
        else:
            result["per_dimension"][name] = {
                "applicable": False,
                "error": "该维度题数不足 2，无法计算信度。",
                "question_ids": dq,
            }
    return _clean(result)


# --------------------------------------------------------------------------- #
# 相关 / KMO / Bartlett / EFA
# --------------------------------------------------------------------------- #
def correlation_matrix(
    rows: Any,
    question_ids: Sequence[str],
    method: str = "pearson",
    missing: str = "pairwise",
) -> dict[str, Any]:
    """Pearson / Spearman 相关矩阵（含成对 n 与 p 值矩阵）。"""
    if method not in ("pearson", "spearman"):
        raise ValueError(f"method 只能是 pearson 或 spearman，收到 {method!r}")
    qids = [q for q in question_ids if q not in _META_KEYS]
    if len(qids) < 2:
        return {"applicable": False, "method": method,
                "missing_strategy": missing, "question_ids": qids,
                "matrix": [], "n_matrix": [], "p_matrix": [],
                "error": ("相关分析至少需要 2 道数值型题目，当前只识别到 "
                          f"{len(qids)} 道。请确认量表题为数值（如 1–5），"
                          "文本选项列不参与相关计算。")}
    arr, _ = _matrix(rows, qids)
    if missing == "listwise":
        arr = _listwise(arr)
    k = len(qids)
    matrix: list[list[float | None]] = [[None] * k for _ in range(k)]
    n_matrix: list[list[int]] = [[0] * k for _ in range(k)]
    p_matrix: list[list[float | None]] = [[None] * k for _ in range(k)]
    for i in range(k):
        for j in range(k):
            mask = ~np.isnan(arr[:, i]) & ~np.isnan(arr[:, j])
            x, y = arr[mask, i], arr[mask, j]
            n_matrix[i][j] = int(mask.sum())
            if i == j:
                matrix[i][j] = 1.0 if len(x) else None
                continue
            if method == "spearman" and len(x) >= 3:
                x, y = _rankdata(x), _rankdata(y)
            r = _pearson(x, y)
            matrix[i][j] = r
            if r is not None and _sp_stats is not None and len(x) > 2 and abs(r) < 1:
                t = r * math.sqrt((len(x) - 2) / (1 - r**2))
                p_matrix[i][j] = float(2 * _sp_stats.t.sf(abs(t), len(x) - 2))
            elif r is not None and abs(r) >= 1:
                p_matrix[i][j] = 0.0
    return _clean({
        "method": method,
        "missing_strategy": missing,
        "question_ids": qids,
        "matrix": matrix,
        "n_matrix": n_matrix,
        "p_matrix": p_matrix,
    })


def _corr_and_n(rows: Any, qids: list[str]) -> tuple[np.ndarray, int, list[str]]:
    arr, _ = _matrix(rows, qids)
    clean = _listwise(arr)
    warnings: list[str] = []
    if clean.shape[0] < 3:
        raise ValueError(f"有效样本量 {clean.shape[0]} 不足 3，无法计算")
    if np.any(clean.std(axis=0, ddof=1) == 0):
        raise ValueError("存在零方差题项，相关矩阵不可计算")
    corr = np.corrcoef(clean, rowvar=False)
    if clean.shape[0] <= len(qids):
        warnings.append("样本量不大于题数，相关矩阵可能奇异，结果仅供参考。")
    return corr, int(clean.shape[0]), warnings


def kmo(rows: Any, question_ids: Sequence[str]) -> dict[str, Any]:
    """KMO 取样适切性（偏相关逆矩阵法）：overall + 逐题 MSA。"""
    qids = list(question_ids)
    base: dict[str, Any] = {"applicable": True, "question_ids": qids,
                            "overall": None, "per_item": {}, "warnings": [],
                            "interpretation": "", "error": None}
    if len(qids) < 2:
        base.update(applicable=False, error="KMO 至少需要 2 道题。")
        return base
    try:
        corr, n, warnings = _corr_and_n(rows, qids)
    except ValueError as exc:
        base.update(applicable=False, error=str(exc))
        return base
    base["n"] = n
    base["warnings"] = warnings
    try:
        inv = np.linalg.inv(corr)
    except np.linalg.LinAlgError:
        inv = np.linalg.pinv(corr)
        base["warnings"].append("相关矩阵奇异，已使用伪逆近似偏相关，KMO 仅供参考。")
    d = np.sqrt(np.abs(np.diag(inv)))
    partial = -inv / np.outer(d, d)
    np.fill_diagonal(partial, 0.0)
    r2 = corr**2
    np.fill_diagonal(r2, 0.0)
    p2 = partial**2
    denom = r2.sum() + p2.sum()
    overall = float(r2.sum() / denom) if denom else None
    base["overall"] = overall
    for i, q in enumerate(qids):
        di = r2[i].sum() + p2[i].sum()
        base["per_item"][q] = float(r2[i].sum() / di) if di else None
    if overall is None:
        base.update(applicable=False, error="题间相关均为 0，KMO 不可计算。")
    elif overall < 0.5:
        base["interpretation"] = "KMO<0.50，不适合做因子分析。"
    elif overall < 0.6:
        base["interpretation"] = "KMO 0.50–0.60，勉强适合因子分析。"
    elif overall < 0.7:
        base["interpretation"] = "KMO 0.60–0.70，适合因子分析（一般）。"
    elif overall < 0.8:
        base["interpretation"] = "KMO 0.70–0.80，适合因子分析（较好）。"
    else:
        base["interpretation"] = "KMO≥0.80，非常适合因子分析。"
    return _clean(base)


def bartlett(rows: Any, question_ids: Sequence[str]) -> dict[str, Any]:
    """Bartlett 球形检验：chi2 = -(n-1-(2p+5)/6)·ln|R|，df=p(p-1)/2。"""
    qids = list(question_ids)
    p = len(qids)
    base: dict[str, Any] = {"applicable": True, "question_ids": qids,
                            "chi2": None, "df": p * (p - 1) // 2, "p_value": None,
                            "warnings": [], "interpretation": "", "error": None}
    if p < 2:
        base.update(applicable=False, error="Bartlett 检验至少需要 2 道题。")
        return base
    try:
        corr, n, warnings = _corr_and_n(rows, qids)
    except ValueError as exc:
        base.update(applicable=False, error=str(exc))
        return base
    base["n"] = n
    base["warnings"] = warnings
    det = float(np.linalg.det(corr))
    base["determinant"] = det
    if det <= 0:
        base.update(applicable=False,
                    error="相关矩阵行列式 ≤0（奇异或样本量不足），Bartlett 检验不可计算。")
        return _clean(base)
    chi2 = -(n - 1 - (2 * p + 5) / 6.0) * math.log(det)
    base["chi2"] = float(chi2)
    if _sp_stats is not None:
        base["p_value"] = float(_sp_stats.chi2.sf(chi2, base["df"]))
    pv = base["p_value"]
    base["interpretation"] = (
        "p<0.05，拒绝单位矩阵假设，题间存在相关，适合因子分析。"
        if pv is not None and pv < 0.05
        else "p≥0.05，未拒绝单位矩阵假设，不适合因子分析。"
        if pv is not None else "无 scipy，p 值不可用，请结合 chi2/df 判断。"
    )
    return _clean(base)


def _varimax(loadings: np.ndarray, gamma: float = 1.0, q: int = 100,
             tol: float = 1e-6) -> np.ndarray:
    p, k = loadings.shape
    if k < 2:
        return loadings
    rotation = np.eye(k)
    d_old = 0.0
    for _ in range(q):
        lam = loadings @ rotation
        u, s, vh = np.linalg.svd(
            loadings.T @ (lam**3 - (gamma / p) * lam @ np.diag(np.diag(lam.T @ lam)))
        )
        rotation = u @ vh
        d = float(s.sum())
        if d_old and d / d_old < 1 + tol:
            break
        d_old = d
    return loadings @ rotation


def efa(
    rows: Any,
    question_ids: Sequence[str],
    n_factors: int | None = None,
    rotation: str = "varimax",
) -> dict[str, Any]:
    """探索性因子分析：主成分提取 + varimax 旋转（注明方法）。

    n_factors 为 None 时按 Kaiser 准则（特征值>1，至少 1 个）。
    返回 loadings（题->各因子载荷）/ communalities /
    explained_variance / eigenvalues（碎石图数据）等。
    """
    qids = list(question_ids)
    base: dict[str, Any] = {
        "applicable": True, "question_ids": qids,
        "method": "主成分提取（PCA）+ varimax 旋转",
        "rotation": rotation, "n_factors": None, "loadings": {},
        "communalities": {}, "explained_variance": [],
        "cumulative_variance": [], "eigenvalues": [],
        "warnings": [], "error": None,
    }
    if len(qids) < 3:
        base.update(applicable=False, error="EFA 至少需要 3 道题。")
        return base
    try:
        corr, n, warnings = _corr_and_n(rows, qids)
    except ValueError as exc:
        base.update(applicable=False, error=str(exc))
        return base
    base["n"] = n
    base["warnings"] = warnings
    eigvals, eigvecs = np.linalg.eigh(corr)
    order = np.argsort(eigvals)[::-1]
    eigvals = np.maximum(eigvals[order], 0.0)
    eigvecs = eigvecs[:, order]
    base["eigenvalues"] = [float(v) for v in eigvals]
    if n_factors is None:
        n_factors = max(1, int(np.sum(eigvals > 1.0)))
    n_factors = int(min(max(n_factors, 1), len(qids)))
    base["n_factors"] = n_factors
    loadings = eigvecs[:, :n_factors] * np.sqrt(eigvals[:n_factors])
    if rotation == "varimax" and n_factors > 1:
        loadings = _varimax(loadings)
    # 符号规范：每因子最大绝对载荷为正
    for j in range(n_factors):
        col = loadings[:, j]
        if col[np.argmax(np.abs(col))] < 0:
            loadings[:, j] = -col
    # 按解释方差降序排列因子
    ss = (loadings**2).sum(axis=0)
    order_f = np.argsort(ss)[::-1]
    loadings = loadings[:, order_f]
    ss = ss[order_f]
    explained = ss / len(qids)
    base["loadings"] = {q: [float(v) for v in loadings[i]] for i, q in enumerate(qids)}
    base["communalities"] = {
        q: float((loadings[i] ** 2).sum()) for i, q in enumerate(qids)
    }
    base["explained_variance"] = [float(v) for v in explained]
    base["cumulative_variance"] = [float(v) for v in np.cumsum(explained)]
    base["factor_names"] = [f"F{j + 1}" for j in range(n_factors)]
    return _clean(base)


# --------------------------------------------------------------------------- #
# 数据质量 + 汇总分析
# --------------------------------------------------------------------------- #
def _data_quality(flat: list[dict[str, Any]], qids: list[str]) -> dict[str, Any]:
    n = len(flat)
    ids = [str(r.get("sample_id")) for r in flat if r.get("sample_id") is not None]
    dup_ids = [k for k, c in Counter(ids).items() if c > 1]
    signatures = [
        tuple(str(r.get(q)) for q in qids) for r in flat
    ]
    dup_rows = sum(c - 1 for c in Counter(signatures).values() if c > 1)
    missing_per_q = {
        q: sum(1 for r in flat if _is_missing(r.get(q))) for q in qids
    }
    straightline = 0
    outliers: dict[str, int] = {}
    for r in flat:
        nums = [_as_float(r.get(q)) for q in qids]
        present = [v for v in nums if v is not None]
        if len(present) >= 3 and len(set(present)) == 1:
            straightline += 1
    for q in qids:
        vals = np.array(
            [v for v in (_as_float(r.get(q)) for r in flat) if v is not None], dtype=float
        )
        if len(vals) >= 4:
            q1, q3 = np.percentile(vals, [25, 75])
            iqr = q3 - q1
            if iqr > 0:
                outliers[q] = int(np.sum((vals < q1 - 1.5 * iqr) | (vals > q3 + 1.5 * iqr)))
            else:
                outliers[q] = 0
    sources = Counter(str(r.get("source") or "unknown") for r in flat)
    synthetic = sum(c for s, c in sources.items() if s.lower() in SYNTHETIC_SOURCES)
    return {
        "n": n,
        "duplicate_sample_ids": dup_ids,
        "duplicate_answer_rows": int(dup_rows),
        "missing_per_question": missing_per_q,
        "missing_rate_overall": (
            sum(missing_per_q.values()) / (n * len(qids)) if n and qids else None
        ),
        "straightline_count": int(straightline),
        "outlier_count_per_question_iqr": outliers,
        "source_counts": dict(sources),
        "synthetic_count": int(synthetic),
        "real_or_unknown_count": int(n - synthetic),
        "note": "数据质量仅标记不删除：原始记录完整保留，未做任何反向篡改。",
    }


def analyze_dataset(rows: Any, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """按 config 开关汇总分析。config 示例::

        {
          "question_ids": ["Q1", ...],          # 缺省自动推断/由 survey 推导
          "survey": {...},                       # 可选，推导题号/反向题/维度
          "descriptive": True, "reliability": True, "correlation": True,
          "kmo": True, "bartlett": True, "efa": True,
          "reverse_ids": [...], "scale_min": 1, "scale_max": 5,
          "dimensions": [...], "n_factors": None,
          "correlation_method": "pearson", "missing_strategy": "listwise",
        }

    每个子分析独立容错：失败时该键为 ``{applicable: False, error: ...}``。
    """
    cfg = dict(config or {})
    flat = normalize_rows(rows)
    survey = cfg.get("survey") or {}
    qids = list(cfg.get("question_ids") or [])
    reverse_ids = list(cfg.get("reverse_ids") or [])
    dimensions = cfg.get("dimensions")
    scale_min = cfg.get("scale_min", 1)
    scale_max = cfg.get("scale_max", 5)
    if survey:
        questions = survey.get("questions") or []
        if not qids:
            qids = [q["id"] for q in questions if isinstance(q, dict) and q.get("id")]
        if not reverse_ids:
            reverse_ids = [q["id"] for q in questions
                           if isinstance(q, dict) and q.get("reverse_scored")]
        if dimensions is None:
            dimensions = survey.get("dimensions")
        for q in questions:
            if isinstance(q, dict) and q.get("scale_min") is not None:
                scale_min = q["scale_min"]
                scale_max = q.get("scale_max", scale_max)
                break
    if not qids:
        qids = infer_question_ids(flat)
    qids = [q for q in qids if q not in _META_KEYS]
    # 只保留数据中实际出现的题（survey 题号与数据不一致时以数据为准并注明）
    present = [q for q in qids if any(q in r for r in flat)] or qids
    # 信度/效度/相关口径：有问卷结构时只用量表类题（likert/scale/
    # matrix 数值子题，以问卷定义为准），单选等题目的数值编码绝不
    # 混入；无问卷结构（导出回导入的数据集）才自动识别数值列。
    # 显式指定 question_ids 时尊重调用方指定范围。
    has_survey = bool(survey.get("questions"))
    scale_flat, scale_ids, item_titles = expand_scale_rows(flat, survey)
    if cfg.get("question_ids"):
        numeric = detect_numeric_question_ids(flat, present)
        if len(numeric) < 2:
            numeric = present
        stat_rows, auto_detect = flat, True
    elif has_survey:
        numeric = [i for i in scale_ids
                   if i.split(":", 1)[0] in present]
        stat_rows, auto_detect = scale_flat, False
        # 反向题按题号标注时展开到矩阵子题
        reverse_ids = [i for i in numeric
                       if i in reverse_ids
                       or i.split(":", 1)[0] in reverse_ids]
    else:
        numeric = detect_numeric_question_ids(flat, present)
        stat_rows, auto_detect = flat, True
    excluded_meta = sorted({k for r in flat for k in r if k in _META_KEYS})

    def _on(key: str, default: bool = True) -> bool:
        v = cfg.get(key, default)
        return bool(v) if not isinstance(v, dict) else bool(v.get("enabled", True))

    result: dict[str, Any] = {
        "question_ids": present,
        "numeric_question_ids": numeric,
        "scale_question_ids": numeric if has_survey and not cfg.get("question_ids") else [],
        "item_titles": item_titles,
        "excluded_meta_columns": excluded_meta,
        "n": len(flat),
        "synthetic_data_notice": (
            "本数据集包含合成（模拟）样本时，统计结果仅反映模拟生成机制，"
            "不得冒充真实受访者数据；来源构成见 data_quality.source_counts。"
        ),
        "data_quality": _data_quality(flat, present),
    }
    rel_cfg = cfg.get("reliability") if isinstance(cfg.get("reliability"), dict) else {}
    steps = [
        ("descriptive", lambda: descriptive_stats(flat, present)),
        ("reliability", lambda: reliability(
            stat_rows, rel_cfg.get("question_ids", numeric),
            rel_cfg.get("reverse_ids", reverse_ids),
            rel_cfg.get("scale_min", scale_min),
            rel_cfg.get("scale_max", scale_max),
            rel_cfg.get("dimensions", dimensions),
            cfg.get("missing_strategy", "listwise"),
            auto_detect=auto_detect and "question_ids" not in rel_cfg,
        )),
        ("correlation", lambda: correlation_matrix(
            stat_rows, numeric, cfg.get("correlation_method", "pearson"),
            "pairwise" if cfg.get("missing_strategy") == "pairwise" else "listwise",
        )),
        ("kmo", lambda: kmo(stat_rows, numeric)),
        ("bartlett", lambda: bartlett(stat_rows, numeric)),
        ("efa", lambda: efa(stat_rows, numeric, cfg.get("n_factors"))),
    ]
    for key, fn in steps:
        if not _on(key):
            continue
        try:
            result[key] = fn()
        except Exception as exc:  # 子分析失败不拖垮整体
            result[key] = {"applicable": False, "error": f"{type(exc).__name__}: {exc}"}
    return _clean(result)


# --------------------------------------------------------------------------- #
# 自动结论（确定性规则，LLM 不参与；code+params 供前端 i18n，text 为中文版）
# --------------------------------------------------------------------------- #
def build_conclusions(analysis: dict[str, Any] | None,
                      survey: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """从完整分析结果生成可读结论：达标判断、低 CITC 点名、改进建议。

    每条 {code, level: ok|warn|bad|info, params, text}。只陈述指标事实与
    通用方法学建议，绝不建议删改/筛选数据去凑信效度。
    """
    a = analysis or {}
    titles = {q.get("id"): q.get("title") for q in (survey or {}).get("questions", [])
              if isinstance(q, dict)}
    titles.update(a.get("item_titles") or {})  # 矩阵子题等展开题项标题

    def label(qid: str) -> str:
        t = titles.get(qid)
        return f"{qid}（{t}）" if t else str(qid)

    out: list[dict[str, Any]] = []

    def add(code: str, level: str, text: str, **params: Any) -> None:
        out.append({"code": code, "level": level, "params": params, "text": text})

    rel = a.get("reliability") or {}
    alpha = rel.get("alpha")
    if rel.get("applicable") is False or alpha is None:
        add("alpha_na", "warn",
            f"信度不可计算：{rel.get('error') or '无量表题或有效样本不足'}"
            "请确认问卷含数值量表题（如 1–5 分），或在维度配置中写明题号。")
    else:
        if alpha >= 0.8:
            add("alpha_good", "ok",
                f"Cronbach's α={alpha:.3f}（≥0.80），量表内部一致性良好。", alpha=round(alpha, 3))
        elif alpha >= 0.7:
            add("alpha_ok", "ok",
                f"Cronbach's α={alpha:.3f}（0.70–0.80），内部一致性可接受。", alpha=round(alpha, 3))
        elif alpha >= 0.6:
            add("alpha_marginal", "warn",
                f"Cronbach's α={alpha:.3f}（0.60–0.70），内部一致性勉强，"
                "建议检查题项表述与维度划分后再正式施测。", alpha=round(alpha, 3))
        else:
            add("alpha_low", "bad",
                f"Cronbach's α={alpha:.3f}（<0.60），内部一致性不足：题项可能混了不同维度、"
                "存在未标注的反向题，或模拟生成时一致性约束太弱。"
                "建议先核对反向题与维度划分，不要靠删数据凑指标。", alpha=round(alpha, 3))
        citc = rel.get("citc") or {}
        # 点名只针对参与信度计算的题项，非量表题绝不出现在结论里
        rel_items = set(rel.get("question_ids") or citc)
        citc = {q: v for q, v in citc.items() if q in rel_items}
        low = sorted(((q, v) for q, v in citc.items() if v is not None and v < 0.3),
                     key=lambda x: x[1])
        if low:
            names = "、".join(f"{label(q)} CITC={v:.3f}" for q, v in low)
            add("citc_low", "warn",
                f"以下题项与总分一致性弱（CITC<0.30）：{names}。"
                "优先检查这些题是否为反向题未标注、或不属于同一维度；"
                "删题 α 仅供参考，是否删题应由题意决定。",
                items=[q for q, _ in low])
        neg = [q for q, v in citc.items() if v is not None and v < 0]
        if neg:
            add("citc_negative", "bad",
                f"题项 {'、'.join(label(q) for q in neg)} 的 CITC 为负，"
                "高度怀疑是反向题未做反向计分，请核对后重跑。",
                items=neg)
        for name, d in (rel.get("per_dimension") or {}).items():
            if isinstance(d, dict) and d.get("alpha") is not None and d["alpha"] < 0.7:
                add("dimension_low", "warn",
                    f"维度「{name}」α={d['alpha']:.3f}（<0.70），该维度题项一致性偏弱。",
                    dimension=name, alpha=round(d["alpha"], 3))

    kmo_r = a.get("kmo") or {}
    kmo_v = kmo_r.get("overall")
    if kmo_v is None:
        add("kmo_na", "info", "KMO 不可计算（数值题不足或相关矩阵奇异），效度判断缺失。")
    elif kmo_v >= 0.7:
        add("kmo_good", "ok", f"KMO={kmo_v:.3f}（≥0.70），适合做因子分析。", kmo=round(kmo_v, 3))
    elif kmo_v >= 0.6:
        add("kmo_ok", "warn", f"KMO={kmo_v:.3f}（0.60–0.70），勉强适合因子分析。", kmo=round(kmo_v, 3))
    else:
        add("kmo_low", "bad",
            f"KMO={kmo_v:.3f}（<0.60），不适合做因子分析：题间偏相关太强，"
            "建议增加题项或检查维度结构。", kmo=round(kmo_v, 3))

    bart = a.get("bartlett") or {}
    pv = bart.get("p_value")
    if pv is not None:
        if pv < 0.05:
            add("bartlett_ok", "ok",
                f"Bartlett 球形检验 p={'<0.001' if pv < 0.001 else f'{pv:.3f}'}（<0.05），"
                "相关矩阵不是单位阵，可以做因子分析。", p=pv)
        else:
            add("bartlett_ns", "bad",
                f"Bartlett 球形检验 p={pv:.3f}（≥0.05），题间相关太弱，不适合因子分析。", p=pv)

    quality = a.get("data_quality") or {}
    n = quality.get("n") or a.get("n") or 0
    dup = quality.get("duplicate_answer_rows") or 0
    if dup:
        add("duplicates", "warn" if n and dup / n > 0.05 else "info",
            f"有 {dup} 行答卷与其它行完全重复（共 {n} 行）；已如实保留未删除，"
            "正式分析前请判断是否为模拟趋同。", duplicates=dup, n=n)
    miss = quality.get("missing_rate_overall")
    if miss is not None and miss > 0.05:
        add("missing_high", "warn",
            f"整体缺失率 {miss:.1%}（>5%），请检查跳题逻辑与必答设置。", rate=round(miss, 4))
    straight = quality.get("straightline_count") or 0
    if straight:
        add("straightline", "info",
            f"{straight} 份答卷在数值题上全部同分（直线作答），已标记保留未删除。",
            count=straight)
    if n and n < 100:
        add("small_n", "warn",
            f"样本量 n={n} 偏小，信效度估计不稳定；正式结论建议 n≥200。", n=n)
    add("synthetic_notice", "info",
        "本报告全部样本为 LLM 合成模拟数据，统计结果只反映模拟生成机制，"
        "不得冒充真实受访者数据或用于正式研究结论。")
    return out
