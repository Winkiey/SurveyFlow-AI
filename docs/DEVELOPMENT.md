# 开发指南（DEVELOPMENT）

## 环境
Python 3.12+、Node 20+。规范工具 uv + pnpm；当前环境二者不在 PATH（实测 2027-01-01），替代路径 pip venv + npm，命令等价关系如下，uv/pnpm/Docker 路径 UNVERIFIED。

```bash
# 规范（uv/pnpm，待环境验证）
uv sync && uv run pytest
pnpm --dir frontend install && pnpm --dir frontend dev

# 当前替代（pip venv + npm）
python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
npm --prefix frontend install && npm --prefix frontend run dev
```

## 约定
先读 AGENTS.md 与 PROJECT_SPEC.md；进度写 docs/PROGRESS.md；新题型/Adapter/Provider/统计方法按 AGENTS.md 扩展指南；提交前跑 lint/type/test；不提交 Key 与真实数据。
