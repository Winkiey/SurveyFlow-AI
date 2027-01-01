"""SurveyFlow AI 导出模块（流式）。

硬边界
------
* 导出绝不包含 API Key / secret / token / password 等字段（递归过滤，
  样本行中的敏感键名同样剔除，CSV/XLSX/JSON 一致）；
* 防公式注入：字符串单元格以 ``= + - @``（或制表/回车）开头时加前缀 ``'``；
* 合成数据明确标识：每个文件都带来源说明，区分 synthetic / real；
* 缺数据时对应 sheet 写说明文字，不崩溃。

流式设计（KI-007）
------------------
``rows``/``samples`` 可为 list/tuple（旧调用方）、一次性迭代器，或
**工厂函数** ``Callable[[], Iterable]``（每次调用返回新迭代器，后端用它
按 ``yield_per`` 分批读 DB、多格式各读一遍）。导出器只保留有界缓冲：
列发现 peek 前 ``_PEEK_ROWS`` 行；XLSX 用 xlsxwriter ``constant_memory``
逐行落盘（原始回答与数值编码两 sheet 交错单遍写）；CSV 分批拼块写；
JSON 增量写且支持迭代器值。无现成描述统计时，流式收集的仅是逐题数值
列（+有界众数计数），不驻留原始样本。

取舍（与旧 openpyxl 全量写相比）：
* 列集合：list 输入仍全量扫键精确求并集；迭代器/工厂只能 peek 前
  ``_PEEK_ROWS`` 行，之后才出现的异构键会被丢弃（可用 ``columns=``
  显式钉住列集合）。同构样本（DB 样本）不受影响。
* 列宽按表头 + peek 行估算（旧实现看前 200 行，口径一致）。
* 表头样式/冻结首行/自动筛选保留：筛选范围在流式写完后按实际行数
  设置（constant_memory 下实测可用），无需预知行数。
* 单元格字符串超 Excel 上限 32767 字符时截断；NaN/Inf 写为空格。
* 文本题众数计数 distinct 上限 ``_MODE_COUNTER_CAP``，超限后该题
  mode 写空（防超大文本集把计数表撑爆内存）。
"""

from __future__ import annotations

import csv
import html
import io
import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import date, datetime, time
from decimal import Decimal
from functools import lru_cache
from itertools import chain, islice
from pathlib import Path
from typing import Any

# 与统计口径严格一致：复用 statistics.core 的缺失/数值判定与偏度峰度公式，
# 避免流式增量统计与 descriptive_stats 漂移（有对拍测试守着）。
from surveyflow.statistics.core import (
    _META_KEYS,
    SYNTHETIC_SOURCES,
    _as_float,
    _skew_kurtosis,
)

__all__ = [
    "export_csv",
    "export_json",
    "export_xlsx",
    "export_html_report",
    "export_pdf_report",
    "export_wjx_xlsx",
    "wjx_limits",
    "export_task",
    "sanitize_cell",
    "strip_secrets",
]

_SECRET_MARKERS = ("api_key", "apikey", "api-key", "_key", "key_", "secret",
                   "token", "password", "passwd", "authorization", "credential")
SYNTHETIC_NOTICE = (
    "数据来源说明：本文件中的 synthetic / synthetic_mock / mock / llm 来源样本为"
    " LLM 或 Mock 生成的合成（模拟）数据，明确标识、不得冒充真实受访者数据；"
    " real 来源为真实数据。统计仅只读原始记录计算，未做任何反向篡改。"
)
_PEEK_ROWS = 200          # 列发现/列宽估算的 peek 上限（有界缓冲）
_BATCH_ROWS = 1000        # CSV 分批拼块的行数
_MODE_COUNTER_CAP = 10000  # 文本题众数计数 distinct 上限
_MAX_CELL_CHARS = 32767   # Excel 单元格字符上限


# token 用量计数不是凭证：报告要展示 prompt/completion/total_tokens，
# 白名单精确键名放行（值仍只应为数字，导出侧按数字渲染）。
_USAGE_KEYS = {"prompt_tokens", "completion_tokens", "total_tokens",
               "tokens", "token_count", "max_tokens"}


@lru_cache(maxsize=4096)
def _is_secret_key_str(key: str) -> bool:
    # 键名高度重复（每行同构），缓存判定结果免逐行扫标记表。
    k = key.lower()
    if k in _USAGE_KEYS:
        return False
    return k in ("key", "keys") or any(m in k for m in _SECRET_MARKERS)


def _is_secret_key(key: Any) -> bool:
    return _is_secret_key_str(key if type(key) is str else str(key))


def strip_secrets(data: Any) -> Any:
    """递归删除键名含 key/secret/token/password 等敏感标记的字段。"""
    if isinstance(data, dict):
        return {k: strip_secrets(v) for k, v in data.items()
                if not _is_secret_key(k)}
    if isinstance(data, (list, tuple)):
        return [strip_secrets(v) for v in data]
    return data


def sanitize_cell(value: Any) -> Any:
    """防公式注入：危险前缀字符串加单引号前缀；数值原样保留。"""
    if isinstance(value, str):
        stripped = value.lstrip("\t\r\n ")
        if stripped[:1] in ("=", "+", "-", "@", "|", "%"):
            return "'" + value
        return value
    if isinstance(value, (list, tuple)):
        return sanitize_cell(", ".join(str(v) for v in value))
    if isinstance(value, dict):
        return sanitize_cell(json.dumps(value, ensure_ascii=False, default=str))
    return value


def _cell_value(value: Any) -> Any:
    """单元格落盘前处理：嵌套结构先剔敏感字段，再防公式注入。"""
    t = type(value)
    if t is str:
        return sanitize_cell(value)
    if t in (int, float, bool) or value is None:
        return value
    if isinstance(value, (dict, list, tuple)):
        value = strip_secrets(value)
    return sanitize_cell(value)


# --------------------------------------------------------------------------- #
# 样本行流式迭代
# --------------------------------------------------------------------------- #
def _to_plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "__dict__") and not isinstance(obj, dict):
        return vars(obj)
    return obj


def _normalize_one(raw: Any) -> dict[str, Any] | None:
    """单行扁平化，口径与 statistics.normalize_rows 一致，另剔敏感键名。

    旧 CSV/XLSX 不剔样本行敏感键（JSON 剔），现三格式统一剔除——
    安全修复：样本里混入 api_key 类字段不再进任何导出文件。
    """
    row = raw if type(raw) is dict else _to_plain(raw)
    if not isinstance(row, dict):
        return None
    flat: dict[str, Any] = {}
    for k, v in row.items():
        if k == "answers" or _is_secret_key(k):
            continue
        flat[k] = v
    answers = row.get("answers")
    if isinstance(answers, dict):
        for qid, v in answers.items():
            if not _is_secret_key(qid):
                flat.setdefault(qid, v)
    elif isinstance(answers, (list, tuple)):
        for ans in answers:
            if type(ans) is not dict:
                ans = _to_plain(ans)
            if isinstance(ans, dict) and "question_id" in ans \
                    and not _is_secret_key(ans["question_id"]):
                flat[ans["question_id"]] = ans.get("value")
    return flat


def _raw_iter(rows: Any) -> Iterator[Any]:
    """把 list/迭代器/工厂统一成原始行迭代器（不物化）。"""
    if rows is None or isinstance(rows, (dict, str, bytes)):
        return iter(())
    if callable(rows):
        return iter(rows())
    return iter(rows)


def _iter_flat(rows: Any) -> Iterator[dict[str, Any]]:
    for raw in _raw_iter(rows):
        flat = _normalize_one(raw)
        if flat is not None:
            yield flat


def _columns_from(encounter: list[str]) -> list[str]:
    cols = [c for c in ("sample_id", "source") if c in encounter]
    cols += [c for c in encounter if c not in cols]
    return cols


class _Prepared:
    """流式导出的有界预备：peek 行 + 列集合 + 推断题号 + 全量行流。"""

    def __init__(self, rows: Any, columns: list[str] | None = None) -> None:
        encounter: list[str] = []
        if isinstance(rows, (list, tuple)):
            # 旧行为精确口径：全量扫键求并集（只留键名，不复制行数据）。
            for raw in rows:
                flat = _normalize_one(raw)
                if flat:
                    for k in flat:
                        if k not in encounter:
                            encounter.append(k)
        stream = _iter_flat(rows)
        self.peek: list[dict[str, Any]] = list(islice(stream, _PEEK_ROWS))
        if not encounter:  # 迭代器/工厂：只能 peek（见模块 docstring 取舍）
            for flat in self.peek:
                for k in flat:
                    if k not in encounter:
                        encounter.append(k)
        self.columns: list[str] = list(columns) if columns else _columns_from(encounter)
        self.inferred_qids: list[str] = [k for k in encounter if k not in _META_KEYS]
        self.stream: Iterator[dict[str, Any]] = chain(self.peek, stream)


# --------------------------------------------------------------------------- #
# CSV（分批拼块写）
# --------------------------------------------------------------------------- #
def export_csv(rows: Any, path: str | Path, *,
               columns: list[str] | None = None) -> str:
    """导出样本为 CSV（utf-8-sig，Excel 友好，防公式注入）。返回路径。

    ``rows`` 可为 list/迭代器/工厂；分批写，不全量驻留。
    """
    prep = _Prepared(rows, columns)
    cols = prep.columns or ["sample_id", "source"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        buf = io.StringIO(newline="")
        writer = csv.writer(buf)
        writer.writerow([sanitize_cell(c) for c in cols])
        n = 0
        for flat in prep.stream:
            writer.writerow([_cell_value(flat.get(c, "")) for c in cols])
            n += 1
            if n % _BATCH_ROWS == 0:
                fh.write(buf.getvalue())
                buf.seek(0)
                buf.truncate(0)
        fh.write(buf.getvalue())
    return str(path)


# --------------------------------------------------------------------------- #
# JSON（增量写，支持迭代器值，递归过滤敏感字段）
# --------------------------------------------------------------------------- #
class _JsonWriter:
    """带缓冲的增量 JSON 写出器（约 64KB 一 flush）。"""

    def __init__(self, fh: Any) -> None:
        self._fh = fh
        self._buf: list[str] = []
        self._size = 0

    def write(self, text: str) -> None:
        self._buf.append(text)
        self._size += len(text)
        if self._size >= 65536:
            self.flush()

    def flush(self) -> None:
        if self._buf:
            self._fh.write("".join(self._buf))
            self._buf.clear()
            self._size = 0


def _write_json(w: _JsonWriter, data: Any, level: int) -> None:
    """格式与 json.dumps(..., ensure_ascii=False, indent=2) 一致。"""
    indent = "  " * level
    child = "  " * (level + 1)
    if isinstance(data, dict):
        items = [(k, v) for k, v in data.items() if not _is_secret_key(k)]
        if not items:
            w.write("{}")
            return
        w.write("{\n")
        for i, (k, v) in enumerate(items):
            if i:
                w.write(",\n")
            w.write(child + _json_key(str(k)) + ": ")
            _write_json(w, v, level + 1)
        w.write("\n" + indent + "}")
    elif isinstance(data, (list, tuple)) or isinstance(data, Iterator) \
            or (isinstance(data, Iterable) and not isinstance(data, (str, bytes))):
        # list 与迭代器统一流式写数组；迭代器逐个拉取、不物化。
        it = iter(data)
        try:
            first = next(it)
        except StopIteration:
            w.write("[]")
            return
        w.write("[\n" + child)
        _write_json(w, first, level + 1)
        for item in it:
            w.write(",\n" + child)
            _write_json(w, item, level + 1)
        w.write("\n" + indent + "]")
    else:
        w.write(_json_scalar(data))


@lru_cache(maxsize=4096)
def _json_key(key: str) -> str:
    return json.dumps(key, ensure_ascii=False)


def _json_scalar(data: Any) -> str:
    """标量 JSON 编码快路径（与 json.dumps ensure_ascii=False 一致）。"""
    t = type(data)
    if t is str:
        return json.dumps(data, ensure_ascii=False)
    if t is bool:
        return "true" if data else "false"
    if data is None:
        return "null"
    if t is int:
        return str(data)
    if t is float:
        if math.isnan(data):
            return "NaN"
        if math.isinf(data):
            return "Infinity" if data > 0 else "-Infinity"
        return repr(data)
    return json.dumps(data, ensure_ascii=False, default=str)


def export_json(data: Any, path: str | Path) -> str:
    """导出 JSON（递归过滤敏感字段，增量写）。返回路径。

    ``data`` 中任意层级的迭代器值按 JSON 数组流式写出。
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        w = _JsonWriter(fh)
        _write_json(w, data, 0)
        w.flush()
    return str(path)


# --------------------------------------------------------------------------- #
# 描述性统计（流式增量收集，口径对拍 descriptive_stats）
# --------------------------------------------------------------------------- #
class _DescriptiveCollector:
    """逐题只留数值列 + 有效计数 + 有界文本众数计数，不驻留原始行。"""

    def __init__(self, qids: list[str]) -> None:
        self.qids = qids
        self.n = 0
        self._nums: dict[str, list[float]] = {q: [] for q in qids}
        self._valid: Counter[str] = Counter()
        self._mode_counter: dict[str, Counter[str] | None] = {q: Counter() for q in qids}

    def add(self, flat: dict[str, Any]) -> None:
        self.n += 1
        for q in self.qids:
            v = flat.get(q)
            if v is None or v == "":
                continue
            self._valid[q] += 1
            if type(v) in (int, float):  # 热路径：数值题免 _as_float 调用
                if type(v) is float and math.isnan(v):
                    self._valid[q] -= 1  # nan 按缺失计（_is_missing 口径）
                    continue
                self._nums[q].append(float(v))
                continue
            f = _as_float(v)
            if f is not None:
                self._nums[q].append(f)
            else:
                counter = self._mode_counter[q]
                if counter is not None:
                    counter[str(v)] += 1
                    if len(counter) > _MODE_COUNTER_CAP:
                        # distinct 爆炸（超大文本集）：放弃众数保内存，见 docstring。
                        self._mode_counter[q] = None

    def result(self) -> dict[str, Any]:
        import numpy as np

        out: dict[str, Any] = {}
        for q in self.qids:
            valid = self._valid[q]
            entry: dict[str, Any] = {
                "n": self.n, "valid": valid, "missing": self.n - valid,
                "missing_rate": ((self.n - valid) / self.n if self.n else None),
                "mean": None, "median": None, "mode": None, "std": None,
                "var": None, "min": None, "max": None, "skew": None,
                "kurtosis": None,
            }
            nums = self._nums[q]
            if nums:
                a = np.array(nums, dtype=float)
                skew, kurt = _skew_kurtosis(a)
                entry.update(
                    mean=float(a.mean()), median=float(np.median(a)),
                    mode=float(Counter(nums).most_common(1)[0][0]),
                    std=float(a.std(ddof=1)) if len(a) > 1 else 0.0,
                    var=float(a.var(ddof=1)) if len(a) > 1 else 0.0,
                    min=float(a.min()), max=float(a.max()),
                    skew=skew, kurtosis=kurt,
                )
            elif valid:
                counter = self._mode_counter[q]
                if counter:
                    entry["mode"] = counter.most_common(1)[0][0]
            out[q] = {k: (None if isinstance(v, float)
                          and (math.isnan(v) or math.isinf(v)) else v)
                      for k, v in entry.items()}
        return out


# --------------------------------------------------------------------------- #
# XLSX（xlsxwriter constant_memory 流式写）
# --------------------------------------------------------------------------- #
def _option_value_map(survey: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """{question_id: {option_id/text: value}}"""
    out: dict[str, dict[str, Any]] = {}
    for q in (survey or {}).get("questions") or []:
        if not isinstance(q, dict):
            continue
        m: dict[str, Any] = {}
        for opt in q.get("options") or []:
            if isinstance(opt, dict):
                val = opt.get("value", opt.get("score"))
                if opt.get("id") is not None:
                    m[str(opt["id"])] = val
                if opt.get("text") is not None:
                    m[str(opt["text"])] = val
        out[str(q.get("id"))] = m
    return out


def _numeric_encode(value: Any, opt_map: dict[str, Any]) -> Any:
    if type(value) in (int, float):
        return value
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return int(value)
    if str(value) in opt_map and opt_map[str(value)] is not None:
        return opt_map[str(value)]
    try:
        return float(str(value))
    except ValueError:
        return None


def _write_cell(ws: Any, row: int, col: int, value: Any,
                fmt: Any = None, datetime_fmt: Any = None) -> None:
    """按类型写单元格。字符串一律 write_string：xlsxwriter 的 write()
    会把 ``=`` 开头当公式、把 URL 当超链接，write_string 保证防注入
    前缀与普通文本原样落盘。"""
    t = type(value)
    if t is str:
        ws.write_string(row, col,
                        str(sanitize_cell(value))[:_MAX_CELL_CHARS], fmt)
    elif t is int or t is float:
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            ws.write_blank(row, col, None, fmt)
        else:
            ws.write_number(row, col, f, fmt)
    elif value is None:
        ws.write_blank(row, col, None, fmt)
    elif t is bool:
        ws.write_boolean(row, col, value, fmt)
    elif isinstance(value, (datetime, date, time)):
        ws.write_datetime(row, col, value, datetime_fmt or fmt)
    elif isinstance(value, Decimal):
        ws.write_number(row, col, float(value), fmt)
    else:
        v = _cell_value(value)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            ws.write_number(row, col, float(v), fmt)
        elif v is None:
            ws.write_blank(row, col, None, fmt)
        else:
            ws.write_string(row, col, str(v)[:_MAX_CELL_CHARS], fmt)


def _widths(headers: list[str], sample_rows: list[list[Any]]) -> list[float]:
    """列宽口径与旧实现一致：表头与前 200 行估算，12~48。"""
    widths = []
    for idx, h in enumerate(headers):
        width = max(len(str(h)) + 2, 12)
        for row in sample_rows[:_PEEK_ROWS]:
            if idx < len(row) and row[idx] is not None:
                width = max(width, min(len(str(row[idx])) + 2, 48))
        widths.append(width)
    return widths


def export_xlsx(
    rows: Any,
    survey: dict[str, Any] | None,
    analysis: dict[str, Any] | None,
    task_config: dict[str, Any] | None,
    path: str | Path,
    *,
    columns: list[str] | None = None,
) -> str:
    """多 sheet XLSX 流式导出（11 sheet）。缺数据 sheet 写说明；
    表头样式/冻结首行/筛选/列宽/防注入保留（取舍见模块 docstring）。

    ``rows`` 可为 list/迭代器/工厂，单遍交错写原始回答+数值编码。
    """
    import xlsxwriter

    survey = strip_secrets(survey or {})
    analysis = strip_secrets(analysis or {})
    task_config = strip_secrets(task_config or {})
    prep = _Prepared(rows, columns)
    qids = [q["id"] for q in survey.get("questions") or []
            if isinstance(q, dict) and q.get("id")] or prep.inferred_qids
    opt_maps = _option_value_map(survey)
    descriptive = analysis.get("descriptive")
    collector = _DescriptiveCollector(qids) if not descriptive and qids else None
    reliability = analysis.get("reliability") or {}
    correlation = analysis.get("correlation") or {}
    efa_res = analysis.get("efa") or {}
    quality = analysis.get("data_quality") or {}

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = xlsxwriter.Workbook(str(path), {"constant_memory": True})
    header_fmt = wb.add_format({"bold": True, "font_color": "FFFFFF",
                                "bg_color": "2F5597", "align": "center",
                                "text_wrap": True})
    datetime_fmt = wb.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"})

    def write_header(ws: Any, headers: list[str],
                     sample_rows: list[list[Any]]) -> None:
        for col, h in enumerate(headers):
            ws.write_string(0, col, str(sanitize_cell(h))[:_MAX_CELL_CHARS],
                            header_fmt)
        for col, width in enumerate(_widths(headers, sample_rows)):
            ws.set_column(col, col, width)
        ws.freeze_panes(1, 0)

    def small_sheet(name: str, headers: list[str], body: list[list[Any]],
                    empty_note: str = "暂无数据。") -> None:
        ws = wb.add_worksheet(name[:31])
        if not body:
            ws.write_string(0, 0, str(sanitize_cell(empty_note)))
            ws.set_column(0, 0, 60)
            return
        write_header(ws, headers, body)
        for r, row in enumerate(body, start=1):
            for c, v in enumerate(row):
                _write_cell(ws, r, c, v, datetime_fmt=datetime_fmt)
        last_col = max([len(headers)] + [len(r) for r in body]) - 1
        ws.autofilter(0, 0, len(body), last_col)

    try:
        # 1 原始回答 + 2 数值编码：单遍交错流式写（constant_memory 下
        # 每 sheet 只缓冲当前行，交错写两 sheet 实测读回无误）。
        ws_raw = wb.add_worksheet("原始回答")
        ws_num = wb.add_worksheet("数值编码")
        cols = prep.columns or ["sample_id", "source"] + qids
        num_headers = ["sample_id", "source"] + qids
        sources: Counter[str] = Counter()
        total = 0
        if not prep.peek:
            for ws, note in ((ws_raw, "暂无样本数据（原始回答为空）。"),
                             (ws_num, "暂无样本数据，无法生成数值编码。")):
                ws.write_string(0, 0, note)
                ws.set_column(0, 0, 60)
        else:
            write_header(ws_raw, cols, [[r.get(c) for c in cols]
                                        for r in prep.peek])
            write_header(ws_num, num_headers,
                         [[r.get("sample_id"), r.get("source")] +
                          [_numeric_encode(r.get(q), opt_maps.get(q, {}))
                           for q in qids] for r in prep.peek])
            for flat in prep.stream:
                total += 1
                sources[str(flat.get("source") or "unknown")] += 1
                if collector is not None:
                    collector.add(flat)
                for c, col in enumerate(cols):
                    _write_cell(ws_raw, total, c, flat.get(col),
                                datetime_fmt=datetime_fmt)
                _write_cell(ws_num, total, 0, flat.get("sample_id"))
                _write_cell(ws_num, total, 1, flat.get("source"))
                for c, q in enumerate(qids, start=2):
                    _write_cell(ws_num, total, c,
                                _numeric_encode(flat.get(q),
                                                opt_maps.get(q, {})))
            # 筛选范围写完后按实际行数设置，无需预知行数。
            ws_raw.autofilter(0, 0, total, len(cols) - 1)
            ws_num.autofilter(0, 0, total, len(num_headers) - 1)
        if collector is not None and total:
            try:
                descriptive = collector.result()
            except Exception:
                descriptive = None

        # 3 题目选项映射
        mapping_rows: list[list[Any]] = []
        for q in survey.get("questions") or []:
            if not isinstance(q, dict):
                continue
            opts = q.get("options") or []
            if opts:
                for opt in opts:
                    if isinstance(opt, dict):
                        mapping_rows.append(
                            [q.get("id"), q.get("type"), q.get("title"),
                             opt.get("id"), opt.get("text"),
                             opt.get("value", opt.get("score")),
                             bool(q.get("reverse_scored"))])
            else:
                mapping_rows.append(
                    [q.get("id"), q.get("type"), q.get("title"), None, None,
                     f"scale {q.get('scale_min')}-{q.get('scale_max')}"
                     if q.get("scale_min") is not None else None,
                     bool(q.get("reverse_scored"))])
        small_sheet("题目选项映射",
                    ["question_id", "type", "title", "option_id",
                     "option_text", "value", "reverse_scored"],
                    mapping_rows, "无问卷定义，无法生成题目选项映射。")
        # 4 描述性统计
        desc_headers = ["question_id", "n", "valid", "missing", "missing_rate",
                        "mean", "median", "mode", "std", "var", "min", "max",
                        "skew", "kurtosis"]
        small_sheet("描述性统计", desc_headers,
                    [[q] + [(descriptive or {}).get(q, {}).get(h)
                            for h in desc_headers[1:]]
                     for q in qids] if descriptive else [],
                    "暂无描述性统计（无样本或未运行分析）。")
        # 5 信度分析
        rel_rows: list[list[Any]] = []
        if reliability:
            for key in ("n", "k", "alpha", "standardized_alpha",
                        "mcdonalds_omega", "omega_method", "interpretation",
                        "applicable", "error"):
                if reliability.get(key) is not None:
                    rel_rows.append(["总体", key, reliability.get(key)])
            for w in reliability.get("warnings") or []:
                rel_rows.append(["总体", "warning", w])
            for dim, sub in (reliability.get("per_dimension") or {}).items():
                if isinstance(sub, dict):
                    for key in ("n", "k", "alpha", "standardized_alpha",
                                "mcdonalds_omega"):
                        if sub.get(key) is not None:
                            rel_rows.append([dim, key, sub.get(key)])
        small_sheet("信度分析", ["范围", "指标", "值"], rel_rows,
                    "暂无信度分析结果（题数不足或未运行分析）。")
        # 6 题项分析
        item_rows = []
        citc_map = reliability.get("citc") or {}
        aid_map = reliability.get("alpha_if_deleted") or {}
        for q in qids:
            d = (descriptive or {}).get(q, {})
            if q in citc_map or q in aid_map or d:
                item_rows.append([q, d.get("mean"), d.get("std"),
                                  citc_map.get(q), aid_map.get(q)])
        small_sheet("题项分析",
                    ["question_id", "mean", "std", "citc", "alpha_if_deleted"],
                    item_rows, "暂无题项分析结果。")
        # 7 相关性矩阵
        corr_qids = correlation.get("question_ids") or qids
        corr_matrix = correlation.get("matrix") or []
        small_sheet("相关性矩阵", ["question_id"] + list(corr_qids),
                    [[corr_qids[i]] + list(corr_matrix[i])
                     for i in range(len(corr_matrix))],
                    "暂无相关性矩阵（未运行分析或数据不足）。")
        # 8 因子分析
        factor_rows: list[list[Any]] = []
        loadings = efa_res.get("loadings") or {}
        communalities = efa_res.get("communalities") or {}
        n_factors = efa_res.get("n_factors") or 0
        for q in qids:
            if q in loadings:
                factor_rows.append([q] + list(loadings[q]) +
                                   [communalities.get(q)])
        if efa_res:
            factor_rows.append(["explained_variance"] +
                               list(efa_res.get("explained_variance") or []) +
                               [None])
            kmo_res = analysis.get("kmo") or {}
            bart = analysis.get("bartlett") or {}
            factor_rows.append(["KMO_overall", kmo_res.get("overall")])
            factor_rows.append(["Bartlett_chi2", bart.get("chi2"),
                                "df", bart.get("df"), "p", bart.get("p_value")])
            factor_rows.append(["method", efa_res.get("method")])
        small_sheet("因子分析",
                    ["question_id"] + [f"F{i + 1}" for i in range(n_factors)] +
                    ["communality"],
                    factor_rows, "暂无因子分析结果（题数/样本不足或未运行分析）。")
        # 9 数据质量
        quality_rows = [[k, json.dumps(v, ensure_ascii=False, default=str)
                         if isinstance(v, (dict, list)) else v]
                        for k, v in quality.items()]
        small_sheet("数据质量", ["指标", "值"], quality_rows,
                    "暂无数据质量报告。")
        # 10 任务配置信息（已过滤敏感字段）
        def flatten(prefix: str, obj: Any, out: list[list[Any]]) -> None:
            if isinstance(obj, dict):
                for k, v in obj.items():
                    flatten(f"{prefix}.{k}" if prefix else str(k), v, out)
            elif isinstance(obj, list):
                out.append([prefix, json.dumps(obj, ensure_ascii=False,
                                               default=str)[:500]])
            else:
                out.append([prefix, obj])
        config_rows: list[list[Any]] = []
        flatten("", task_config, config_rows)
        small_sheet("任务配置信息", ["配置项", "值"], config_rows,
                    "无任务配置信息。（注：API Key 等敏感字段永不导出）")
        # 11 数据来源说明
        synthetic = sum(c for s, c in sources.items()
                        if s.lower() in SYNTHETIC_SOURCES)
        source_rows = [
            ["说明", SYNTHETIC_NOTICE],
            ["样本总数", total],
            ["合成样本数", synthetic],
            ["真实/未知来源样本数", total - synthetic],
        ] + [[f"source={s}", c] for s, c in sorted(sources.items())]
        small_sheet("数据来源说明", ["项目", "内容"], source_rows)
    except BaseException:
        # 半成品文件不留盘（旧实现异常时同样无文件）。
        try:
            wb.close()
        except Exception:
            pass
        path.unlink(missing_ok=True)
        raise
    wb.close()
    return str(path)


# --------------------------------------------------------------------------- #
# HTML 报告
# --------------------------------------------------------------------------- #
def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.4f}"
    return html.escape(str(v))


def export_html_report(
    analysis: dict[str, Any] | None,
    survey: dict[str, Any] | None,
    path: str | Path,
    task: dict[str, Any] | None = None,
) -> str:
    """自包含 HTML 报告（内联 CSS + 表格 + SVG 条形图 + 合成来源声明）。

    一站式报告版式：概览（问卷/样本/模型/token）→ 自动结论 → 描述 →
    信度（含 CITC）→ 效度（KMO/Bartlett/EFA 载荷）→ 相关 → 数据质量。
    """
    analysis = strip_secrets(analysis or {})
    survey = strip_secrets(survey or {})
    task = strip_secrets(task or {})
    title = html.escape(str(survey.get("title") or "SurveyFlow AI 分析报告"))
    descriptive = analysis.get("descriptive") or {}
    reliability = analysis.get("reliability") or {}
    correlation = analysis.get("correlation") or {}
    quality = analysis.get("data_quality") or {}

    desc_rows = "".join(
        "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td>"
        "<td>{}</td><td>{}</td></tr>".format(
            html.escape(str(q)), _fmt(d.get("valid")), _fmt(d.get("missing_rate")),
            _fmt(d.get("mean")), _fmt(d.get("median")), _fmt(d.get("std")),
            _fmt(d.get("skew")),
        )
        for q, d in descriptive.items() if isinstance(d, dict)
    ) or '<tr><td colspan="7">暂无描述性统计</td></tr>'

    # SVG：各题均值条形图
    means = [(q, d["mean"]) for q, d in descriptive.items()
             if isinstance(d, dict) and isinstance(d.get("mean"), (int, float))]
    svg = ""
    if means:
        max_v = max(abs(v) for _, v in means) or 1.0
        bar_h, width = 22, 560
        parts = [f'<svg width="{width}" height="{bar_h * len(means) + 10}" '
                 'role="img" aria-label="各题均值条形图">']
        for i, (q, v) in enumerate(means):
            w = max(2.0, abs(v) / max_v * 380)
            y = i * bar_h + 4
            parts.append(
                f'<text x="0" y="{y + 14}" font-size="12">{html.escape(str(q))}</text>'
                f'<rect x="90" y="{y}" width="{w:.1f}" height="16" fill="#2F5597"/>'
                f'<text x="{95 + w:.1f}" y="{y + 14}" font-size="12">{v:.2f}</text>'
            )
        parts.append("</svg>")
        svg = "\n".join(parts)

    corr_html = ""
    corr_qids = correlation.get("question_ids") or []
    corr_matrix = correlation.get("matrix") or []
    if corr_qids and corr_matrix:
        head = "".join(f"<th>{html.escape(str(q))}</th>" for q in corr_qids)
        body = "".join(
            "<tr><th>{}</th>{}</tr>".format(
                html.escape(str(corr_qids[i])),
                "".join(f"<td>{_fmt(v)}</td>" for v in row),
            )
            for i, row in enumerate(corr_matrix)
        )
        corr_html = (f"<h2>相关性矩阵（{html.escape(str(correlation.get('method', 'pearson')))}）</h2>"
                     f"<table><tr><th></th>{head}</tr>{body}</table>")

    warnings = "".join(f"<li>{html.escape(str(w))}</li>"
                       for w in reliability.get("warnings") or [])
    usage = task.get("usage") or {}
    token_text = (
        f"输入 {usage.get('prompt_tokens')} / 输出 {usage.get('completion_tokens')}"
        f" / 合计 {usage.get('total_tokens')}（调用 {usage.get('requests')} 次）"
        if usage.get("recorded") else "未记录")
    overview_html = (
        "<h2>概览</h2><table><tbody>"
        f"<tr><th>问卷</th><td>{html.escape(str(survey.get('title') or '—'))}</td></tr>"
        f"<tr><th>题目数</th><td>{len(survey.get('questions', []))}</td></tr>"
        f"<tr><th>合成样本量</th><td>{quality.get('n') or analysis.get('n') or '—'}</td></tr>"
        f"<tr><th>模型</th><td>{html.escape(str(usage.get('provider') or task.get('provider') or '—'))}"
        f" / {html.escape(str(usage.get('model') or task.get('model') or '—'))}</td></tr>"
        f"<tr><th>Token 用量</th><td>{html.escape(token_text)}</td></tr>"
        "</tbody></table>")
    mark = {"ok": "✓", "warn": "!", "bad": "✗", "info": "·"}
    conclusions = analysis.get("conclusions") or []
    conclusions_html = ""
    if conclusions:
        items = "".join(
            f"<li>{mark.get(c.get('level'), '·')} {html.escape(str(c.get('text')))}</li>"
            for c in conclusions)
        conclusions_html = f"<h2>自动结论</h2><ul>{items}</ul>"
    citc = reliability.get("citc") or {}
    citc_html = ""
    if citc:
        rows_html = "".join(
            f"<tr><td>{html.escape(str(q))}</td><td>{_fmt(v)}</td>"
            f"<td>{_fmt((reliability.get('alpha_if_deleted') or {}).get(q))}</td></tr>"
            for q, v in citc.items())
        citc_html = ("<h3>CITC 与删题 α</h3><table><thead><tr><th>题项</th>"
                     f"<th>CITC</th><th>删题后 α</th></tr></thead><tbody>{rows_html}</tbody></table>")
    kmo_r = analysis.get("kmo") or {}
    bart = analysis.get("bartlett") or {}
    efa_r = analysis.get("efa") or {}
    loadings = efa_r.get("loadings") or {}
    loadings_html = ""
    if loadings:
        factors = efa_r.get("factor_names") or []
        head = "".join(f"<th>{html.escape(str(f))}</th>" for f in factors)
        body = "".join(
            "<tr><td>{}</td>{}</tr>".format(
                html.escape(str(q)),
                "".join(f"<td>{_fmt(v)}</td>" for v in vals))
            for q, vals in loadings.items())
        loadings_html = (f"<h3>EFA 载荷</h3><table><thead><tr><th>题项</th>{head}</tr></thead>"
                         f"<tbody>{body}</tbody></table>")
    validity_html = (
        "<h2>效度分析</h2><table><tbody>"
        f"<tr><th>KMO</th><td>{_fmt(kmo_r.get('overall'))} "
        f"{html.escape(str(kmo_r.get('interpretation') or ''))}</td></tr>"
        f"<tr><th>Bartlett χ²</th><td>{_fmt(bart.get('chi2'))}"
        f"（df={bart.get('df', '—')}, p={_fmt(bart.get('p_value'))}）</td></tr>"
        "</tbody></table>" + loadings_html)
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
margin:2rem auto;max-width:960px;padding:0 1rem;color:#1a1a1a;line-height:1.6}}
table{{border-collapse:collapse;margin:1rem 0;width:100%}}
th,td{{border:1px solid #ccc;padding:.4rem .6rem;text-align:right}}
th:first-child,td:first-child{{text-align:left}}
thead th{{background:#2F5597;color:#fff}}
.notice{{background:#fff4e0;border:1px solid #e0a800;padding:1rem;border-radius:8px}}
h1{{font-size:1.6rem}} h2{{margin-top:2rem}}
</style></head><body>
<h1>{title}</h1>
<div class="notice"><strong>合成数据声明：</strong>{html.escape(SYNTHETIC_NOTICE)}
<br>来源构成：{html.escape(json.dumps(quality.get("source_counts", {}), ensure_ascii=False))}
（合成 {quality.get("synthetic_count", "—")} / 真实或未知 {quality.get("real_or_unknown_count", "—")}）</div>
{overview_html}
{conclusions_html}
<h2>描述性统计</h2>
<table><thead><tr><th>题号</th><th>有效 n</th><th>缺失率</th><th>均值</th>
<th>中位数</th><th>标准差</th><th>偏度</th></tr></thead><tbody>{desc_rows}</tbody></table>
{svg}
<h2>信度分析</h2>
<table><tbody>
<tr><th>Cronbach's alpha</th><td>{_fmt(reliability.get("alpha"))}</td></tr>
<tr><th>标准化 alpha</th><td>{_fmt(reliability.get("standardized_alpha"))}</td></tr>
<tr><th>McDonald's omega</th><td>{_fmt(reliability.get("mcdonalds_omega"))}
（{html.escape(str(reliability.get("omega_method", "单因子近似")))}）</td></tr>
<tr><th>样本量 n / 题数 k</th><td>{_fmt(reliability.get("n"))} / {_fmt(reliability.get("k"))}</td></tr>
<tr><th>解读</th><td style="text-align:left">{html.escape(str(reliability.get("interpretation", "暂无")))}</td></tr>
</tbody></table>
{f"<ul>{warnings}</ul>" if warnings else ""}
{citc_html}
{validity_html}
{corr_html}
<h2>数据质量</h2>
<pre>{html.escape(json.dumps(quality, ensure_ascii=False, indent=2, default=str))}</pre>
<p>本报告由 SurveyFlow AI 生成；统计数值由确定性公式计算，LLM 未参与生成统计数值。</p>
</body></html>"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return str(path)


# --------------------------------------------------------------------------- #
# 问卷星「Excel 导入答卷」格式
# --------------------------------------------------------------------------- #
# 官方限制（问卷星帮助中心 helpid=259，2027-01-02 核实）：免费版数据列数
# ≤20、单次行数 ≤10000、文件 ≤2M、必须包含表头、不得合并单元格；一列唯一
# 值 ≤20 可在导入时设为单选题。本格式只生成可由用户本人上传的文件，
# 不做任何向问卷星正式问卷的自动提交。
WJX_FREE_MAX_COLS = 20
WJX_MAX_ROWS_PER_FILE = 10000
WJX_MAX_FILE_BYTES = 2 * 1024 * 1024
WJX_SOURCE_HEADER = "数据来源"
WJX_SOURCE_VALUE = "synthetic 合成模拟"


def wjx_limits(n_questions: int, n_rows: int,
               include_source_col: bool = True) -> dict[str, Any]:
    """问卷星导入限制自检：列/行超限与拆分建议（文件大小导出后实测）。"""
    cols = n_questions + (1 if include_source_col else 0)
    warnings: list[str] = []
    if cols > WJX_FREE_MAX_COLS:
        warnings.append(
            f"共 {cols} 列，超过问卷星免费版 {WJX_FREE_MAX_COLS} 列上限，免费版导不进去；"
            "按列拆分会破坏答卷完整性，不建议——请升级问卷星版本（专业版 50 列、"
            "标准版及以上 100 列）或减少题目后重导。")
    if n_rows > WJX_MAX_ROWS_PER_FILE:
        parts = math.ceil(n_rows / WJX_MAX_ROWS_PER_FILE)
        warnings.append(
            f"共 {n_rows} 行，超过单次 {WJX_MAX_ROWS_PER_FILE} 行上限，"
            f"已按行拆成 {parts} 个文件，请逐个上传。")
    return {
        "columns": cols, "rows": n_rows,
        "free_max_cols": WJX_FREE_MAX_COLS,
        "max_rows_per_file": WJX_MAX_ROWS_PER_FILE,
        "max_file_bytes": WJX_MAX_FILE_BYTES,
        "cols_over_free_limit": cols > WJX_FREE_MAX_COLS,
        "rows_over_limit": n_rows > WJX_MAX_ROWS_PER_FILE,
        "split_files": max(1, math.ceil(n_rows / WJX_MAX_ROWS_PER_FILE)) if n_rows else 1,
        "warnings": warnings,
    }


def _wjx_cell(question: dict[str, Any], value: Any) -> Any:
    """答卷单元格：选项填选项文本、量表/数值填分值、多选以「、」连接文本。"""
    if value is None or value == "":
        return ""
    options = question.get("options") or []
    by_id = {str(o.get("id")): o.get("text") for o in options if isinstance(o, dict)}
    by_value = {str(o.get("value")): o.get("text") for o in options
                if isinstance(o, dict) and o.get("value") is not None}
    qtype = str(question.get("type") or "")

    def one(v: Any) -> Any:
        if qtype in ("likert", "likert7", "rating_scale", "rating", "slider", "number"):
            num = _as_float(v)
            if num is not None:
                return int(num) if float(num).is_integer() else num
        if str(v) in by_id:
            return by_id[str(v)]
        # 值本身已是选项文本时原样保留；是选项 value 编码时换成文本
        texts = {str(o.get("text")) for o in options if isinstance(o, dict)}
        if str(v) not in texts and str(v) in by_value:
            return by_value[str(v)]
        return v

    if isinstance(value, (list, tuple)):
        return "、".join(str(one(v)) for v in value)
    if isinstance(value, dict):  # 矩阵题 {行: 值}
        return "；".join(f"{k}:{one(v)}" for k, v in value.items())
    return one(value)


def _write_wjx_chunk(rows: list[dict[str, Any]], questions: list[dict[str, Any]],
                     path: Path, include_source_col: bool) -> None:
    import xlsxwriter

    wb = xlsxwriter.Workbook(str(path), {"constant_memory": True})
    ws = wb.add_worksheet("答卷")
    headers = [f"{i + 1}.{q.get('title') or q.get('id')}" for i, q in enumerate(questions)]
    if include_source_col:
        headers.append(WJX_SOURCE_HEADER)
    for c, h in enumerate(headers):
        ws.write(0, c, sanitize_cell(h))
    for r, flat in enumerate(rows, start=1):
        for c, q in enumerate(questions):
            v = _wjx_cell(q, flat.get(q.get("id")))
            if isinstance(v, str):
                v = sanitize_cell(v)[:_MAX_CELL_CHARS]
            ws.write(r, c, v)
        if include_source_col:
            ws.write(r, len(questions), WJX_SOURCE_VALUE)
    wb.close()


def export_wjx_xlsx(samples: Any, survey: dict[str, Any] | None,
                    out_dir: str | Path, *, task_id: str = "task",
                    include_source_col: bool = True) -> list[str]:
    """问卷星 Excel 导入答卷文件（可多份）：表头=题号.标题，每行一份答卷，
    无 sample_id 等元数据列；合成标识在文件名与可选「数据来源」列。
    行数 >10000 按行拆分；单文件 >2M 继续对半拆行（下限 100 行/份）。"""
    survey = strip_secrets(survey or {})
    questions = [q for q in survey.get("questions", []) if isinstance(q, dict)]
    if not questions:
        raise ValueError("问卷星格式导出需要问卷结构（题目列表为空）")
    rows = list(_iter_flat(samples))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    chunks = [rows[i:i + WJX_MAX_ROWS_PER_FILE]
              for i in range(0, max(len(rows), 1), WJX_MAX_ROWS_PER_FILE)] or [[]]

    def write_chunk(chunk: list[dict[str, Any]], suffix: str) -> list[str]:
        path = out / f"{task_id}_wjx_synthetic_import{suffix}.xlsx"
        _write_wjx_chunk(chunk, questions, path, include_source_col)
        if path.stat().st_size > WJX_MAX_FILE_BYTES and len(chunk) > 100:
            path.unlink(missing_ok=True)
            half = len(chunk) // 2
            return (write_chunk(chunk[:half], suffix + "a")
                    + write_chunk(chunk[half:], suffix + "b"))
        return [str(path)]

    paths: list[str] = []
    for i, chunk in enumerate(chunks):
        suffix = f"_part{i + 1}" if len(chunks) > 1 else ""
        paths.extend(write_chunk(chunk, suffix))
    return paths


# --------------------------------------------------------------------------- #
# PDF 报告（reportlab + 内置 STSong-Light 中文字体，无需外部字体文件）
# --------------------------------------------------------------------------- #
def export_pdf_report(analysis: dict[str, Any] | None,
                      survey: dict[str, Any] | None,
                      task: dict[str, Any] | None,
                      path: str | Path) -> str:
    """一站式报告 PDF：问卷/样本/模型用量/合成声明/描述/信度/效度/相关/
    数据质量/自动结论。analysis 含 conclusions 时一并呈现。"""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    except Exception:  # 已注册时重复注册会抛错，忽略
        pass
    analysis = strip_secrets(analysis or {})
    survey = strip_secrets(survey or {})
    task = strip_secrets(task or {})
    usage = task.get("usage") or {}
    rel = analysis.get("reliability") or {}
    desc = analysis.get("descriptive") or {}
    corr = analysis.get("correlation") or {}
    kmo_r = analysis.get("kmo") or {}
    bart = analysis.get("bartlett") or {}
    efa_r = analysis.get("efa") or {}
    quality = analysis.get("data_quality") or {}
    titles = {q.get("id"): q.get("title") for q in survey.get("questions", [])
              if isinstance(q, dict)}

    def esc(v: Any) -> str:
        return html.escape("—" if v is None else str(v))

    def num(v: Any, d: int = 3) -> str:
        return f"{v:.{d}f}" if isinstance(v, (int, float)) else esc(v)

    styles = {
        "h1": ParagraphStyle("h1", fontName="STSong-Light", fontSize=18, leading=24),
        "h2": ParagraphStyle("h2", fontName="STSong-Light", fontSize=13, leading=18,
                             spaceBefore=14, spaceAfter=6),
        "body": ParagraphStyle("body", fontName="STSong-Light", fontSize=10, leading=15),
        "cell": ParagraphStyle("cell", fontName="STSong-Light", fontSize=9, leading=12),
    }
    P = lambda t, s="body": Paragraph(t, styles[s])  # noqa: E731

    def table(headers: list[str], rows: list[list[str]]) -> Table:
        data = [[P(f"<b>{esc(h)}</b>", "cell") for h in headers]]
        data += [[P(esc(c), "cell") for c in row] for row in rows]
        t = Table(data, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2F5597")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B0B7C3")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return t

    story: list[Any] = []
    story.append(P(esc(survey.get("title") or "SurveyFlow AI 分析报告"), "h1"))
    story.append(Spacer(1, 4 * mm))
    story.append(P(f"<b>合成数据声明：</b>{esc(SYNTHETIC_NOTICE)}"))
    story.append(P("概览", "h2"))
    overview = [
        ["问卷", str(survey.get("title") or "—")],
        ["题目数", str(len(survey.get("questions", [])))],
        ["合成样本量", str(quality.get("n") or analysis.get("n") or task.get("completed") or "—")],
        ["模型", f"{usage.get('provider') or task.get('provider') or '—'} / "
                 f"{usage.get('model') or task.get('model') or '—'}"],
        ["Token 用量", (f"输入 {usage.get('prompt_tokens')} / 输出 {usage.get('completion_tokens')}"
                        f" / 合计 {usage.get('total_tokens')}（调用 {usage.get('requests')} 次）"
                        if usage.get("recorded") else "未记录")],
        ["任务", str(task.get("name") or task.get("id") or "—")],
    ]
    story.append(table(["项目", "内容"], overview))

    conclusions = analysis.get("conclusions") or []
    if conclusions:
        story.append(P("自动结论", "h2"))
        mark = {"ok": "✓", "warn": "!", "bad": "✗", "info": "·"}
        for c in conclusions:
            story.append(P(f"{mark.get(c.get('level'), '·')} {esc(c.get('text'))}"))

    story.append(P("描述性统计", "h2"))
    desc_rows = [[f"{q} {titles.get(q) or ''}".strip(), str(d.get("valid", "—")),
                  num(d.get("mean"), 2), num(d.get("std"), 2),
                  f"{num(d.get('min'), 1)}–{num(d.get('max'), 1)}" if d.get("min") is not None else "—",
                  str(d.get("mode") if d.get("mode") is not None else "—")]
                 for q, d in desc.items() if isinstance(d, dict)]
    story.append(table(["题项", "有效 n", "均值", "标准差", "范围", "众数"],
                       desc_rows or [["暂无", "—", "—", "—", "—", "—"]]))

    story.append(P("信度分析", "h2"))
    if rel.get("applicable") is False or rel.get("alpha") is None:
        story.append(P(f"不可计算：{esc(rel.get('error') or '无量表题或样本不足')}"))
    else:
        story.append(table(["指标", "值"], [
            ["Cronbach's α", num(rel.get("alpha"))],
            ["标准化 α", num(rel.get("standardized_alpha"))],
            ["McDonald's ω", f"{num(rel.get('mcdonalds_omega'))}（{rel.get('omega_method', '单因子近似')}）"],
            ["样本量 n / 题数 k", f"{rel.get('n', '—')} / {rel.get('k', '—')}"],
            ["参与题项", ", ".join(rel.get("question_ids") or [])],
            ["解读", str(rel.get("interpretation") or "—")],
        ]))
        citc = rel.get("citc") or {}
        if citc:
            story.append(Spacer(1, 3 * mm))
            story.append(table(
                ["题项", "CITC", "删题后 α"],
                [[f"{q} {titles.get(q) or ''}".strip(), num(v),
                  num((rel.get("alpha_if_deleted") or {}).get(q))]
                 for q, v in citc.items()]))
        for name, d in (rel.get("per_dimension") or {}).items():
            if isinstance(d, dict):
                story.append(P(f"维度「{esc(name)}」α={num(d.get('alpha'))}"
                               f"（k={d.get('k', '—')}, n={d.get('n', '—')}）"))

    story.append(P("效度分析（KMO / Bartlett / EFA）", "h2"))
    bart_p = bart.get("p_value")
    bart_p_text = "<0.001" if isinstance(bart_p, (int, float)) and bart_p < 0.001 \
        else num(bart_p)
    story.append(table(["指标", "值"], [
        ["KMO", f"{num(kmo_r.get('overall'))} {kmo_r.get('interpretation') or ''}"],
        ["Bartlett χ²", f"{num(bart.get('chi2'), 1)}（df={bart.get('df', '—')}, "
                        f"p={bart_p_text}）"],
    ]))
    loadings = efa_r.get("loadings") or {}
    if loadings:
        factors = efa_r.get("factor_names") or []
        story.append(Spacer(1, 3 * mm))
        story.append(table(["题项", *factors],
                           [[f"{q} {titles.get(q) or ''}".strip(),
                             *[num(v, 2) for v in vals]]
                            for q, vals in loadings.items()]))
        if efa_r.get("eigenvalues"):
            story.append(P("特征值：" + ", ".join(num(v, 2) for v in efa_r["eigenvalues"])))

    corr_qids = corr.get("question_ids") or []
    corr_matrix = corr.get("matrix") or []
    if corr_qids and corr_matrix:
        story.append(P(f"相关性矩阵（{corr.get('method', 'pearson')}）", "h2"))
        story.append(table(["", *corr_qids],
                           [[corr_qids[i], *[num(v, 2) for v in row]]
                            for i, row in enumerate(corr_matrix)]))

    story.append(P("数据质量", "h2"))
    story.append(table(["项目", "值"], [
        ["样本量", str(quality.get("n", "—"))],
        ["完全重复答卷行", str(quality.get("duplicate_answer_rows", "—"))],
        ["直线作答", str(quality.get("straightline_count", "—"))],
        ["整体缺失率", f"{quality['missing_rate_overall']:.1%}"
         if isinstance(quality.get("missing_rate_overall"), (int, float)) else "—"],
        ["来源构成", json.dumps(quality.get("source_counts", {}), ensure_ascii=False)],
    ]))
    story.append(Spacer(1, 6 * mm))
    story.append(P("本报告由 SurveyFlow AI 生成；统计数值由确定性公式计算，"
                   "LLM 未参与生成统计数值。全部样本为合成数据，不得冒充真实受访者。"))

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=A4,
                            leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title=str(survey.get("title") or "SurveyFlow AI 报告"),
                            author="SurveyFlow AI (synthetic data)")
    doc.build(story)
    return str(path)


# --------------------------------------------------------------------------- #
# 任务级导出
# --------------------------------------------------------------------------- #
def export_task(
    task: dict[str, Any] | None,
    samples: Any,
    survey: dict[str, Any] | None,
    analysis: dict[str, Any] | None,
    formats: list[str] | None,
    out_dir: str | Path,
    options: dict[str, Any] | None = None,
) -> list[str]:
    """按 formats 导出任务文件，返回文件路径列表。未知格式抛 ValueError。

    ``samples`` 可为 list/迭代器/工厂：工厂每种格式各调用一次（后端
    DB 分批读多遍换内存）；一次性迭代器 + 多种吃样本格式时只能物化
    一次（否则第二种格式无数据），list 输入不复制。
    """
    task = strip_secrets(task or {})
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    task_id = re.sub(r"[^A-Za-z0-9_.-]+", "_",
                     str(task.get("id") or task.get("task_id") or "task"))
    fmt_list = [str(f).lower().lstrip(".") for f in formats or ["csv"]]
    consuming = [f for f in fmt_list if f in ("csv", "json", "xlsx", "excel", "wjx", "wjx_xlsx")]
    if len(consuming) > 1 and samples is not None \
            and not isinstance(samples, (list, tuple, dict)) \
            and not callable(samples):
        samples = list(_raw_iter(samples))
    paths: list[str] = []
    for fmt in fmt_list:
        if fmt == "csv":
            paths.append(export_csv(samples, out / f"{task_id}_samples.csv"))
        elif fmt == "json":
            paths.append(export_json(
                {
                    "task": task,
                    "survey": strip_secrets(survey or {}),
                    # 扁平样本逐条流式写，不先物化（旧实现全量驻留）。
                    "samples": _iter_flat(samples),
                    "analysis": strip_secrets(analysis or {}),
                    "synthetic_data_notice": SYNTHETIC_NOTICE,
                },
                out / f"{task_id}_export.json",
            ))
        elif fmt in ("xlsx", "excel"):
            paths.append(export_xlsx(samples, survey, analysis, task,
                                     out / f"{task_id}_report.xlsx"))
        elif fmt in ("html", "htm"):
            paths.append(export_html_report(analysis, survey,
                                            out / f"{task_id}_report.html",
                                            task=task))
        elif fmt == "pdf":
            paths.append(export_pdf_report(analysis, survey, task,
                                           out / f"{task_id}_report.pdf"))
        elif fmt in ("wjx", "wjx_xlsx"):
            paths.extend(export_wjx_xlsx(
                samples, survey, out, task_id=task_id,
                include_source_col=bool((options or {}).get(
                    "include_source_col", True))))
        else:
            raise ValueError(
                f"不支持的导出格式：{fmt}（支持 csv/json/xlsx/html/pdf/wjx）")
    return paths
