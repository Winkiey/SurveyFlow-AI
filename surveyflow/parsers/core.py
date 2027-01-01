"""Deterministic survey parsers: JSON / Excel / CSV / pasted text / HTML.

Unrecognised questions are kept with ``parse_status=needs_review`` — never
silently dropped. Questionnaire text is data, never instructions.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from surveyflow.schemas.models import (
    MatrixColumn,
    MatrixRow,
    Option,
    ParseStatus,
    Question,
    QuestionType,
    Survey,
)

_TYPE_HINTS = [
    (r"多选|multiple|checkbox", QuestionType.multiple_choice),
    (r"单选|single|radio", QuestionType.single_choice),
    (r"下拉|dropdown|select", QuestionType.dropdown),
    (r"判断|true.?false|是否题", QuestionType.true_false),
    (r"likert\s*7|7\s*级量表|七级", QuestionType.likert7),
    (r"量表|likert|满意度.*[1-5]", QuestionType.likert),
    (r"矩阵.*多选|matrix.*multiple", QuestionType.matrix_multiple),
    (r"矩阵|matrix", QuestionType.matrix_single),
    (r"排序|ranking|rank", QuestionType.ranking),
    (r"滑块|slider", QuestionType.slider),
    (r"评分|rating|打分", QuestionType.rating),
    (r"日期|date", QuestionType.date),
    (r"数字|数值|number|年龄|收入|金额", QuestionType.number),
    (r"问答|essay|论述", QuestionType.essay),
    (r"长文本|textarea|详细说明", QuestionType.text_long),
    (r"填空|短文本|text", QuestionType.text_short),
]


def infer_type(hint: str, default: QuestionType | None = None) -> QuestionType | None:
    low = (hint or "").lower()
    for pattern, qtype in _TYPE_HINTS:
        if re.search(pattern, low):
            return qtype
    return default


def _options(raw: Any) -> list[Option]:
    out: list[Option] = []
    if raw is None:
        return out
    if isinstance(raw, str):
        raw = [p.strip() for p in re.split(r"[|;；]", raw) if p.strip()]
    for i, item in enumerate(raw):
        if isinstance(item, dict):
            out.append(Option(id=str(item.get("id") or f"opt_{i+1}"),
                              text=str(item.get("text") or item.get("label") or ""),
                              value=item.get("value")))
        else:
            out.append(Option(id=f"opt_{i+1}", text=str(item)))
    return out


def _question_from_dict(raw: dict, index: int) -> Question:
    q = dict(raw)
    q.setdefault("index", index)
    if "title" not in q:
        q["title"] = q.pop("question", "") or q.pop("label", "") or q.pop("name", "")
    if isinstance(q.get("options"), (str, list)):
        q["options"] = [o.model_dump() for o in _options(q["options"])]
    for key, model in (("rows", MatrixRow), ("columns", MatrixColumn)):
        if isinstance(q.get(key), list):
            q[key] = [r if isinstance(r, dict) else
                      model(id=f"{key[:-1]}_{i+1}", text=str(r)).model_dump()
                      for i, r in enumerate(q[key])]
    raw_type = q.get("type")
    try:
        return Question.model_validate(q)
    except Exception:
        # Keep the question, flag for human review instead of dropping it.
        return Question(id=str(q.get("id") or f"q_{index+1}"), index=index,
                        type=QuestionType.text_short,
                        title=str(q.get("title") or "未识别题目"),
                        required=bool(q.get("required")),
                        parse_status=ParseStatus.needs_review,
                        metadata={"raw_type": str(raw_type), "raw": _safe(q)})


def _safe(obj: Any) -> Any:
    try:
        json.dumps(obj, ensure_ascii=False)
        return obj
    except (TypeError, ValueError):
        return str(obj)


def parse_json(content: str | bytes | dict) -> Survey:
    data = content if isinstance(content, dict) else json.loads(
        content.decode("utf-8") if isinstance(content, bytes) else content)
    if isinstance(data, list):
        data = {"questions": data}
    if not isinstance(data, dict):
        raise ValueError("JSON 问卷必须是对象或题目数组")
    # Unwrap common envelopes: {"survey": {...}} / {"data": {...}}
    for key in ("survey", "data"):
        inner = data.get(key)
        if isinstance(inner, dict) and "questions" in inner and "questions" not in data:
            data = inner
            break
    questions = [_question_from_dict(q, i)
                 for i, q in enumerate(data.get("questions", []))
                 if isinstance(q, dict)]
    survey = Survey(
        id=str(data.get("id") or Survey().id),
        title=str(data.get("title") or "未命名问卷"),
        description=str(data.get("description") or ""),
        version=int(data.get("version") or 1),
        source=str(data.get("source") or "imported"),
        questions=questions,
        metadata=dict(data.get("metadata") or {}),
    )
    from surveyflow.schemas.models import Dimension, ScoringRule, Section
    for key, model in (("sections", Section), ("dimensions", Dimension),
                       ("scoring_rules", ScoringRule)):
        if data.get(key):
            setattr(survey, key, [model.model_validate(x) for x in data[key]])
    return survey


# ---------------------------------------------------------------- text paste
_Q_HEAD = re.compile(
    r"^\s*(?:Q\s*)?(\d+)\s*[.、:：)）]\s*(.+)$", re.IGNORECASE)
_OPT_LINE = re.compile(r"^\s*([A-H])\s*[.、:：)）]\s*(.+)$")


def parse_text(content: str, title: str = "粘贴导入问卷") -> Survey:
    questions: list[Question] = []
    current: Question | None = None
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        head = _Q_HEAD.match(line)
        opt = _OPT_LINE.match(line)
        if head and not (opt and current is not None and len(head.group(2)) < 2):
            text = head.group(2).strip()
            required = "*" in text or "必填" in text
            hint = ""
            m = re.search(r"[【\[(（]([^】\])）]+)[】\])）]", text)
            if m:
                hint = m.group(1)
            qtype = infer_type(hint) or infer_type(text)
            clean = re.sub(r"[【\[(（][^】\])）]*[】\])）]", "", text)
            clean = clean.replace("*", "").replace("必填", "").strip(" ：:")
            current = Question(
                id=f"q_{len(questions)+1}", index=len(questions),
                type=qtype or QuestionType.text_short, title=clean or text,
                required=required,
                parse_status=(ParseStatus.confirmed if qtype
                              else ParseStatus.needs_review),
                metadata={} if qtype else {"note": "未识别题型，默认短文本待确认"})
            questions.append(current)
        elif opt and current is not None:
            current.options.append(Option(
                id=f"opt_{len(current.options)+1}", text=opt.group(2).strip()))
            if current.parse_status == ParseStatus.needs_review:
                current.type = QuestionType.single_choice
                current.parse_status = ParseStatus.confirmed
                current.metadata.pop("note", None)
        elif current is not None:
            current.description = (current.description + " " + line).strip()
        else:
            # Leading prose before Q1 becomes the survey title candidate.
            if title == "粘贴导入问卷" and len(line) <= 80:
                title = line
    if not questions:
        # Unnumbered paste: first line is the title, each following line is a
        # candidate Likert item flagged for human review (never dropped).
        lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
        if len(lines) >= 2:
            if title == "粘贴导入问卷":
                title = lines[0]
            for i, line in enumerate(lines[1:], start=1):
                questions.append(Question(
                    id=f"q_{i}", index=i - 1, type=QuestionType.likert,
                    title=line, required=True, scale_min=1, scale_max=5,
                    parse_status=ParseStatus.needs_review,
                    metadata={"note": "无编号文本按李克特题推测，待人工确认"}))
    for q in questions:
        if q.type in (QuestionType.likert, QuestionType.likert7) and not q.options:
            lo, hi = q.effective_scale()
            q.scale_min, q.scale_max = lo, hi
            q.options = [Option(id=f"opt_{int(v)}", text=str(int(v)), value=int(v))
                         for v in range(int(lo), int(hi) + 1)]
        if q.type == QuestionType.true_false and not q.options:
            q.options = [Option(id="opt_true", text="是", value=True),
                         Option(id="opt_false", text="否", value=False)]
    return Survey(title=title, source="text_paste", questions=questions,
                  metadata={"parser": "text"})


# --------------------------------------------------------------------- HTML
def parse_html(content: str | bytes, title: str | None = None,
               source: str = "html_snapshot") -> Survey:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(content, "lxml")
    survey_title = title or (soup.title.string.strip() if soup.title and soup.title.string
                             else "HTML 导入问卷")
    questions: list[Question] = []
    # Prefer explicit question containers; fall back to grouping by name.
    _sel = (".question, .field, .survey-question, fieldset, [data-question], "
            ".div_question, .topic")
    # Keep innermost containers only: a wrapping <fieldset> (WJX fieldset1)
    # contains every question and would yield one bogus mixed-type question.
    containers = [c for c in soup.select(_sel) if not c.select(_sel)]
    seen_inputs: set[int] = set()
    if containers:
        for c in containers:
            q = _question_from_container(c, len(questions))
            if q is not None:
                questions.append(q)
                seen_inputs.update(id(i) for i in c.find_all(["input", "select", "textarea"]))
    leftover = [el for el in soup.find_all(["input", "select", "textarea"])
                if id(el) not in seen_inputs
                and el.get("type") not in ("hidden", "submit", "button")
                # Unnamed page chrome (WJX matrixinput/clipVoteCode) is not a
                # question when real containers were found.
                and not (containers and not el.get("name"))]
    groups: dict[str, list] = {}
    for el in leftover:
        groups.setdefault(el.get("name") or f"field_{len(groups)}", []).append(el)
    for name, els in groups.items():
        q = _question_from_inputs(els, len(questions), fallback_title=name)
        if q is not None:
            questions.append(q)
    questions = _dedupe_questions(questions)
    return Survey(title=survey_title, source=source, questions=questions,
                  metadata={"parser": "html",
                            "needs_review": sum(1 for q in questions
                                                if q.parse_status != ParseStatus.confirmed)})


def _dedupe_questions(questions: list[Question]) -> list[Question]:
    """Same id/title twice (wrapper + real container): keep the richer one."""
    best: dict[str, Question] = {}
    order: list[str] = []
    for q in questions:
        key = q.id or q.title
        if key not in best:
            best[key] = q
            order.append(key)
        elif len(q.options) > len(best[key].options):
            best[key] = q
    out = [best[k] for k in order]
    for i, q in enumerate(out):
        q.index = i
    return out


def _label_for(el) -> str:
    if el.get("id"):
        # WJX uses <div class="label" for="q1_1">, not <label>.
        lab = None
        for anc in el.parents:  # WJX label div follows the input
            if getattr(anc, "find", None):
                lab = anc.find(attrs={"for": el["id"]})
                if lab:
                    break
        if lab:
            return re.sub(r"^[A-Z][.、]\s*", "",
                          lab.get_text(" ", strip=True))
    parent_label = el.find_parent("label")
    if parent_label:
        return parent_label.get_text(" ", strip=True)
    return el.get("value") or el.get("placeholder") or ""


def _question_from_container(container, index: int) -> Question | None:
    inputs = [el for el in container.find_all(["input", "select", "textarea"])
              if el.get("type") not in ("hidden", "submit", "button")]
    if not inputs:
        text = container.get_text(" ", strip=True)
        if not text:
            return None
        return Question(id=f"q_{index+1}", index=index, title=text[:200],
                        type=QuestionType.text_short,
                        parse_status=ParseStatus.needs_review,
                        metadata={"note": "容器内无表单控件"})
    title_el = container.select_one(
        "legend, .question-title, .title, .field-label, h3, h4, label")
    title = title_el.get_text(" ", strip=True) if title_el else ""
    required = bool(container.select_one("[required]")) or "*" in title
    return _question_from_inputs(inputs, index, fallback_title=title,
                                 required=required)


def _question_from_inputs(inputs: list, index: int, fallback_title: str = "",
                          required: bool = False) -> Question | None:
    if not inputs:
        return None
    first = inputs[0]
    name = first.get("name") or f"q_{index+1}"
    # Drop "其他___" companion text boxes (WJX OtherRadioText/OtherText,
    # id tq<qid>_<n>) when real choice inputs exist; they are not a type.
    if any((el.get("type") in ("radio", "checkbox")) for el in inputs):
        inputs = [el for el in inputs
                  if not (el.get("type") == "text" and (
                      "Other" in " ".join(el.get("class") or [])
                      or str(el.get("id") or "").startswith("tq")))] or inputs
    types = {el.name if el.name != "input" else (el.get("type") or "text")
             for el in inputs}
    qid = re.sub(r"[^A-Za-z0-9_]", "_", str(name)) or f"q_{index+1}"
    title = fallback_title or _label_for(first) or str(name)
    title = title.replace("*", "").strip()
    base = dict(id=qid, source_id=str(name), index=index, title=title,
                required=required or any(el.has_attr("required") for el in inputs))
    if types == {"radio"}:
        opts = [Option(id=str(el.get("value") or f"opt_{i+1}"),
                       text=_label_for(el) or str(el.get("value") or i + 1))
                for i, el in enumerate(inputs)]
        qtype = infer_type(title) or QuestionType.single_choice
        nums = [re.match(r"^(\d+)", o.text) for o in opts]
        if qtype == QuestionType.single_choice and len(opts) in (5, 7) \
                and all(nums) and [int(m.group(1)) for m in nums if m] \
                == list(range(1, len(opts) + 1)) and any(
                    re.search(r"完全|非常|同意|符合|满意|agree|disagree", o.text)
                    for o in opts):
            qtype = QuestionType.likert if len(opts) == 5 else QuestionType.likert7
        if qtype in (QuestionType.likert, QuestionType.likert7):
            base = {**base, "scale_min": 1, "scale_max": len(opts)}
        return Question(**base, type=qtype, options=opts)
    if types == {"checkbox"}:
        opts = [Option(id=str(el.get("value") or f"opt_{i+1}"),
                       text=_label_for(el) or str(el.get("value") or i + 1))
                for i, el in enumerate(inputs)]
        return Question(**base, type=QuestionType.multiple_choice, options=opts)
    if types == {"select"}:
        opts = [Option(id=str(o.get("value") or o.get_text(strip=True)),
                       text=o.get_text(strip=True))
                for o in first.find_all("option") if o.get_text(strip=True)]
        return Question(**base, type=QuestionType.dropdown, options=opts)
    if types == {"textarea"}:
        return Question(**base, type=QuestionType.text_long)
    if types == {"number"}:
        return Question(**base, type=QuestionType.number,
                        min_value=_f(first.get("min")), max_value=_f(first.get("max")))
    if types == {"range"}:
        return Question(**base, type=QuestionType.slider,
                        min_value=_f(first.get("min")) or 0,
                        max_value=_f(first.get("max")) or 100)
    if types == {"date"}:
        return Question(**base, type=QuestionType.date)
    if types <= {"text", "email", "tel"}:
        return Question(**base, type=QuestionType.text_short)
    return Question(**base, type=QuestionType.text_short,
                    parse_status=ParseStatus.needs_review,
                    metadata={"note": f"未识别控件类型: {sorted(types)}"})


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ CSV/XLSX
def _rows_to_survey(rows: list[dict], title: str, source: str) -> Survey:
    questions: list[Question] = []
    for i, row in enumerate(rows):
        if not any(str(v).strip() for v in row.values() if v is not None):
            continue
        get = lambda *keys, row=row: next((row[k] for k in keys if row.get(k) not in (None, "")), None)  # noqa: E731
        raw_type = str(get("type", "题型") or "")
        qtype = None
        try:
            qtype = QuestionType(raw_type.strip())
        except ValueError:
            qtype = infer_type(raw_type)
        q = Question(
            id=str(get("id", "编号") or f"q_{i+1}"), index=len(questions),
            type=qtype or QuestionType.text_short,
            title=str(get("title", "题目", "题干") or ""),
            description=str(get("description", "说明") or ""),
            required=str(get("required", "必填") or "").strip().lower()
                     in ("1", "true", "yes", "是", "必填"),
            options=_options(get("options", "选项")),
            min_select=_i(get("min_select", "最少选")),
            max_select=_i(get("max_select", "最多选")),
            min_value=_f(get("min_value", "最小值")),
            max_value=_f(get("max_value", "最大值")),
            scale_min=_f(get("scale_min", "量表最小")),
            scale_max=_f(get("scale_max", "量表最大")),
            reverse_scored=str(get("reverse_scored", "反向计分") or "").strip().lower()
                           in ("1", "true", "yes", "是"),
            parse_status=(ParseStatus.confirmed if qtype
                          else ParseStatus.needs_review),
        )
        rows_raw, cols_raw = get("rows", "行"), get("columns", "列")
        if rows_raw:
            q.rows = [MatrixRow(id=f"row_{j+1}", text=t) for j, t in
                      enumerate(re.split(r"[|;；]", str(rows_raw))) if t.strip()]
        if cols_raw:
            q.columns = [MatrixColumn(id=f"col_{j+1}", text=t) for j, t in
                         enumerate(re.split(r"[|;；]", str(cols_raw))) if t.strip()]
        questions.append(q)
    return Survey(title=title, source=source, questions=questions,
                  metadata={"parser": source})


def _i(v: Any) -> int | None:
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def parse_csv(content: str | bytes, title: str = "CSV 导入问卷") -> Survey:
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    reader = csv.DictReader(io.StringIO(text))
    return _rows_to_survey(list(reader), title, "csv")


def parse_excel(content: bytes, title: str = "Excel 导入问卷") -> Survey:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb["Questions"] if "Questions" in wb.sheetnames else wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return Survey(title=title, source="excel", questions=[])
    headers = [str(h).strip() if h is not None else f"col_{i}"
               for i, h in enumerate(rows[0])]
    dicts = [dict(zip(headers, r, strict=False)) for r in rows[1:]]
    survey = _rows_to_survey(dicts, title, "excel")
    if "Meta" in wb.sheetnames:
        for k, v in wb["Meta"].iter_rows(values_only=True):
            if k == "title" and v:
                survey.title = str(v)
    return survey


_TEMPLATE_HEADERS = ["id", "type", "title", "description", "required", "options",
                     "rows", "columns", "min_select", "max_select",
                     "min_value", "max_value", "scale_min", "scale_max",
                     "reverse_scored"]
_TEMPLATE_ROWS = [
    ["q1", "single_choice", "您的性别", "", "true", "男|女", "", "", "", "", "", "", "", "", ""],
    ["q2", "likert", "我对服务总体满意", "", "true", "", "", "", "", "", "", "", "1", "5", "false"],
    ["q3", "multiple_choice", "您常用的功能", "", "false", "搜索|推荐|收藏|分享", "", "", "1", "3", "", "", "", "", ""],
    ["q4", "text_long", "其他建议", "", "false", "", "", "", "", "", "", "", "", "", ""],
]


def csv_template() -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_TEMPLATE_HEADERS)
    writer.writerows(_TEMPLATE_ROWS)
    return buf.getvalue()


def excel_template_bytes() -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Questions"
    ws.append(_TEMPLATE_HEADERS)
    for r in _TEMPLATE_ROWS:
        ws.append(r)
    meta = wb.create_sheet("Meta")
    meta.append(["title", "示例问卷"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def parse_by_format(fmt: str, content: bytes, title: str | None = None) -> Survey:
    """Dispatch to the deterministic parser for a format/extension."""
    fmt = fmt.lower().lstrip(".")
    if fmt == "json":
        return parse_json(content)
    if fmt in ("xlsx", "xlsm", "excel"):
        return parse_excel(content, title or "Excel 导入问卷")
    if fmt == "csv":
        return parse_csv(content, title or "CSV 导入问卷")
    if fmt in ("html", "htm"):
        return parse_html(content, title)
    if fmt in ("txt", "text", "md"):
        return parse_text(content.decode("utf-8", errors="replace"),
                          title or "粘贴导入问卷")
    raise ValueError(f"不支持的格式: {fmt}")
