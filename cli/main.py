"""SurveyFlow AI CLI（argparse，零额外依赖）。

退出码：0 成功；1 一般错误；2 用法/校验错误；3 本地 API 不可达/请求失败。
所有命令支持 ``--json`` 输出机器可读 JSON。
离线闭环：``simulate`` 用 CLI 内置最小 Mock 生成器兜底（核心生成器未就绪时），
生成样本明确标识 source=synthetic_mock，绝不冒充真实数据。
任务类命令调用本地 API（默认 http://127.0.0.1:8000/api/v1，--api-base 可配）。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_API_BASE = "http://127.0.0.1:8000/api/v1"

EXAMPLE_SURVEY: dict[str, Any] = {
    "id": "example-satisfaction",
    "title": "示例问卷：学习满意度（Mock 演示）",
    "questions": [
        {"id": f"Q{i}", "type": "likert", "title": f"示例题 {i}",
         "scale_min": 1, "scale_max": 5,
         "options": [{"id": str(v), "text": str(v), "value": v} for v in range(1, 6)],
         "reverse_scored": i == 5}
        for i in range(1, 7)
    ],
    "dimensions": [
        {"id": "D1", "name": "维度一", "question_ids": ["Q1", "Q2", "Q3"]},
        {"id": "D2", "name": "维度二", "question_ids": ["Q4", "Q5", "Q6"]},
    ],
}


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def _emit(args: argparse.Namespace, payload: Any, human: str | None = None) -> None:
    if getattr(args, "json_output", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(human if human is not None else
              json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _fail(args: argparse.Namespace, message: str, code: int = 1) -> int:
    if getattr(args, "json_output", False):
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    else:
        print(f"错误：{message}", file=sys.stderr)
    return code


def load_config(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"配置文件不存在：{p}")
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:
            raise RuntimeError("读取 YAML 需要 pyyaml：pip install pyyaml") from exc
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("配置文件顶层必须是对象（dict）")
    return data


def normalize_config(config: dict[str, Any]) -> dict[str, Any]:
    """Accept both flat CLI config and the spec YAML shape
    (survey.source / generation.sample_size / models.objective / export.*)."""
    cfg = dict(config)
    gen = cfg.get("generation") or {}
    if "sample_size" not in cfg and gen.get("sample_size") is not None:
        cfg["sample_size"] = gen["sample_size"]
    if "seed" not in cfg and gen.get("seed") is not None:
        cfg["seed"] = gen["seed"]
    models = cfg.get("models") or {}
    objective = models.get("objective") or {}
    if "model" not in cfg and objective.get("provider"):
        cfg["model"] = objective["provider"]
    export = cfg.get("export") or {}
    if "formats" not in cfg and export.get("formats"):
        cfg["formats"] = export["formats"]
    if "output_dir" not in cfg and export.get("output_dir"):
        cfg["output_dir"] = export["output_dir"]
    return cfg

def resolve_survey(config: dict[str, Any], base_dir: Path | None = None) -> dict[str, Any]:
    """config.survey 内嵌 / config.survey_path 文件 / 内置示例问卷。"""
    survey_cfg = config.get("survey")
    if isinstance(survey_cfg, dict) and survey_cfg.get("questions"):
        return survey_cfg
    survey_path = (config.get("survey_path") or config.get("survey_file")
                   or (survey_cfg.get("source") if isinstance(survey_cfg, dict) else None)
                   or (survey_cfg.get("input") if isinstance(survey_cfg, dict) else None))
    if survey_path:
        p = Path(survey_path)
        if not p.is_absolute() and not p.exists():
            for cand in (base_dir / p if base_dir else None,
                         base_dir.parent / p if base_dir else None,
                         Path.cwd() / p):
                if cand is not None and cand.exists():
                    p = cand
                    break
        try:
            from surveyflow.parsers import parse_by_format as _pbf
            parsed = _pbf(p.suffix.lower().lstrip("."), p.read_bytes())
            return parsed.model_dump(mode="json")
        except Exception:
            data = load_config(p)
            for _k in ("survey", "data"):
                if isinstance(data.get(_k), dict) and "questions" in data[_k]:
                    return data[_k]
            return data
    return json.loads(json.dumps(EXAMPLE_SURVEY))


def validate_survey(survey: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    questions = survey.get("questions")
    if not isinstance(questions, list) or not questions:
        return ["问卷缺少 questions 或为空"]
    seen: set[str] = set()
    for q in questions:
        if not isinstance(q, dict) or not q.get("id"):
            errors.append(f"题目缺少 id：{q!r}")
            continue
        if q["id"] in seen:
            errors.append(f"题目 id 重复：{q['id']}")
        seen.add(q["id"])
        if not q.get("type"):
            errors.append(f"题目 {q['id']} 缺少 type")
    for dim in survey.get("dimensions") or []:
        for qid in (dim.get("question_ids") or []) if isinstance(dim, dict) else []:
            if qid not in seen:
                errors.append(f"维度引用了不存在的题目：{qid}")
    return errors


def validate_config(config: dict[str, Any], base_dir: Path | None = None) -> list[str]:
    config = normalize_config(config)
    errors: list[str] = []
    sample_size = config.get("sample_size", 100)
    if not isinstance(sample_size, int) or sample_size <= 0:
        errors.append("sample_size 必须是正整数")
    if sample_size and isinstance(sample_size, int) and sample_size > 100000:
        errors.append("sample_size 超过上限 100000")
    try:
        errors += validate_survey(resolve_survey(config, base_dir))
    except Exception as exc:
        errors.append(str(exc))
    return errors


def estimate(config: dict[str, Any], base_dir: Path | None = None) -> dict[str, Any]:
    """粗略成本估算（注明假设；Mock 成本为 0，不冒充真实报价）。"""
    config = normalize_config(config)
    survey = resolve_survey(config, base_dir)
    n_q = len(survey.get("questions") or [])
    sample_size = int(config.get("sample_size", 100))
    model = str(config.get("model") or config.get("provider") or "mock")
    tokens_per_sample = 300 + n_q * 40  # 假设：提示词 300 + 每题约 40 token
    total_tokens = tokens_per_sample * sample_size
    return {
        "model": model,
        "sample_size": sample_size,
        "question_count": n_q,
        "estimated_tokens": total_tokens,
        "estimated_cost": 0.0 if model == "mock" else None,
        "currency": "USD",
        "note": ("Mock 模型离线运行成本为 0。" if model == "mock" else
                 "真实模型成本取决于供应商定价，此处仅估 token 量，"
                 "未配置价格表时不编造金额。"),
        "assumptions": "每样本约 300 + 题数×40 token（粗略估算）",
    }


def mock_generate(survey: dict[str, Any], sample_size: int, seed: int = 42) -> list[dict[str, Any]]:
    """CLI 内置最小 Mock 生成器（离线兜底）。

    每维度一个潜在特质 + 题项噪声，生成 1–5 分 Likert 回答，
    使信度处于真实量表常见区间；反向题按反向方向生成原始分。
    样本 source 明确标识 synthetic_mock。
    """
    rng = random.Random(seed)
    questions = [q for q in survey.get("questions") or [] if isinstance(q, dict)]
    dim_of: dict[str, str] = {}
    for dim in survey.get("dimensions") or []:
        if isinstance(dim, dict):
            for qid in dim.get("question_ids") or []:
                dim_of[qid] = str(dim.get("id") or dim.get("name"))
    rows: list[dict[str, Any]] = []
    for i in range(sample_size):
        traits = {d: rng.gauss(0, 1) for d in set(dim_of.values()) or {"_all"}}
        row: dict[str, Any] = {"sample_id": f"mock-{i + 1:05d}", "source": "synthetic_mock"}
        for q in questions:
            lo = q.get("scale_min") or 1
            hi = q.get("scale_max") or 5
            mid = (lo + hi) / 2
            trait = traits.get(dim_of.get(q["id"], "_all"), rng.gauss(0, 1))
            latent = mid + 0.9 * trait + rng.gauss(0, 0.7)
            value = int(round(max(lo, min(hi, latent))))
            if q.get("reverse_scored"):
                value = int(lo + hi - value)
            row[q["id"]] = value
        rows.append(row)
    return rows


def api_request(api_base: str, method: str, path: str,
                payload: dict[str, Any] | None = None) -> Any:
    url = api_base.rstrip("/") + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", "replace")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"API 返回 HTTP {exc.code}：{detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ConnectionError(
            f"无法连接本地 API {url}（{exc}）。请先启动后端：surveyflow serve，"
            "或用 --api-base 指定地址。"
        ) from exc


def read_data_file(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"数据文件不存在：{p}")
    suffix = p.suffix.lower()
    if suffix == ".csv":
        with p.open(newline="", encoding="utf-8-sig") as fh:
            rows = []
            for raw in csv.DictReader(fh):
                row: dict[str, Any] = {}
                for k, v in raw.items():
                    if v in ("", None):
                        row[k] = None
                        continue
                    try:
                        row[k] = int(v)
                    except (ValueError, TypeError):
                        try:
                            row[k] = float(v)
                        except (ValueError, TypeError):
                            row[k] = v
                rows.append(row)
            return rows
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb["原始回答"] if "原始回答" in wb.sheetnames else wb.active
        values = list(ws.iter_rows(values_only=True))
        if not values:
            return []
        headers = [str(h) for h in values[0]]
        return [dict(zip(headers, row, strict=False)) for row in values[1:] if any(v is not None for v in row)]
    if suffix == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("samples") or data.get("rows") or []
        return list(data)
    raise ValueError(f"不支持的数据文件格式：{suffix}（支持 csv/xlsx/json）")


# --------------------------------------------------------------------------- #
# 命令实现
# --------------------------------------------------------------------------- #
def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.dir)
    target.mkdir(parents=True, exist_ok=True)
    config_path = target / "surveyflow.yaml"
    created = []
    if not config_path.exists():
        config_path.write_text(
            "# SurveyFlow AI 配置（合成数据明确标识；API Key 只走环境变量，不写在此处）\n"
            "model: mock\nsample_size: 100\nseed: 42\n"
            "output_dir: outputs\nformats: [csv, xlsx, json, html]\n",
            encoding="utf-8",
        )
        created.append(str(config_path))
    survey_path = target / "example_survey.json"
    if not survey_path.exists():
        survey_path.write_text(json.dumps(EXAMPLE_SURVEY, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        created.append(str(survey_path))
    _emit(args, {"created": created, "dir": str(target)},
          f"已初始化 {target}，新建文件：{created or '无（已存在，未覆盖）'}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        return _fail(args, "未安装 uvicorn：pip install uvicorn fastapi 后再启动后端", 2)
    print(f"启动后端 backend.app.main:app 于 http://{args.host}:{args.port} …")
    uvicorn.run("backend.app.main:app", host=args.host, port=args.port,
                reload=args.reload)
    return 0


def cmd_models(args: argparse.Namespace) -> int:
    models = [
        {"id": "mock", "provider": "mock", "offline": True,
         "note": "离线 Mock，无需 API Key，生成 synthetic_mock 合成样本"},
    ]
    for env_name, provider in (("OPENAI_API_KEY", "openai"),
                               ("ANTHROPIC_API_KEY", "anthropic"),
                               ("GEMINI_API_KEY", "gemini"),
                               ("DEEPSEEK_API_KEY", "deepseek")):
        models.append({"id": provider, "provider": provider, "offline": False,
                       "configured": bool(os.environ.get(env_name)),
                       "note": f"Key 经环境变量 {env_name} 配置（不回显）"})
    if args.models_command == "list":
        _emit(args, {"models": models},
              "\n".join(f"{m['id']}\t{'离线' if m['offline'] else '在线'}"
                        f"\t{m['note']}" for m in models))
        return 0
    # test
    if args.model == "mock":
        _emit(args, {"model": "mock", "ok": True, "note": "Mock 离线可用"},
              "mock：连接正常（离线）")
        return 0
    env_map = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
               "gemini": "GEMINI_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}
    env_name = env_map.get(args.model)
    if not env_name:
        return _fail(args, f"未知模型：{args.model}（可用 mock/openai/anthropic/gemini/deepseek）", 2)
    if not os.environ.get(env_name):
        return _fail(args, f"未配置环境变量 {env_name}，无法测试 {args.model}（UNVERIFIED）", 2)
    _emit(args, {"model": args.model, "ok": None,
                 "note": "已检测到 Key 配置；真实连通性需经后端 Provider 测试（UNVERIFIED）"},
          f"{args.model}：已配置 Key，真实连通性 UNVERIFIED（请经后端测试）")
    return 0


def cmd_parse(args: argparse.Namespace) -> int:
    p = Path(args.input)
    if not p.exists():
        return _fail(args, f"输入文件不存在：{p}", 2)
    if p.suffix.lower() in (".json", ".yaml", ".yml", ".html", ".htm", ".xlsx", ".csv", ".txt"):
        try:
            from surveyflow.parsers import parse_by_format as _pbf  # type: ignore
            fmt = p.suffix.lower().lstrip(".")
            parsed = _pbf(fmt, p.read_bytes())
            survey = parsed.model_dump(mode="json") if hasattr(parsed, "model_dump") else dict(parsed)
        except Exception:
            survey = load_config(p) if p.suffix.lower() in (".json", ".yaml", ".yml") else {}
            for _k in ("survey", "data"):
                if isinstance(survey.get(_k), dict) and "questions" in survey[_k]:
                    survey = survey[_k]
                    break
        errors = validate_survey(survey)
        payload = {"survey_id": survey.get("id"), "title": survey.get("title"),
                   "question_count": len(survey.get("questions") or []),
                   "questions": survey.get("questions") or [],
                   "dimensions": survey.get("dimensions") or [],
                   "valid": not errors, "errors": errors}
    else:  # 纯文本：每行一题的最小解析兜底
        lines = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        payload = {"title": lines[0] if lines else None,
                   "question_count": max(len(lines) - 1, 0),
                   "questions": [{"id": f"Q{i}", "type": "likert", "title": ln,
                                  "scale_min": 1, "scale_max": 5}
                                 for i, ln in enumerate(lines[1:], start=1)],
                   "valid": True, "errors": [],
                   "note": "纯文本最小解析（每行一题）；复杂问卷请用后端解析引擎确认"}
    _emit(args, payload,
          f"解析完成：{payload['question_count']} 题，valid={payload['valid']}"
          + (f"，错误：{payload['errors']}" if payload["errors"] else ""))
    return 0 if payload["valid"] else 2


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except Exception as exc:
        return _fail(args, str(exc), 2)
    errors = validate_config(config, Path(args.config).parent)
    _emit(args, {"valid": not errors, "errors": errors},
          "配置校验通过" if not errors else "配置校验失败：\n- " + "\n- ".join(errors))
    return 0 if not errors else 2


def cmd_estimate(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
        result = estimate(config, Path(args.config).parent)
    except Exception as exc:
        return _fail(args, str(exc), 2)
    _emit(args, result,
          f"样本 {result['sample_size']} × {result['question_count']} 题，"
          f"估算 token {result['estimated_tokens']}，成本 {result['estimated_cost']}。"
          f"{result['note']}")
    return 0


def cmd_simulate(args: argparse.Namespace) -> int:
    from surveyflow.exporters import export_task
    from surveyflow.statistics import analyze_dataset

    try:
        config = load_config(args.config) if args.config else {}
    except Exception as exc:
        return _fail(args, str(exc), 2)
    config = normalize_config(config)
    base = Path(args.config).parent if args.config else Path.cwd()
    errors = validate_config(config, base)
    if errors:
        return _fail(args, "配置校验失败：" + "；".join(errors), 2)
    survey = resolve_survey(config, base)
    sample_size = args.sample_size or int(config.get("sample_size", 100))
    seed = args.seed if args.seed is not None else int(config.get("seed", 42))
    model = str(config.get("model") or "mock")
    if model != "mock":
        return _fail(args, f"离线 simulate 仅支持 mock 模型（收到 {model}）；"
                           "真实模型请经后端任务运行", 2)
    rows = mock_generate(survey, sample_size, seed)
    analysis = analyze_dataset(rows, {"survey": survey})
    out_dir = Path(args.output or config.get("output_dir") or "outputs/simulate")
    formats = (args.formats.split(",") if args.formats
               else config.get("formats") or ["csv", "xlsx", "json", "html"])
    task = {"id": "simulate-mock", "model": "mock", "sample_size": sample_size,
            "seed": seed, "source": "synthetic_mock",
            "generator": "CLI 内置最小 Mock 生成器（离线兜底）"}
    paths = export_task(task, rows, survey, analysis, list(formats), out_dir)
    rel = analysis.get("reliability") or {}
    payload = {"task": task, "sample_count": len(rows),
               "alpha": rel.get("alpha"), "files": paths,
               "synthetic_notice": "全部样本为 synthetic_mock 合成数据，不得冒充真实数据"}
    _emit(args, payload,
          f"Mock 模拟完成：{len(rows)} 条合成样本（synthetic_mock），"
          f"Cronbach's alpha={rel.get('alpha')}\n导出文件：\n" +
          "\n".join(f"  {p}" for p in paths))
    return 0


def cmd_task(args: argparse.Namespace) -> int:
    if args.task_command == "list":
        method, path = "GET", "/tasks"
    elif args.task_command == "status":
        method, path = "GET", f"/tasks/{args.task_id}"
    else:
        method, path = "POST", f"/tasks/{args.task_id}/{args.task_command}"
    try:
        result = api_request(args.api_base, method, path)
    except ConnectionError as exc:
        return _fail(args, str(exc), 3)
    except RuntimeError as exc:
        return _fail(args, str(exc), 3)
    _emit(args, result)
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    from surveyflow.statistics import analyze_dataset

    try:
        rows = read_data_file(args.input)
    except Exception as exc:
        return _fail(args, str(exc), 2)
    if not rows:
        return _fail(args, "数据文件为空", 2)
    config: dict[str, Any] = {}
    if args.config:
        try:
            cfg = load_config(args.config)
            config["survey"] = resolve_survey(cfg, Path(args.config).parent)
        except Exception as exc:
            return _fail(args, str(exc), 2)
    analysis = analyze_dataset(rows, config)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(
            json.dumps(analysis, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8")
    rel = analysis.get("reliability") or {}
    kmo_res = analysis.get("kmo") or {}
    _emit(args, analysis,
          f"分析完成：n={analysis['n']}，题数={len(analysis['question_ids'])}，"
          f"alpha={rel.get('alpha')}，KMO={kmo_res.get('overall')}"
          + (f"，结果已写入 {args.output}" if args.output else ""))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from surveyflow.exporters import export_task
    from surveyflow.statistics import analyze_dataset

    formats = [f.strip() for f in args.format.split(",") if f.strip()]
    out_dir = Path(args.output or "outputs/export")
    if args.task:
        try:
            task = api_request(args.api_base, "GET", f"/tasks/{args.task}")
            samples_resp = api_request(args.api_base, "GET",
                                       f"/tasks/{args.task}/samples")
        except (ConnectionError, RuntimeError) as exc:
            return _fail(args, str(exc), 3)
        task_data = task.get("data", task) if isinstance(task, dict) else {}
        samples = samples_resp.get("data", samples_resp) if isinstance(samples_resp, dict) else samples_resp
        if isinstance(samples, dict):
            samples = samples.get("samples") or samples.get("items") or []
        survey = task_data.get("survey") if isinstance(task_data, dict) else None
        analysis = analyze_dataset(samples, {"survey": survey} if survey else {})
        paths = export_task(task_data, samples, survey, analysis, formats, out_dir)
    elif args.input:
        try:
            rows = read_data_file(args.input)
        except Exception as exc:
            return _fail(args, str(exc), 2)
        analysis = analyze_dataset(rows, {})
        paths = export_task({"id": "export"}, rows, None, analysis, formats, out_dir)
    else:
        return _fail(args, "export 需要 --task 或 --input 之一", 2)
    _emit(args, {"files": paths}, "导出完成：\n" + "\n".join(f"  {p}" for p in paths))
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    """Alembic upgrade head（旧库自动 stamp）；--database-url 覆盖环境变量。"""
    from backend.app.migrate import run_migrations
    url = args.database_url or os.environ.get(
        "SURVEYFLOW_DATABASE_URL", "sqlite:///data/surveyflow.db")
    result = run_migrations(url)
    _emit(args, {"database_url": url, "result": result},
          f"数据库迁移完成：{result}（{url}）")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from mcp_server.server import main as mcp_main
    return mcp_main()


# --------------------------------------------------------------------------- #
# 参数解析
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="surveyflow",
        description="SurveyFlow AI：LLM 问卷模拟/统计平台 CLI（合成数据明确标识）",
    )
    parser.add_argument("--json", dest="json_output", action="store_true",
                        help="以 JSON 输出结果")
    sub = parser.add_subparsers(dest="command")

    def add_json(p: argparse.ArgumentParser) -> None:
        p.add_argument("--json", dest="json_output", action="store_true",
                       default=argparse.SUPPRESS, help="以 JSON 输出结果")

    p = sub.add_parser("init", help="初始化配置与示例问卷")
    p.add_argument("--dir", default=".")
    add_json(p)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("serve", help="启动后端 API（uvicorn backend.app.main:app）")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true")
    add_json(p)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("models", help="模型列表/连接测试")
    msub = p.add_subparsers(dest="models_command", required=True)
    mp = msub.add_parser("list", help="列出可用模型")
    add_json(mp)
    mp = msub.add_parser("test", help="测试模型连接")
    mp.add_argument("--model", default="mock")
    add_json(mp)
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("parse", help="解析问卷文件（json/yaml/txt）")
    p.add_argument("--input", required=True)
    add_json(p)
    p.set_defaults(func=cmd_parse)

    p = sub.add_parser("validate", help="校验任务配置")
    p.add_argument("--config", required=True)
    add_json(p)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("estimate", help="估算 token 与成本")
    p.add_argument("--config", required=True)
    add_json(p)
    p.set_defaults(func=cmd_estimate)

    p = sub.add_parser("simulate", help="离线 Mock 闭环：生成→统计→导出")
    p.add_argument("--config", default=None)
    p.add_argument("--sample-size", type=int, default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--output", default=None, help="输出目录")
    p.add_argument("--formats", default=None, help="逗号分隔，如 csv,xlsx,json,html")
    add_json(p)
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("task", help="任务管理（调用本地 API）")
    tsub = p.add_subparsers(dest="task_command", required=True)
    for name in ("list", "status", "pause", "resume", "cancel"):
        tp = tsub.add_parser(name, help=f"task {name}")
        if name != "list":
            tp.add_argument("task_id")
        tp.add_argument("--api-base", default=DEFAULT_API_BASE)
        add_json(tp)
    p.set_defaults(func=cmd_task)

    p = sub.add_parser("analyze", help="分析数据文件（csv/xlsx/json）")
    p.add_argument("--input", required=True)
    p.add_argument("--config", default=None)
    p.add_argument("--output", default=None, help="分析结果 JSON 输出路径")
    add_json(p)
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("export", help="导出任务或数据文件")
    p.add_argument("--task", default=None)
    p.add_argument("--input", default=None)
    p.add_argument("--format", default="csv,xlsx,json,html")
    p.add_argument("--output", default=None)
    p.add_argument("--api-base", default=DEFAULT_API_BASE)
    add_json(p)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("migrate", help="运行数据库迁移（Alembic upgrade head）")
    p.add_argument("--database-url", default=None,
                   help="默认 SURVEYFLOW_DATABASE_URL 或 sqlite:///data/surveyflow.db")
    add_json(p)
    p.set_defaults(func=cmd_migrate)

    p = sub.add_parser("mcp", help="启动 MCP server（stdio）")
    add_json(p)
    p.set_defaults(func=cmd_mcp)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return int(args.func(args))
    except BrokenPipeError:
        return 0
    except Exception as exc:  # 顶层兜底：明确报错而非堆栈
        return _fail(args, f"{type(exc).__name__}: {exc}", 1)


if __name__ == "__main__":
    raise SystemExit(main())
