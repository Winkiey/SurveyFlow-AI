# AGENTS.md — SurveyFlow AI 开发规约

## 项目定位
独立开源（MIT）LLM 问卷模拟/授权自动化测试/统计分析平台。流程：导入→解析确认→模型配置→自然语言规则→批量合成样本→校验→统计→导出→历史。Web/CLI/MCP 共用核心。规格以 PROJECT_SPEC.md 为准，进度以 docs/PROGRESS.md 为准。

## 原则（硬边界）
合成数据明确标识、不冒充真人；不向未授权正式问卷批量提交（授权提交默认关、dry-run 先行、显式授权）；不为信效度篡改/筛选数据；不绕验证码/登录墙/反滥用，遇之停止报告；API Key 不入仓库/日志/导出/localStorage、不回显；无真实 Key 的能力标 UNVERIFIED；没实测不说完成，证据说话。

## 技术栈
Python 3.12+ / FastAPI / Pydantic v2 / SQLAlchemy 2 / SQLite；React+TS+Vite+Tailwind；Playwright；pandas/numpy/scipy/pingouin/statsmodels/factor_analyzer/openpyxl；Docker；pytest/Vitest/GitHub Actions。包管理规范 uv+pnpm；当前环境不在 PATH，本地 pip venv+npm 替代并标注未验证。

## 目录与模块职责
- `surveyflow/` 领域核心、解析引擎、统计、导出（无 Web 依赖）
- `backend/` FastAPI 路由与应用服务装配
- `frontend/` React 页面与组件
- `cli/`、`mcp_server/` 只调用应用服务层，不复制业务逻辑
- `docs/` 文档；`examples/` 示例；`fixtures/` 测试样本；`configs/` 配置示例；`scripts/` 启动脚本；`tests/` 跨包测试

## 核心逻辑
统一 Survey Schema 为唯一事实源；任务状态机 draft→parsed→confirmed→configured→running→validating→analyzing→exported/failed/cancelled；结构化输出分级降级+Pydantic 校验；统计只读原始合成数据。

## 环境与常用命令
```bash
uv sync && uv run pytest            # 规范，当前环境 UNVERIFIED
python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pytest
pnpm --dir frontend install && pnpm --dir frontend dev   # 规范，UNVERIFIED
npm --prefix frontend install && npm --prefix frontend run dev
docker compose up --build           # UNVERIFIED（无 Docker）
```

## 编码规范
Python：类型标注、ruff、mypy 严格核心包、Pydantic v2 模型、不用裸 except、日志脱敏。TS：strict、ESLint+Prettier、无 any 滥用、API 客户端统一封装。命名：题型/Provider 用英文枚举；注释写为什么不写是什么。

## 前端规范
9 类页面见 PROJECT_SPEC §16；加载/空/错误三态；合成标识常驻；Key 只写不回显；label/键盘/对比度无障碍；问卷文本一律转义防 XSS。

## API 规范
前缀 /api/v1；统一 {data,error} 结构；分页；SSE 进度；错误码见 docs/API.md；路由层不写业务规则。

## 数据库规范
SQLAlchemy 2 模型+Alembic 迁移；Key 只存环境变量引用或加密值；删除级联清理文件；改表结构必须写迁移与回滚说明。

## 安全规范
见 SECURITY.md 与 PROJECT_SPEC §21。导入 URL 做 SSRF 校验；上传限类型/大小；依赖扫描进 CI；审计日志脱敏。

## 测试规范
pytest（核心/解析/统计对拍/Mock Provider/API）、Vitest、Playwright E2E 主流程；无 Key 可离线全跑；统计改动必须对拍已知数据集；新功能带测试，修 bug 带回归测试。

## Git 规范
main 受保护，feature/*、fix/*；Conventional Commits；PR 过 CI+模板；仓库先 Private，转 Public 须所有者明确确认；不提交 .env、Key、真实答卷数据。

## 如何扩展
- 加题型：枚举+Schema 字段→解析识别→生成/校验→统计编码→前端渲染→fixtures+测试→文档。
- 加 Adapter：实现 parse()/capabilities()，只输出 SurveyDraft，不改核心；注明授权与限制。
- 加 Provider：实现统一客户端接口+能力标记+降级策略；无 Key 实测标 UNVERIFIED；Key 处理走既有通道。
- 加统计方法：纯函数实现+参考值对拍+异常情形+报告/导出 sheet 同步+文档。

## 已知限制
见 docs/KNOWN_ISSUES.md（问卷星 API 未验证、无 Key 未实测、uv/pnpm/docker 未验证等）。

## 恢复方式
任务失败从最近成功状态重试/续跑；数据库备份数据卷后可回滚迁移；配置快照可复跑同种子任务；文档与代码冲突先改规格。
