# 部署（DEPLOYMENT）

## Docker Compose（规范路径，当前环境无 Docker，UNVERIFIED）
```bash
cp .env.example .env   # 填入自己的 Key（或留空用 Mock）
docker compose up --build
# 前端 http://localhost:3000  后端 http://localhost:8000/health
```
服务：frontend(3000)、backend(8000)、数据卷 surveyflow-data（SQLite+导出）、healthcheck。生产部署须改默认端口暴露策略、加反向代理与 HTTPS、限制导入 URL 的 SSRF 面。

## 本地
见 DEVELOPMENT.md 与 scripts/start.sh / scripts/start.bat。

## 发布
仓库先 Private；验收 A–J 全过且经所有者确认后才转 Public；打语义化版本 tag 并更新 CHANGELOG。

## 数据库迁移（Alembic）
应用启动时自动 `upgrade head`；旧版 create_all 建的库会被自动 stamp 到 head
（数据保留）。手动执行：
```bash
surveyflow migrate                      # 或 alembic upgrade head
alembic downgrade -1                    # 回滚一版（先备份数据卷）
SURVEYFLOW_DATABASE_URL=sqlite:////path/to.db alembic upgrade head
```
PostgreSQL 走同一迁移路径，但当前环境无 PG 实例，**UNVERIFIED**。

## API Key 加密与主密钥
模型 API Key 以 Fernet 加密存入 SQLite（`enc:v1:` 前缀），响应/日志/导出永不回显；
旧明文行在启动时自动迁移加密。主密钥来源（优先级）：
1. 环境变量 `SURVEYFLOW_MASTER_KEY`（Fernet 密钥，推荐生产使用；生成：
   `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`）
2. `SURVEYFLOW_MASTER_KEY_FILE` 指向的密钥文件
3. 数据目录 `.master_key`（首次加密时自动生成，权限 0600，已 git-ignore）

**备份数据库时必须同时备份主密钥**；主密钥丢失/不匹配时接口返回明确的
`master_key_error`，已存 Key 无法恢复，只能删除模型配置重新录入。
