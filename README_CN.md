# SurveyFlow AI

独立开源（MIT）的 LLM 问卷模拟、授权自动化测试与统计分析平台。导入问卷 → 解析确认 → 配置自带模型 Key → 自然语言规则转结构化配置 → 批量生成明确标识的**合成测试样本** → 校验 → 心理测量统计 → 导出。Web UI、CLI、MCP 共用同一核心。

> 合成数据全程标识，绝不冒充真实受访者；不替代真实调研；不向未授权问卷批量提交；不为信效度篡改/筛选数据；不绕过验证码与反滥用机制。

## 功能
- 导入：授权问卷星预览页、HTML、JSON、Excel、CSV、纯文本、手动建题
- 题型：单选/多选/李克特/矩阵/排序/数值/文本/日期时间/下拉/级联、跳题、反向题
- 模型（BYOK）：OpenAI、DeepSeek、Anthropic、Gemini、Qwen、Ollama、OpenRouter、自定义 OpenAI-compatible；无 Key 可用 Mock 全流程
- 自然语言规则 → 可编辑的结构化生成配置
- 批量生成：进度、取消/续跑、逐样本校验
- 统计：描述、Alpha、Omega、CITC、KMO、Bartlett、相关、EFA
- 一站式流水线：选问卷/导入 → 选模型+样本量+要求 → 同页生成（进度+token 实时）→ 自动统计 → 同页报告（指标卡/图表/自动结论）；已有任务一键生成报告
- 导出：报告 PDF/HTML、Excel（11 sheet）、CSV、JSON、问卷星「Excel 导入答卷」格式；历史任务与配置快照
- CLI + MCP 共用核心

## 架构
十层架构见 `docs/ARCHITECTURE.md` 与 `PROJECT_SPEC.md`。

## 截图
![工作台](docs/assets/dashboard.png)

![新建任务向导](docs/assets/wizard.png)

## 快速开始
### Docker（推荐；当前开发环境未验证）
```bash
cp .env.example .env
docker compose up --build
# 前端 http://localhost:3000 · 后端 http://localhost:8000/health
```
### 本地
```bash
uv sync && uv run uvicorn backend.app.main:app --reload --port 8000
pnpm --dir frontend install && pnpm --dir frontend dev
# 无 uv/pnpm 时用 pip venv + npm，见 docs/DEVELOPMENT.md
```
无 Key 时选 Mock Provider 即可离线跑通导入→导出。

## 模型接入
经环境变量（见 `.env.example`）或模型配置页填入自己的 Key；Key 不入仓库/日志/导出/localStorage、不回显。未用真实 Key 实测的供应商标 UNVERIFIED。

## 导入与规则
文件/URL/文本导入后逐题确认（低置信高亮），设置维度与反向题，再用自然语言描述规则并确认结构化配置后运行。

## 统计
描述、Alpha（含 CI）、Omega、CITC、KMO/Bartlett、Pearson/Spearman 相关、EFA；结果如实报告，绝不筛选改数据凑指标。见 `docs/STATISTICS.md`。

## 一站式流水线与问卷星导入答卷
左侧「一站式流水线」一个页面走完：选已有问卷或链接/文本导入 → 选模型、样本量、生成要求 → 开始生成（同页看进度与 token 用量）→ 完成后自动跑全部统计并在同页展示报告（概览、自动结论、信度/效度/相关/描述/数据质量）→ 一键下载报告 PDF/HTML、数据 Excel/CSV。已有任务在流水线页顶部选任务「一键生成报告」，历史/监控页也有入口。

「问卷星 Excel 导入答卷」导出文件可由你本人在问卷星后台「Excel导入答卷」上传：首行表头为题号.标题、每行一份答卷、选项填选项文本、量表填分值，无元数据列，默认附「数据来源=synthetic 合成模拟」列保留合成标识。官方限制：免费版 ≤20 列、单次 ≤10000 行、文件 ≤2M——行数/文件超限自动按行拆成多份逐个上传；列数超 20 时页面明确警告免费版导不进去（按列拆会破坏答卷完整性，需升级问卷星版本或减少题目）。本工具不做向问卷星正式问卷的自动提交/刷答卷。

## CLI 与 MCP
```bash
surveyflow import examples/demo_survey.json
surveyflow run --config configs/example.yaml
surveyflow stats --job <id> && surveyflow export --job <id> --format xlsx
```
MCP tools：`import_survey, get_survey, create_generation_config, run_job, get_job_status, get_statistics, export_results, list_jobs`（stdio）。

## FAQ
- **合成数据能替代真人吗？** 不能，仅用于预测试结构与分析管线。
- **会往正式问卷提交吗？** 默认不会；授权测试提交须显式开启+授权声明+dry-run，遇验证码停止。
- **Key 存哪？** 以 Fernet 加密存入本地 SQLite（主密钥来自 `SURVEYFLOW_MASTER_KEY` 或数据目录自动生成的 0600 密钥文件）；不入仓库/日志/导出/localStorage、不回显。备份数据库须同时备份主密钥，见 docs/DEPLOYMENT.md。
- **数据库迁移？** Alembic，启动自动 upgrade head（旧库自动 stamp），或手动 `surveyflow migrate`。

## 隐私与边界
本地优先、BYOK、合成标识、不未授权批量提交、不绕验证码/反滥用、不改数据凑信效度。见 `SECURITY.md`。

## 贡献
见 `CONTRIBUTING.md` 与 `AGENTS.md`；进度见 `docs/PROGRESS.md`。

## 协议
MIT，见 `LICENSE`。
