"""SurveyFlow AI MCP server（stdio）。

优先使用官方 ``mcp`` SDK（v2 ``MCPServer`` / v1 ``FastMCP`` 均兼容）；
SDK 不可用时自动降级为内置 JSON-RPC over stdio 最小 MCP 兼容层
（initialize / ping / tools/list / tools/call），并在启动日志中注明。

工具分工：能离线做的（parse/validate/analyze/export/report）直接调用本地
surveyflow 模块；任务类调用本地 API（默认 http://127.0.0.1:8000/api/v1，
环境变量 SURVEYFLOW_API_BASE 可配），连不上时返回明确 error，不崩溃。
所有工具返回 JSON 可序列化 dict；绝不回显 API Key。
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
from collections.abc import Callable
from typing import Any

API_BASE = os.environ.get("SURVEYFLOW_API_BASE", "http://127.0.0.1:8000/api/v1")


def _clean(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def _api(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    from cli.main import api_request

    try:
        result = api_request(API_BASE, method, path, payload)
        return {"ok": True, "data": _clean(result)}
    except (ConnectionError, RuntimeError) as exc:
        return {"ok": False, "error": str(exc),
                "hint": "请先启动后端（surveyflow serve）或设置 SURVEYFLOW_API_BASE"}


# --------------------------------------------------------------------------- #
# 工具实现（每个返回 dict；错误以 {"ok": False, "error": ...} 形式返回）
# --------------------------------------------------------------------------- #
def list_models() -> dict[str, Any]:
    """列出可用模型（不回显任何 Key）。"""
    models = [{"id": "mock", "provider": "mock", "offline": True}]
    for env_name, provider in (("OPENAI_API_KEY", "openai"),
                               ("ANTHROPIC_API_KEY", "anthropic"),
                               ("GEMINI_API_KEY", "gemini"),
                               ("DEEPSEEK_API_KEY", "deepseek")):
        models.append({"id": provider, "provider": provider, "offline": False,
                       "configured": bool(os.environ.get(env_name))})
    return {"ok": True, "models": models}


def test_model_connection(model: str = "mock") -> dict[str, Any]:
    """测试模型连接；mock 离线可用，真实模型无 Key 时明确报 UNVERIFIED。"""
    if model == "mock":
        return {"ok": True, "model": "mock", "note": "Mock 离线可用"}
    env_map = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
               "gemini": "GEMINI_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}
    env_name = env_map.get(model)
    if not env_name:
        return {"ok": False, "error": f"未知模型：{model}"}
    if not os.environ.get(env_name):
        return {"ok": False, "error": f"未配置 {env_name}，{model} 连通性 UNVERIFIED"}
    return {"ok": True, "model": model,
            "note": "已配置 Key；真实连通性需经后端 Provider 测试（UNVERIFIED）"}


def parse_survey(text: str = "", survey: dict | None = None,
                 path: str = "") -> dict[str, Any]:
    """解析问卷：传 survey dict、文件 path 或纯文本（每行一题）。"""
    from cli.main import load_config, validate_survey

    try:
        if survey:
            data = survey
        elif path:
            data = load_config(path)
        elif text:
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            data = {"title": lines[0] if lines else None,
                    "questions": [{"id": f"Q{i}", "type": "likert", "title": ln,
                                   "scale_min": 1, "scale_max": 5}
                                  for i, ln in enumerate(lines[1:], start=1)],
                    "dimensions": []}
        else:
            return {"ok": False, "error": "需要提供 text、survey 或 path 之一"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    errors = validate_survey(data)
    return {"ok": not errors, "survey": _clean(data),
            "question_count": len(data.get("questions") or []), "errors": errors}


def get_survey_schema() -> dict[str, Any]:
    """返回统一 Survey Schema（JSON Schema 形式）。"""
    return {"ok": True, "schema": {
        "type": "object",
        "required": ["id", "title", "questions"],
        "properties": {
            "id": {"type": "string"},
            "title": {"type": "string"},
            "questions": {"type": "array", "items": {
                "type": "object",
                "required": ["id", "type", "title"],
                "properties": {
                    "id": {"type": "string"},
                    "type": {"type": "string",
                             "enum": ["single_choice", "multiple_choice", "likert",
                                      "scale", "text", "number", "matrix", "ranking"]},
                    "title": {"type": "string"},
                    "options": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"id": {"type": "string"},
                                       "text": {"type": "string"},
                                       "value": {"type": "number"}}}},
                    "scale_min": {"type": "number"},
                    "scale_max": {"type": "number"},
                    "dimension_ids": {"type": "array", "items": {"type": "string"}},
                    "reverse_scored": {"type": "boolean"},
                    "rows": {"type": "array"},
                    "columns": {"type": "array"},
                }}},
            "dimensions": {"type": "array", "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "name": {"type": "string"},
                               "question_ids": {"type": "array",
                                                "items": {"type": "string"}}}}},
        }}}


def validate_survey_tool(survey: dict) -> dict[str, Any]:
    from cli.main import validate_survey

    errors = validate_survey(survey or {})
    return {"ok": not errors, "valid": not errors, "errors": errors}


def parse_requirements(text: str) -> dict[str, Any]:
    """从自然语言需求中抽取结构化参数（启发式，注明不确定性）。"""
    sample_match = re.search(r"(\d+)\s*(?:个|名|份|条)?\s*(?:样本|受访者|问卷)", text or "")
    model = "mock"
    for name in ("openai", "anthropic", "claude", "gemini", "deepseek", "gpt"):
        if name in (text or "").lower():
            model = name
            break
    return {"ok": True,
            "sample_size": int(sample_match.group(1)) if sample_match else None,
            "model_hint": model,
            "raw_text": text,
            "note": "启发式抽取，执行前须经用户确认；未抽到的字段为 null，不编造"}


def validate_config_tool(config: dict) -> dict[str, Any]:
    from cli.main import validate_config

    errors = validate_config(config or {})
    return {"ok": not errors, "valid": not errors, "errors": errors}


def estimate_cost(config: dict) -> dict[str, Any]:
    from cli.main import estimate

    try:
        return {"ok": True, **estimate(config or {})}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def create_simulation_task(config: dict) -> dict[str, Any]:
    return _api("POST", "/tasks", config or {})


def start_task(task_id: str) -> dict[str, Any]:
    return _api("POST", f"/tasks/{task_id}/start")


def get_task_status(task_id: str) -> dict[str, Any]:
    return _api("GET", f"/tasks/{task_id}")


def pause_task(task_id: str) -> dict[str, Any]:
    return _api("POST", f"/tasks/{task_id}/pause")


def resume_task(task_id: str) -> dict[str, Any]:
    return _api("POST", f"/tasks/{task_id}/resume")


def cancel_task(task_id: str) -> dict[str, Any]:
    return _api("POST", f"/tasks/{task_id}/cancel")


def get_samples(task_id: str, limit: int = 100) -> dict[str, Any]:
    result = _api("GET", f"/tasks/{task_id}/samples?limit={int(limit)}")
    if result.get("ok"):
        result["synthetic_notice"] = "样本来源见每行 source 字段；synthetic* 为合成数据"
    return result


def analyze_reliability(rows: list, question_ids: list,
                        reverse_ids: list | None = None,
                        scale_min: float = 1, scale_max: float = 5,
                        dimensions: list | None = None) -> dict[str, Any]:
    from surveyflow.statistics import reliability

    try:
        return {"ok": True, **_clean(reliability(
            rows or [], question_ids or [], reverse_ids or [],
            scale_min, scale_max, dimensions))}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def analyze_factor(rows: list, question_ids: list,
                   n_factors: int | None = None) -> dict[str, Any]:
    from surveyflow.statistics import bartlett, efa, kmo

    try:
        return {"ok": True,
                "kmo": _clean(kmo(rows or [], question_ids or [])),
                "bartlett": _clean(bartlett(rows or [], question_ids or [])),
                "efa": _clean(efa(rows or [], question_ids or [], n_factors))}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def generate_report(analysis: dict, survey: dict | None = None,
                    output_path: str = "outputs/report.html") -> dict[str, Any]:
    from surveyflow.exporters import export_html_report

    try:
        path = export_html_report(analysis or {}, survey or {}, output_path)
        return {"ok": True, "path": path,
                "synthetic_notice": "报告内含合成数据声明"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def export_results(rows: list, survey: dict | None = None,
                   analysis: dict | None = None,
                   formats: list | None = None,
                   out_dir: str = "outputs/export",
                   task: dict | None = None) -> dict[str, Any]:
    from surveyflow.exporters import export_task
    from surveyflow.statistics import analyze_dataset

    try:
        if analysis is None:
            analysis = analyze_dataset(rows or [], {"survey": survey} if survey else {})
        paths = export_task(task or {"id": "mcp-export"}, rows or [], survey,
                            analysis, formats or ["csv", "xlsx", "json", "html"],
                            out_dir)
        return {"ok": True, "files": paths,
                "synthetic_notice": "导出文件含数据来源说明；敏感字段已过滤"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# 工具注册表：name -> (函数, 描述, 输入 schema)。输出 schema 统一为 object
# （含 ok 布尔与结果/错误字段），见 README。
_OBJ = {"type": "object"}
TOOLS: dict[str, tuple[Callable[..., dict[str, Any]], str, dict[str, Any]]] = {
    "list_models": (list_models, "列出可用模型（不回显 Key）",
                    {"type": "object", "properties": {}}),
    "test_model_connection": (test_model_connection, "测试模型连接",
        {"type": "object", "properties": {"model": {"type": "string", "default": "mock"}}}),
    "parse_survey": (parse_survey, "解析问卷（text/survey/path）",
        {"type": "object", "properties": {"text": {"type": "string"},
         "survey": _OBJ, "path": {"type": "string"}}}),
    "get_survey_schema": (get_survey_schema, "获取统一 Survey Schema",
        {"type": "object", "properties": {}}),
    "validate_survey": (validate_survey_tool, "校验问卷结构",
        {"type": "object", "required": ["survey"],
         "properties": {"survey": _OBJ}}),
    "parse_requirements": (parse_requirements, "从自然语言抽取模拟需求参数",
        {"type": "object", "required": ["text"],
         "properties": {"text": {"type": "string"}}}),
    "validate_config": (validate_config_tool, "校验任务配置",
        {"type": "object", "required": ["config"],
         "properties": {"config": _OBJ}}),
    "estimate_cost": (estimate_cost, "估算 token 与成本（Mock 为 0）",
        {"type": "object", "required": ["config"],
         "properties": {"config": _OBJ}}),
    "create_simulation_task": (create_simulation_task, "经本地 API 创建模拟任务",
        {"type": "object", "required": ["config"],
         "properties": {"config": _OBJ}}),
    "start_task": (start_task, "启动任务",
        {"type": "object", "required": ["task_id"],
         "properties": {"task_id": {"type": "string"}}}),
    "get_task_status": (get_task_status, "查询任务状态",
        {"type": "object", "required": ["task_id"],
         "properties": {"task_id": {"type": "string"}}}),
    "pause_task": (pause_task, "暂停任务",
        {"type": "object", "required": ["task_id"],
         "properties": {"task_id": {"type": "string"}}}),
    "resume_task": (resume_task, "恢复任务",
        {"type": "object", "required": ["task_id"],
         "properties": {"task_id": {"type": "string"}}}),
    "cancel_task": (cancel_task, "取消任务",
        {"type": "object", "required": ["task_id"],
         "properties": {"task_id": {"type": "string"}}}),
    "get_samples": (get_samples, "获取任务样本（来源见 source 字段）",
        {"type": "object", "required": ["task_id"],
         "properties": {"task_id": {"type": "string"},
                        "limit": {"type": "integer", "default": 100}}}),
    "analyze_reliability": (analyze_reliability, "信度分析 alpha/omega/CITC（本地计算）",
        {"type": "object", "required": ["rows", "question_ids"],
         "properties": {"rows": {"type": "array"},
                        "question_ids": {"type": "array", "items": {"type": "string"}},
                        "reverse_ids": {"type": "array", "items": {"type": "string"}},
                        "scale_min": {"type": "number"}, "scale_max": {"type": "number"},
                        "dimensions": {"type": "array"}}}),
    "analyze_factor": (analyze_factor, "KMO/Bartlett/EFA 因子分析（本地计算）",
        {"type": "object", "required": ["rows", "question_ids"],
         "properties": {"rows": {"type": "array"},
                        "question_ids": {"type": "array", "items": {"type": "string"}},
                        "n_factors": {"type": "integer"}}}),
    "generate_report": (generate_report, "生成自包含 HTML 分析报告",
        {"type": "object", "required": ["analysis"],
         "properties": {"analysis": _OBJ, "survey": _OBJ,
                        "output_path": {"type": "string"}}}),
    "export_results": (export_results, "导出 csv/xlsx/json/html（过滤敏感字段）",
        {"type": "object", "required": ["rows"],
         "properties": {"rows": {"type": "array"}, "survey": _OBJ,
                        "analysis": _OBJ,
                        "formats": {"type": "array", "items": {"type": "string"}},
                        "out_dir": {"type": "string"}, "task": _OBJ}}),
}
OUTPUT_SCHEMA = {"type": "object",
                 "properties": {"ok": {"type": "boolean"},
                                "error": {"type": "string"}},
                 "description": "ok=true 时含工具结果字段；ok=false 时含 error 说明"}


def dispatch(name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    """按名调用工具，统一错误处理（供降级层与测试使用）。"""
    entry = TOOLS.get(name)
    if entry is None:
        return {"ok": False, "error": f"未知工具：{name}"}
    fn = entry[0]
    try:
        return _clean(fn(**(arguments or {})))
    except TypeError as exc:
        return {"ok": False, "error": f"参数错误：{exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# --------------------------------------------------------------------------- #
# 官方 SDK 路径
# --------------------------------------------------------------------------- #
def _build_sdk_server() -> Any | None:
    try:
        from mcp.server.mcpserver import MCPServer as ServerClass  # mcp v2
    except Exception:
        try:
            from mcp.server.fastmcp import FastMCP as ServerClass  # mcp v1
        except Exception:
            return None
    server = ServerClass(
        "surveyflow",
        instructions="SurveyFlow AI：LLM 问卷模拟/统计。合成数据明确标识，"
                     "统计由确定性公式计算，绝不回显 API Key。",
    )
    for name, (fn, description, _schema) in TOOLS.items():
        server.tool(name=name, description=description)(fn)
    return server


# --------------------------------------------------------------------------- #
# 降级：JSON-RPC over stdio 最小 MCP 兼容层
# --------------------------------------------------------------------------- #
def _run_jsonrpc_stdio() -> int:
    print("mcp SDK 不可用，使用内置 JSON-RPC stdio 兼容层", file=sys.stderr)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = msg.get("method", "")
        msg_id = msg.get("id")
        if msg_id is None:  # notification
            continue
        if method == "initialize":
            result: Any = {
                "protocolVersion": (msg.get("params") or {}).get(
                    "protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "surveyflow", "version": "0.1.0"},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [
                {"name": name, "description": desc,
                 "inputSchema": schema, "outputSchema": OUTPUT_SCHEMA}
                for name, (_fn, desc, schema) in TOOLS.items()
            ]}
        elif method == "tools/call":
            params = msg.get("params") or {}
            output = dispatch(params.get("name", ""), params.get("arguments"))
            result = {
                "content": [{"type": "text",
                             "text": json.dumps(output, ensure_ascii=False)}],
                "structuredContent": output,
                "isError": not output.get("ok", False),
            }
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": msg_id,
                              "error": {"code": -32601,
                                        "message": f"未知方法 {method}"}}),
                  flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result},
                         ensure_ascii=False), flush=True)
    return 0


def main() -> int:
    server = _build_sdk_server()
    if server is None:
        return _run_jsonrpc_stdio()
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
