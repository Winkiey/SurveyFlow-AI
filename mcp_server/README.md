# SurveyFlow AI MCP Server

stdio 传输的 MCP server，暴露问卷解析、校验、成本估算、任务管理、信度/因子分析、报告与导出工具。

- 优先使用官方 `mcp` SDK（v2 `MCPServer` / v1 `FastMCP` 均兼容）；SDK 不可用时自动降级为内置 JSON-RPC over stdio 最小兼容层（`initialize` / `ping` / `tools/list` / `tools/call`），启动日志会注明。
- 能离线做的工具（parse / validate / analyze / export / report）直接调用本地 `surveyflow` 模块；任务类工具调用本地 API（默认 `http://127.0.0.1:8000/api/v1`，环境变量 `SURVEYFLOW_API_BASE` 可配），后端未启动时返回明确 `error`，不崩溃。
- 合成数据明确标识（样本 `source` 字段、导出文件来源说明）；绝不回显 API Key；统计数值由确定性公式计算。
- 每个工具返回 JSON 对象：`ok: true` 时含结果字段，`ok: false` 时含 `error` 说明。输入 schema 见 `server.py` 的 `TOOLS` 注册表。

## 工具清单

`list_models`、`test_model_connection`、`parse_survey`、`get_survey_schema`、`validate_survey`、`parse_requirements`、`validate_config`、`estimate_cost`、`create_simulation_task`、`start_task`、`get_task_status`、`pause_task`、`resume_task`、`cancel_task`、`get_samples`、`analyze_reliability`、`analyze_factor`、`generate_report`、`export_results`

## 启动

```bash
pip install mcp   # 可选；不装则用内置 JSON-RPC 兼容层
python -m mcp_server.server
# 或经 CLI：
python -m cli mcp
```

## Codex 配置示例（~/.codex/config.toml）

```toml
[mcp_servers.surveyflow]
command = "python"
args = ["-m", "mcp_server.server"]
cwd = "/path/to/SurveyFlow-AI"
env = { SURVEYFLOW_API_BASE = "http://127.0.0.1:8000/api/v1" }
```

## Claude Code 配置示例（.mcp.json）

```json
{
  "mcpServers": {
    "surveyflow": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/path/to/SurveyFlow-AI",
      "env": { "SURVEYFLOW_API_BASE": "http://127.0.0.1:8000/api/v1" }
    }
  }
}
```

> 注意：`cwd` 需指向仓库根目录，保证 `surveyflow` / `cli` / `mcp_server` 包可导入；如使用虚拟环境，`command` 改为该 venv 的 python 路径。
