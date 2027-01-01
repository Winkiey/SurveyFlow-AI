# SurveyFlow AI 项目规格（PROJECT_SPEC）

> 版本：v0.1（2027-01-01）。本文件是开发的唯一规格依据；与代码冲突时先改规格再改代码。调研依据见 `docs/RESEARCH.md`，未验证项标 `UNVERIFIED`。

## 1. 项目定位与角色

SurveyFlow AI 是独立开源（MIT）的 LLM 问卷模拟、授权自动化测试与统计分析平台：导入问卷 → 解析确认 → 配置模型 → 自然语言规则转结构化配置 → 批量生成**合成测试样本** → 校验 → 统计分析 → 导出 → 历史任务。Web UI、CLI、MCP 共用同一核心。

角色：

| 角色 | 诉求 |
|---|---|
| 研究者/学生 | 预测试问卷结构、量表维度与统计流程，正式发放前发现题项/跳题/编码问题 |
| 问卷设计者 | 用合成样本演练回收数据形状与分析管线 |
| 开发者/Agent | 经 CLI/MCP 把解析、生成、统计嵌入自动化流水线 |
| 维护者 | 可部署、可测试、可审计，边界清晰 |

非目标：不做真实受访者招募与发放平台；不替代真实调研；不向未授权问卷灌水。

## 2. 核心需求

1. 导入：授权问卷星预览/填写页、HTML、JSON、Excel、CSV、纯文本、手动建题。
2. 解析确认：统一 Survey Schema，用户可编辑题型/选项/维度/反向计分/跳题后确认。
3. 模型：OpenAI / DeepSeek / Anthropic / Gemini / Qwen / Ollama / OpenRouter / 自定义 OpenAI-compatible，用户自带 Key（BYOK）；无 Key 时 Mock Provider 全流程可跑。
4. 规则：自然语言要求转结构化配置（人群画像、分布倾向、样本量、随机种子等），转换结果可预览可改。
5. 生成：批量合成样本，客观题与主观题分工（可同模型或分模型），逐样本上下文隔离。
6. 校验：题型/选项/范围/必填/跳题一致性校验，失败样本记录原因，不静默丢弃不造假。
7. 统计：描述统计、Cronbach Alpha、McDonald Omega、CITC、KMO、Bartlett、相关矩阵、EFA。
8. 导出：Excel（11 sheet）/ CSV / JSON / HTML 报告。
9. 历史：任务、配置快照、日志、结果可回溯可复跑（同种子同配置）。

## 3. 硬边界（不可逾越）

- 合成数据在 UI、导出、报告、文件名中明确标识（`synthetic` / 合成测试样本），不得冒充真实受访者。
- 不向未授权的正式问卷批量提交；授权测试提交默认关闭，须用户显式开启 + 授权声明 + dry-run 预览。
- 不为满足信效度而篡改、筛选、重抽数据；统计结果如实报告，含不达标情形。
- 不绕过验证码、登录墙、反滥用/限流机制；遇之立即停止并报告。
- API Key 不入仓库、日志、导出文件、浏览器 localStorage；仅经环境变量或后端加密存储（见 §20），前端只见掩码。
- 无真实 Key 验证过的供应商能力标 `UNVERIFIED`，不得宣称已支持。

## 4. 调研结论摘要

见 `docs/RESEARCH.md`：解析优先结构化数据；结构化输出分级降级；问卷星官方 API 仅旗舰版且细节未验证；不复用 GPL/AGPL 代码；MCP 官方 Python SDK；依赖版本以 lockfile 实测为准。

## 5. 架构十层

| 层 | 职责 | 禁止 |
|---|---|---|
| 1 表现层 | React 页面、组件、状态、图表 | 直连 LLM/数据库 |
| 2 API 层 | FastAPI 路由、鉴权占位、请求/响应模型、SSE 进度 | 写业务规则 |
| 3 应用服务层 | Agent 工作流编排、用例服务（导入/生成/统计/导出） | 依赖具体 Provider 实现 |
| 4 领域核心层 | Survey Schema、规则模型、校验规则、任务状态机 | I/O、网络 |
| 5 解析引擎层 | 题型识别、选项/矩阵/跳题抽取、置信度与待确认标记 | 自动确认低置信结果 |
| 6 Adapter 层 | 问卷星/HTML/JSON/Excel/CSV/文本/手动导入适配 | 绕过授权与验证码 |
| 7 LLM Provider 层 | 各供应商客户端、结构化输出降级、重试/限流、用量记录 | 记录 Key 与完整敏感 prompt 到日志 |
| 8 调度与校验层 | 批量调度、并发控制、断点续跑、样本校验 | 为指标筛选样本 |
| 9 统计与导出层 | 统计计算、Excel/CSV/JSON/HTML 生成 | 修改原始合成数据 |
| 10 基础设施层 | SQLite/SQLAlchemy、文件存储、配置、日志、Docker | 明文存 Key |

依赖方向自上而下；CLI 与 MCP 只调用应用服务层。

## 6. 技术栈

Python 3.12+、FastAPI、Pydantic v2、SQLAlchemy 2、SQLite（可迁移 PostgreSQL）；React + TypeScript + Vite + Tailwind CSS；Playwright（授权页面只读解析/测试提交）；pandas / numpy / scipy / pingouin / statsmodels / factor_analyzer / openpyxl；Docker + docker-compose；pytest / Vitest / GitHub Actions。包管理规范：uv（Python）+ pnpm（前端）；当前环境二者不在 PATH，本地以 pip venv + npm 替代并标注未验证，文件仍按 uv/pnpm 规范写。

## 7. 目录结构

```
SurveyFlow-AI/
├── PROJECT_SPEC.md  README.md  README_CN.md  AGENTS.md  LICENSE
├── docker-compose.yml  .env.example
├── docs/            # PRD/架构/调研/决策/进度/API/数据库/LLM/统计/开发/部署
├── surveyflow/      # 领域核心+解析+统计+导出（纯 Python 包）
├── backend/         # FastAPI 应用
├── frontend/        # React+TS+Vite
├── cli/             # CLI 入口（共用核心）
├── mcp_server/      # MCP Server（共用核心）
├── configs/  examples/  fixtures/  scripts/  tests/
└── .github/         # CI 与模板
```

## 8. 解析引擎与全题型

题型枚举（英文）：`single_choice`、`multiple_choice`、`likert`、`matrix_single`、`matrix_multiple`、`ranking`、`numeric`、`text`、`textarea`、`date`、`time`、`dropdown`、`cascader`、`file_upload`（仅识别、生成占位说明）、`section_header`、`description`、`unknown`（待人工确认）。

Question 字段：`id, source_id, index, type, title, required, options[{id,text,value}], rows, columns, scale_min, scale_max, dimension_ids, reverse_scored, visibility_conditions, skip_logic, metadata`。Survey 字段：`id, title, description, sections, questions[]`。示例见 `examples/demo_survey.json`。

解析要求：识别必填、选项值、矩阵行列、量表范围、维度归属（可后配）、反向题标记（可后配）、显示条件与跳题逻辑；每题带解析置信度与来源定位，低置信/unknown 必须人工确认；解析失败给出可定位错误，不产出半成品冒充成功。

## 9. Adapter

统一接口 `parse(source) -> SurveyDraft` + `capabilities()`。实现：WjxAdapter（授权预览页 HTML/Playwright 只读；官方 API 可选、旗舰版凭证、UNVERIFIED）、HtmlAdapter、JsonAdapter、ExcelAdapter、CsvAdapter、TextAdapter（编号题干+选项行启发式，低置信标记）、ManualAdapter。新增 Adapter 不得改领域核心。

## 10. LLM 管理

Provider 枚举：`openai, deepseek, anthropic, gemini, qwen, ollama, openrouter, openai_compatible, mock`。配置项：provider、model、base_url、api_key（引用环境变量名或后端加密存储）、temperature、max_tokens、timeout、max_retries、并发、extra_headers/extra_body。能力标记：strict_schema / json_mode / tool_call / reasoning 回传。连接测试只发最小请求并报告状态，不回显 Key。客观题模型与主观题模型可分别配置。

### 10.1 配置示例

见 `configs/example.yaml`（无真实密钥，Key 用 `${ENV_VAR}` 引用）。

## 11. 自然语言规则

输入自然语言（如「300 份，大二学生为主，满意度整体偏高但保留差异」）→ LLM 转结构化 `GenerationConfig`（样本量、人群画像分布、维度倾向、随机性、种子、主观题风格/长度、排除条件）→ 用户预览编辑确认 → 才可运行。转换失败或含越界要求（如「保证 Alpha>0.9」「冒充真实数据」）必须拒绝并说明；规则不得包含篡改统计结果的指令。

## 12. Agent 工作流

状态机：`draft → parsed → confirmed → configured → running → validating → analyzing → exported / failed / cancelled`。每步产出可检查工件（解析草稿、结构化配置、样本、校验报告、统计报告）；失败可从最近成功步重试；全程事件日志（不含 Key）。

## 13. Prompt 设计

系统提示固定声明合成测试用途与标识；逐样本独立上下文；客观题只输出选项 id/值（结构化），主观题输出文本且与该样本客观答案自洽；禁止模型自称真人经历冒充真实受访者（persona 为虚构画像须标识）；Prompt 模板版本化并随任务快照保存（脱敏）。

## 14. 批量调度

并发上限、速率限制、指数退避重试、超时、取消、断点续跑、进度事件（SSE）；每样本记录 provider/model/耗时/token 用量（如供应商返回）/校验结果；失败样本保留错误原因，可单独重跑失败项。默认并发保守，避免触发供应商限流。

## 15. 统计分析

描述统计（n/均值/标准差/中位数/四分位/频数）、Alpha（含 95% CI）、Omega（标准化载荷法）、CITC、KMO（总体+逐题 MSA）、Bartlett、Pearson/Spearman 相关、EFA（提取/旋转/因子数可配，载荷与方差解释）。前置检查：反向计分、零方差、缺失处理策略明示、样本量与题项比警告、矩阵奇异报错。判读阈值只作报告注释，不触发改数据。方法细节见 `docs/STATISTICS.md`。

## 16. 前端规范与 9 类页面

规范：TypeScript 严格模式、组件分层、API 客户端统一封装、表单校验、加载/空/错误三态、合成标识常驻、Key 输入只写不回显（掩码）、无障碍（label/键盘/对比度）、响应式。9 类页面：

1. 仪表盘（任务概览、快捷入口）
2. 问卷导入（多来源、授权声明）
3. 问卷确认/编辑（题型/选项/维度/跳题编辑，低置信高亮）
4. 模型配置（Provider、连接测试、客观/主观分工）
5. 规则配置（自然语言 + 结构化预览编辑）
6. 任务运行/监控（进度、日志、取消/续跑）
7. 结果与统计（样本表、统计卡片与图表）
8. 导出中心（格式选择、合成标识说明）
9. 历史任务（列表、快照、复跑、删除）

## 17. 数据库表

`surveys, questions, dimensions, provider_configs（Key 加密/引用）, generation_configs, jobs, samples, sample_answers, validation_reports, statistics_reports, exports, audit_logs`。细节见 `docs/DATABASE.md`。SQLite 默认，连接串可配。

## 18. REST API

前缀 `/api/v1`：surveys 导入/确认/CRUD、providers 配置/测试、configs 自然语言转换、jobs 创建/运行/取消/进度（SSE）、samples 查询、statistics 计算/查询、exports 生成/下载、health。统一错误结构与分页。细节见 `docs/API.md`。

## 19. CLI + MCP

CLI 命令（规划）：`surveyflow import|confirm|config|run|validate|stats|export|jobs|serve`，支持 `--config configs/example.yaml`、JSON 输出、退出码规范。MCP tools（规划）：`import_survey, get_survey, create_generation_config, run_job, get_job_status, get_statistics, export_results, list_jobs`，stdio 传输、日志走 stderr。两者共用应用服务层；细节见 `docs/API.md` 与 `docs/LLM.md`。

## 20. 导出 11 sheet（Excel）

1. 说明_README（合成标识、生成配置摘要、版本）
2. 原始合成数据（文本答案）
3. 编码数据（数值编码）
4. 题项字典
5. 描述统计
6. 信度_Alpha_Omega
7. CITC
8. KMO_Bartlett
9. 相关矩阵
10. EFA载荷
11. 任务日志与配置（脱敏，不含 Key）

CSV 导出编码数据+字典两个文件（或 zip）；JSON 导出全量结构；HTML 为可离线打开的统计报告，含合成水印。

## 21. 安全

Key：环境变量优先；入库必须加密（密钥来自环境变量）且永不回显；日志/导出/前端 localStorage 禁存 Key；SSRF 防护（导入 URL 校验、内网地址拦截策略）；文件上传类型/大小限制与解析沙箱意识；XSS 转义（问卷文本视为不可信）；依赖漏洞扫描进 CI；授权提交的审计日志。见 `SECURITY.md`。

## 22. 性能

解析大问卷（500 题）秒级；生成以供应商延迟为主，本地调度开销可忽略；统计 10 万行内可接受（pandas 向量化）；前端列表虚拟滚动/分页；导出流式写文件。指标为目标值，实测后回填 `UNVERIFIED`。

## 23. 测试

pytest（领域/解析/统计对拍/Provider Mock/API）、Vitest（组件/工具）、Playwright E2E（导入→确认→Mock 生成→统计→导出主流程）、fixtures 含各题型与跳题样本；统计用已知数据集对拍参考值；无 Key 时全部测试可离线跑（Mock Provider）。覆盖率目标核心包 ≥80%（目标值，未验证）。

## 24. 部署

Docker Compose：frontend 3000、backend 8000、数据卷持久化 SQLite 与导出文件、healthcheck。本地开发：uv + pnpm 规范命令，pip venv + npm 替代路径写明。见 `docs/DEPLOYMENT.md`、`docs/DEVELOPMENT.md`。当前环境 Docker 不可用，部署未验证。

## 25. GitHub 规范

仓库先 Private，验收后经项目所有者明确确认才转 Public。分支：main 受保护、feature/*、fix/*；Conventional Commits；PR 模板与 Issue 模板；CI 必过（lint/type/test/build/docker/安全检查）；CHANGELOG 按 Keep a Changelog；语义化版本。

## 26. AGENTS.md 要求

根目录 `AGENTS.md` 须覆盖：定位/原则/栈/目录/核心逻辑/模块职责/环境/命令/编码/前端/API/数据库/安全/测试/Git/如何加题型·Adapter·Provider·统计方法/已知限制/恢复方式。Agent 动手前必读，进度以 `docs/PROGRESS.md` 为准。

## 27. Phase 0–11 路线

| Phase | 内容 | 出口标准 |
|---|---|---|
| 0 | 调研与规格 | RESEARCH/PROJECT_SPEC 完成 |
| 1 | 领域核心与解析引擎 | Schema+题型+校验单测过 |
| 2 | 导入 Adapter | JSON/HTML/Excel/CSV/文本/手动可用，问卷星授权解析 |
| 3 | LLM Provider 与结构化输出 | Mock 全流程 + 至少一真实 Provider 实测（无 Key 则 UNVERIFIED） |
| 4 | 自然语言规则与 Agent 工作流 | 规则转换可预览确认、越界拒绝 |
| 5 | 批量调度与校验 | 并发/重试/续跑/校验报告 |
| 6 | 统计分析 | Alpha/Omega/CITC/KMO/Bartlett/相关/EFA 对拍过 |
| 7 | 导出 | Excel 11 sheet + CSV/JSON/HTML |
| 8 | 后端 API 与数据库 | REST+SSE+持久化 |
| 9 | 前端 9 类页面 | 主流程 E2E 过 |
| 10 | CLI + MCP | 与 Web 同结果 |
| 11 | Docker/CI/发布验收 | Compose 起服务、CI 绿、验收 A–J 逐项实测 |

Muse Space 轻量版在 Phase 11 验收之后再做，不提前。

## 28. 验收 A–J（逐项）

- A 导入解析：各来源导入、 全题型识别、跳题/矩阵/反向题正确、低置信须确认。
- B 模型配置：多 Provider 配置、连接测试、Key 不回显、Mock 无 Key 可跑。
- C 自然语言规则：转换准确可编辑、越界要求拒绝。
- D 合成生成：批量生成、客观/主观分工、逐样本隔离、进度/取消/续跑。
- E 校验与边界：校验报告完整、合成标识贯穿、未授权不提交、遇验证码停止、不筛选改数据。
- F 统计：描述/Alpha/Omega/CITC/KMO/Bartlett/相关/EFA 与参考值对拍、异常情形明示。
- G 导出：Excel 11 sheet、CSV/JSON/HTML 内容正确且脱敏。
- H 前端：9 类页面可用、主流程 E2E、三态与无障碍基本达标。
- I CLI/MCP：命令与 tools 可用、与 Web 结果一致、退出码/错误规范。
- J 安全与部署：Key 不入仓库/日志/导出/localStorage、Docker Compose 可起、CI 全绿、依赖扫描无高危未处理。

每项验收须附实测证据（命令输出/截图/报告），无证据标 `UNVERIFIED`。

## 29. Muse Space（最后）

独立 GitHub 项目验收通过后，再评估 Muse Space 轻量版（只读演示/Mock 数据），不与主项目耦合，不提前开发。

## 30. 自主执行要求

接活干完交成品；先干完再汇报；没实测不说已完成；问题不敷衍（修掉或摆出选项）；进度与已知问题实时写入 `docs/PROGRESS.md`、`docs/KNOWN_ISSUES.md`；不擅自转 Public、不擅自提交未授权问卷、不擅自花钱调用付费 API（无 Key/未授权时用 Mock）。
