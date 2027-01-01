# 架构（ARCHITECTURE）

十层架构见 PROJECT_SPEC §5。依赖自上而下，CLI/MCP/REST 共用应用服务层。

```mermaid
flowchart TD
  FE[React 前端] --> API[FastAPI /api/v1]
  CLI[CLI] --> SVC[应用服务 / Agent 工作流]
  MCP[MCP Server] --> SVC
  API --> SVC
  SVC --> CORE[领域核心: Schema/规则/校验/状态机]
  SVC --> PARSE[解析引擎] --> ADP[Adapters]
  SVC --> LLM[LLM Providers] --> EXT[外部模型 API / Ollama / Mock]
  SVC --> SCHED[调度与校验]
  SVC --> STATS[统计与导出]
  SVC --> DB[(SQLite / 文件卷)]
```

关键决策：统一 Survey Schema 为唯一事实源；结构化输出分级降级+Pydantic 校验；任务状态机与工件快照；统计只读原始合成数据。详见 DECISIONS.md。
