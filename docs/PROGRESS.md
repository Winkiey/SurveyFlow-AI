# 进度（PROGRESS）

> 更新：2027-01-01（北京时间）。状态如实填写；无实测证据不标 PASS。
> 环境：Python 3.12.3 / Node v24.22.1 / npm 10.9.4 / git 2.43；`uv`、`pnpm`、`docker` 不在 PATH，
> 本地用 pip venv + npm 验证，uv/pnpm/Docker 文件已按规范写但标 UNVERIFIED。

## Phase 0–11 状态表（按 PROJECT_SPEC §27）

| Phase | 内容 | 状态 | 证据 |
|---|---|---|---|
| 0 | 技术调研及需求分析 | 已完成 | docs/RESEARCH.md（8 次检索、来源 URL、未验证项）、PRD/ARCHITECTURE/DECISIONS |
| 1 | 工程初始化 | 已完成（本地 git；GitHub 远程未建，待所有者授权） | Monorepo 目录、pyproject、frontend 脚手架、AGENTS.md |
| 2 | 问卷引擎 | 已完成 | surveyflow/schemas（20 题型）、parsers（JSON/Excel/CSV/文本/HTML）、adapters；pytest 覆盖 |
| 3 | LLM 引擎 | 已完成（真实供应商 UNVERIFIED） | Mock + OpenAI-compatible Provider、8 供应商预设、结构化输出、usage/cost、7 个 Prompt 模板 |
| 4 | 工作流引擎 | 已完成 | 自然语言规则解析、校验、批量异步/暂停/恢复/取消/断点、预算 |
| 5 | 后端系统 | 已完成 | FastAPI /api/v1 全端点 + SSE、SQLite/SQLAlchemy 11 表 |
| 6 | Web 前端 | 已完成（联调通过） | 9 类页面、六步向导、深浅色、中文默认；build/tsc/vitest 通过；截图 docs/assets/ |
| 7 | 统计分析 | 已完成 | 描述/Alpha/标准化 Alpha/Omega/CITC/删题 Alpha/KMO/Bartlett/相关/EFA；与 pingouin/factor_analyzer 对拍；11 sheet Excel 导出 |
| 8 | 问卷平台适配 | 部分完成 | WJX 仅授权预览页 HTML 解析（真实平台 UNVERIFIED）；本地授权测试页 + Playwright 填写实测通过 |
| 9 | 智能体调用 | 已完成 | CLI 全命令实测；MCP 19 工具 stdio 握手/tools/list/call 实测 |
| 10 | 工程化 | 部分完成 | pytest 全量通过（见下）、ruff 全过、前端 build/tsc/vitest 通过、Playwright 截图；Key 加密/Alembic/万条压测已落地（2027-01-01 补强）；Docker/CI 未实际运行（无 Docker） |
| 11 | 最终 GitHub 项目交付 | 进行中 | 本地验收 A/C/D/E/F/H/I/J 实测（见下）；GitHub 仓库未创建（待授权）、未转 Public |
| - | Muse Space 轻量版 | 未开始（主项目验收后） | - |

## 验收 A–J 表（按 PROJECT_SPEC §28）

| 项 | 场景 | 状态 | 证据 |
|---|---|---|---|
| A | 无 Key、Mock + 示例问卷生成 100 条 → 统计 → 下载 Excel | **PASS** | `scripts/acceptance_check.py` 实测：completed 100/100、alpha=0.525（3 题量表）、Excel 11 sheet、25957 bytes |
| B | 真实模型 Key 连接并实际调用 | **UNVERIFIED** | 无真实 Key；OpenAI-compatible 代码与错误分类已实现，未实测 |
| C | 导入问卷 + 自然语言要求 → 可编辑结构化配置 | **PASS** | acceptance_check C：500 条/中文/主观≤100 字/导出 xlsx+json 正确解析 |
| D | 上传已有 Excel → 量表/反向计分/信度/相关/报告导出 | **PASS** | acceptance_check D：60 行 Excel 导入、反向计分后 alpha=0.982、相关矩阵返回 |
| E | 1000 条任务中途停止应用、重启恢复不重复 | **PASS** | 暂停于 10/1000 → 杀后端 → 重启状态 paused 10/1000 → resume → completed 1000/1000，样本 ID 1000 个全唯一 |
| F | 外部 Agent 经 CLI 或 MCP 调用核心工作流 | **PASS** | CLI parse/validate/estimate/simulate(300 条→四格式导出)/task list 实测；MCP stdio 19 工具握手与调用实测（pytest） |
| G | Docker Compose 干净环境部署 | **UNVERIFIED** | 本机无 Docker；compose/Dockerfile 已写，未构建运行 |
| H | 浏览器自动化在本地授权测试问卷完成解析/填写/逻辑检查 | **PASS**（本地） | Playwright 打开 /test-survey 填写并提交，返回 source=synthetic 记录；截图 docs/assets/test-survey-filled.png。第三方平台未测、不提交 |
| I | 前端主要按钮真实功能、无占位页 | **PASS**（主要路径） | 9 页面真实接 API；工作台显示真实任务数据（截图）。英文 i18n 全覆盖（357 key，en 截图 docs/assets/dashboard-en.png、wizard-en.png） |
| J | 统计固定样本对照验证 | **PASS** | alpha 与手算误差 <1e-9、与 pingouin 0.7.0 对拍 <1e-6；KMO/Bartlett 与 factor_analyzer 对拍；完全相关 alpha=1、正交 alpha=0 |

## 测试与构建证据（2027-01-01 实测）

- Python：`.venv/bin/python -m pytest -q` → **45 passed**；ruff check → All checks passed
- 前端：`npm run build` 通过；`npx tsc --noEmit` 通过；`npm run test` 2 文件 6 测试通过
- 联调：后端 127.0.0.1:8000 + 前端 Vite 127.0.0.1:3000（proxy /api），工作台显示后端已连接与真实任务
- 截图：docs/assets/dashboard.png、wizard.png、models.png、analysis.png、history.png、test-survey.png、test-survey-filled.png

## 未完成 / 未验证清单

- 真实 LLM 供应商无 Key 未实测（B）
- Docker Compose / 镜像构建、GitHub Actions、uv sync、pnpm install 未实际运行（G；环境缺失）
- 问卷星真实平台能力未验证：官方 API 仅旗舰版（调研结论），预览页 DOM 稳定性未测；不向第三方提交
- Omega 为单因子主成分载荷近似、EFA 为 PCA+varimax，非 CFA/ML，已注明
- PostgreSQL 迁移路径未验证（无 PG 环境，UNVERIFIED）
- >10 万条导出未压测（流式导出内存有界设计，UNVERIFIED）
- GitHub 远程仓库未创建/未推送（待所有者授权，开发期 Private）；Muse Space 未开始

## 补强轮（2027-01-01，老大选定：Key 加密 / Alembic / 万条压测）

- **API Key 加密存储**：Fernet（cryptography），密文 `enc:v1:` 前缀；主密钥
  `SURVEYFLOW_MASTER_KEY` > `SURVEYFLOW_MASTER_KEY_FILE` > 数据目录 `.master_key`
  （自动生成、0600、git-ignore）；旧明文启动自动迁移；错误/缺失主密钥返回明确
  `master_key_error`。测试 `tests/unit/test_secret_storage.py` 6 项。
- **Alembic 迁移**：`alembic.ini` + `backend/migrations/`，首迁移 `0001_initial`
  覆盖 11 表；启动自动 upgrade head，旧 create_all 库自动 stamp 保数据；
  CLI `surveyflow migrate`。实测空库 upgrade、downgrade/upgrade 往返、旧库 stamp
  （`tests/unit/test_migrations.py` 3 项 + 命令行往返）。PostgreSQL UNVERIFIED。
- **万条压测**（Mock，`scripts/perf_benchmark.py`，详见 docs/PERFORMANCE.md）：
  10/100/1000/10000 条失败率 0；优化（批量落库 200 条/事务 + SQLite WAL +
  样本不驻留内存）后 10000 条运行 57.069s → 16.217s（617 条/秒），
  traced 峰值内存 199.2MB → 132.1MB，XLSX 导出 14.35s、CSV 3.21s。
- 验收 B（真实模型）/ G（Docker）仍 **UNVERIFIED**，未变。

## 补强轮二（2027-01-01，老大选定：流式导出 / 英文 i18n）

- **流式导出（KI-007 关闭）**：XLSX 改 xlsxwriter constant_memory 逐行落盘，
  11 sheet/表头样式/冻结/筛选/公式注入防护/合成标识/密钥过滤保留；CSV/JSON
  分批流式，任务样本 DB yield_per(500) 分批迭代。万条直测 XLSX 11.78s→5.19s、
  峰值内存 100.1MB→3.5MB；API 端到端 XLSX 14.35s→12.59s（tracemalloc 口径，
  关 tracemalloc 3.58s）、全程 traced 峰值 132.1MB→62.7MB。详见 PERFORMANCE.md。
  取舍：迭代器列发现 peek 前 200 行、单元格 >32767 字符截断等已记录。
- **英文 i18n 全覆盖**：357 key 双语（zh-CN 默认），9 页面/向导/错误提示全接入，
  语言偏好 localStorage 持久化（仅 lang/theme/collapsed）；en 字典无中文、源码
  硬编码中文排查零残留（问卷内容除外）；vitest 15 例含 key 一致性/缺失检测/
  真实点击切换。en 模式实机截图 docs/assets/dashboard-en.png、wizard-en.png 核看无溢出。
- 测试：pytest 64 passed、ruff 全过、前端 build/tsc/vitest 15 passed。
- 验收 B（真实模型）/ G（Docker）仍 **UNVERIFIED**，未变。

## 单端口生产部署准备（2027-01-01，老大改定：Altare 固定网址，取消 Pages 演示站）

- **单端口托管**：`SURVEYFLOW_SERVE_FRONTEND=1` 时 FastAPI 直接托管
  `frontend/dist` + SPA fallback（非 /api 路径返回 index.html，未知 API 路径
  仍 JSON 404，路径穿越防护）；一个 uvicorn 进程跑完整版。本地开发默认关，
  Vite :3000 行为不变。前端生产构建 base='/'、API 同源 /api/v1、演示默认关
  （VITE_PAGES_DEMO 开关保留但默认关，无 pages.yml、无 Pages 链接）。
- **访问口令门禁**：`SURVEYFLOW_ACCESS_PASSWORD` 设置后 /api/v1/*（health 与
  auth 端点除外）需 header `x-access-password` 或登录 cookie（HMAC token，
  httponly）；前端口令弹窗（中英 i18n）；未设置本地行为不变；口令不入日志/导出。
- **部署脚本** `scripts/deploy_altare.sh`：幂等可重跑——clone/pull 公开仓库→
  首次生成随机口令写 .env（600，输出一次）→venv+pip→npm build→systemd
  （可用时，含开机自启）或 nohup+pidfile 启动 uvicorn :31199→健康检查；
  Altare 重启后重跑脚本恢复（数据/.env/主密钥保留）。
- **实测**：本地单进程 uvicorn :31199，curl / 返回前端、/analysis 深链 200、
  /api/v1/health ok、无口令 401、登录后 Mock 任务 20/20 完成；Playwright
  截图口令门与登录后工作台（docs/assets/single-port-gate.png、single-port.png）；
  pytest 67 passed（新增门禁/托管 3 例）、vitest 15 passed、ruff 全过。
- 待办：仓库转 Public、Altare 上实际执行部署脚本（游戏停服让端口）由父 agent
  与老大确认后进行；验收 B/G 仍 UNVERIFIED。

## 2027-01-01 晚：GitHub Public + CI 全绿 + Altare 云端部署
- 仓库 Winkiey/SurveyFlow-AI 经所有者同意转 Public；ci.yml 经网页编辑器补入（App 无 workflows 权限）。
- CI 前两次 docker job 失败：frontend Dockerfile 构建上下文路径错误、backend Dockerfile 缺 README/cli/mcp_server 拷贝；两处修复后 CI 全绿（commit e7f16df），Docker 镜像构建在 GitHub Actions 实测通过；compose up 运行仍未实测。
- 完整版部署 Altare minkie-test（游戏进程已停、文件保留）：单端口 31199、访问口令门禁、公网 https://minkie-game.go.altare.global/index.html（根路径被 Altare 前置层拦截，须带 /index.html）；health ok、无口令 401 实测。无 systemd，实例重启后需重跑 scripts/deploy_altare.sh。

## 2027-01-01 夜：问卷星链接导入 500 修复
- 根因：import-url 抓取/解析/保存任一异常未捕获（httpx 连接错误等）直接裸 500；且 WJX 页面结构解析有重复题（fieldset 包裹容器）、“其他”文本框污染题型、div.label 选项文本丢失、页面 chrome 输入成假题。
- 修复：抓取带浏览器 UA/Accept-Language；失败全转结构化 ApiError（502 fetch_failed 带原因、422 parse_failed、500 save_failed）；parse_html 只取最内层容器、按题号去重保留选项全者、忽略 OtherText 陪衬框与无名 chrome 输入、div.label 选项文本、带锚点的 1-5/1-7 数字选项识别为 likert。
- 实测：真实问卷链接本地抓取 200，解析 25 题（single_choice 17、likert 6、multiple_choice 2），选项文本完整；新增脱敏结构 fixture 回归测试 4 例（解析去重/题型、成功带 UA、抓取失败 502、无题目 422）。仅解析公开页面，不提交。

## 2027-01-02：向导「选择已有问卷」入口
- 新建任务向导第一步新增「选择已有问卷」页签并默认优先展示：listSurveys 列出标题/题数/来源/创建时间，点选经 getSurvey 加载完整问卷进入结构确认；空列表提示先导入，加载/错误态齐全；演示模式走 demo 数据。
- normalizeSurvey 补保留列表接口的 question_count 与 source（原先丢失，问卷管理页题数亦受益）；中英 i18n 新增 6 key。
- 测试：vitest 17 passed（新增 Wizard.test.tsx 2 例：选已有问卷进确认步、空列表提示），前端 build/tsc 通过，pytest 71 passed。本地单端口实测截图 docs/assets/wizard-existing-survey.png（25 题问卷可选、点选进结构确认）。

## 2027-01-02：统计分析修复 + Token 用量可见（老大实测反馈）
- 根因（统计）：导出 xlsx 回导入的数据集无问卷结构，reliability 拿不到量表题号直接 k=0/alpha=null；analyze_dataset 把 survey_id/survey_version/validation 等元数据列当题目；前端维度写死示例、反向题写死 q2，且结果区只按旧形状画图+原始 JSON。
- 修复：统计层自动识别数值型题目列（非缺失 ≥80% 可转数值），元数据列全排除；reliability 未指定题时自动识别（如 q14-q19）算总信度，维度留空不拆、填「维度名:题号,题号;…」才拆（字符串配置解析）；相关/KMO/Bartlett/EFA 只用数值题，描述统计保留文本题频数但排除元数据；不可计算时给明确原因与配置方法。
- 分析页：数据源可选已完成任务（task_id 直连，不用导出再导入）或导入数据集；维度/反向题默认留空占位提示；结果区指标卡片（α/标准化α/ω/n/k、KMO、Bartlett）+ 分维度/CITC/描述/载荷表格，原始 JSON 保留在下方。
- 根因（Token）：provider 一直解析 API usage 并写 llm_usage 表，但 task 接口从不暴露，前端默认 0，所以页面看不到消耗；且用量只在运行结束 finally 写一行，进程被杀会丢。
- 修复：用量行运行开始先落库、随进度逐批更新；任务列表/详情暴露 usage 汇总（实际 provider/model、prompt/completion/total、调用次数、费用）；Mock 显示 0 标离线不计费，无记录显示「未记录」不编造；监控/历史/工作台同步。代码路径确认无静默 fallback：非 mock provider 一律走 OpenAI-compatible 真调用，失败重试后报错，不假装真模型。
- 测试：同形状 fixture（元数据列+文本题+6 数值量表 100 行）reliability 出 alpha、元数据不入分析；usage 解析/汇总 mock HTTP 单测；任务用量接口集成测试；pytest 79 passed、vitest 19 passed、前端 build/tsc、ruff 全过。本地单端口种同形状数据集截图 docs/assets/analysis-reliability-fixed.png（α=0.903、k=6、n=100、CITC 表）。

## 2027-01-02：一站式流水线 + 问卷星 Excel 导入答卷格式（老大反馈工作流断开）
- 流水线页 `/pipeline`（导航首项）：选已有问卷/链接/文本/示例导入 → 选模型+样本量+自然语言要求 → 同页运行（2s 轮询进度+token 实时）→ 完成自动跑全量统计 → 同页报告（概览/自动结论/信度 CITC/效度 KMO·Bartlett·EFA 载荷/相关热力图/描述/数据质量）→ 下载报告 PDF/HTML、数据 Excel/CSV、问卷星格式。已有任务顶部一键生成报告；`/pipeline/:taskId` 直达，历史/监控页入口已改指流水线。
- 后端报告聚合 `GET|POST /api/v1/tasks/{id}/report`：任务+用量+问卷+全量统计（现算存 kind=full）+自动结论+问卷星限制；无样本明确 400 不出空报告。自动结论为确定性规则（α/KMO/Bartlett 达标判断、低 CITC 点名带题目标题、负 CITC 疑反向题、维度低 α、重复/缺失/直线/小样本），明确不建议删数据凑指标。
- 真 PDF 报告（reportlab + 内置 STSong-Light 中文字体，新增依赖 reportlab>=4，Docker pip install . 自动带上）；HTML 报告升级同一版式（概览/结论/CITC/效度）。导出 pdf 不再映射 html；报告类导出自动现算完整分析。顺带修 strip_secrets 误剥 token 用量字段（白名单放行计数键，凭证仍剥）。
- 问卷星「Excel 导入答卷」格式（官方限制 2027-01-02 查问卷星帮助中心 helpid=259 核实：免费版≤20列、单次≤10000行、文件≤2M、须表头）：表头题号.标题、每行一份答卷、选项文本（多选「、」连接）、量表分值、无元数据列、默认附「数据来源=synthetic 合成模拟」列（可关），文件名带 wjx_synthetic_import。行>10000 或文件>2M 自动按行拆多份；列>20 页面明确警告免费版导不进去、按列拆破坏完整性、建议升级（专业版 50 列/标准版 100 列）或减题。不做向问卷星正式问卷自动提交。
- 测试：新增 unit 8 例（结论/问卷星结构/拆分/限制/PDF+HTML 齐全）+ 集成 1 例（Mock 100 条→报告→五格式导出下载）；pytest 88 passed、vitest 23 passed（新增流水线 4 例）、前端 build/tsc、ruff 全过。本地单端口种 25 题问卷 Mock 100 条实测 α=0.794、报告页与下载区截图 docs/assets/pipeline-report.png、pipeline-downloads.png（26 列警告正确显示）。

## 2027-01-02：报告信度口径修复（量表题限定）
- 实测 bug：云端任务单独调 /analysis/reliability 得 α=0.492（k=6，q14-q19，正确），新报告接口 conclusions 却报 α=0.229 并点名 q2/q3/q5/q6/q8 等单选题。根因：reliability 接口按问卷结构只取 likert 题，报告走 analyze_dataset 全量分析时却按「数值列自动识别」选题，单选答案的数值编码（选项修复后的 1/2/3…）被当量表分值混入信度/效度/相关。
- 修复：统计层新增量表题口径（survey_scale_item_ids/expand_scale_rows）——有问卷结构时信度/效度/相关只用量表类题（likert/likert7/rating_scale/rating/slider/matrix_likert，matrix_single 仅列带数值分值时展开数值子题，子题 id「题号:行id」），无量表题明确不可计算、不拿单选编码兜底；无问卷结构（导出回导入数据集）才自动识别数值列。描述统计仍含全部题。单独 reliability 接口与报告共用同一展开口径，α 一致；维度题号严格限定在参与信度题项内；build_conclusions 点名只针对参与信度计算的题（矩阵子题带标题）。
- 测试：新增回归 3 例（25 题形状：单选数值编码+6 likert，断言报告 α/CITC 与单独 reliability 完全一致、k=6、相关/KMO/Bartlett/EFA 只含 q14-q19、结论不点名非量表题、描述含全部题；纯单选问卷不兜底；矩阵量表子题展开）。pytest 91 passed、vitest 23 passed、前端 build/tsc、ruff 全过。未推远程未部署。

## 2027-01-02：前端 UI 重做（老大反馈「太乱」）
- 信息架构收敛：侧边栏只留 5 个核心入口并分组——主流程（一站式流水线）/ 我的内容（我的问卷、历史任务）/ 配置（模型配置、设置）；工作台、新建任务（旧向导）、运行监控、数据管理、统计分析收进「更多工具」折叠区，功能不删、路由不变；首页 `/` 直达流水线，工作台移到 `/dashboard`；顶栏主按钮改「开始一站式生成」；当前页高亮。手机端底部导航同 5 入口。
- 流水线页：顶部编号步骤条（选问卷→配置→生成→报告，已完成打勾、当前高亮）；「已有任务直接出报告」降为折叠次要区；每步一主卡、唯一大主按钮；种子/并发/批次/预算收进「高级设置」折叠（真实生效）；模型/样本量/要求配大白话说明（Mock=离线假模型不花钱、真模型按 token 计费先小样本试跑）；报告生成后自动滚动到报告区。
- 模式标识：真实模式顶栏绿徽章「真实模式·连后端」；演示模式改为黄黑条纹横幅+退出按钮，一眼可分；合成数据标识改为安静虚线条，常驻不抢眼。
- 报告页：自动结论置顶（条目软底色+状态图标），概览/信度/效度指标卡统一网格对齐（长标题自动缩字号、α/KMO 配达标说明），图表统一 320 高，下载按「报告/数据/导入问卷星」三组，警告统一 Alert 组件。
- 全局视觉：设计 token 统一间距/圆角/阴影/字号层级，深浅色同构；表格粘性表头+斑马纹+悬停；空/加载/错误态统一组件（Alert/Hint/SectionTitle/Steps）；按钮主次分明；响应式手机可用（顶栏徽章不换行、底部导航）。不改后端接口与统计口径；中英 i18n 新增 27 key 同步。
- 测试：pytest 91 passed、vitest 26 passed（新增 Steps/Alert/演示横幅 3 例、导航断言更新）、tsc/build 通过。本地单端口种 25 题问卷+Mock 100 条截图核看无重叠溢出：docs/assets/ui-pipeline-step1.png、ui-pipeline-step2.png、ui-report.png、ui-report-downloads.png、ui-report-dark.png、ui-pipeline-mobile.png、ui-report-mobile.png（α=0.764、结论置顶、下载三组、26 列警告、深色与手机底部导航正常）。未推远程未部署。
