# 已知问题（KNOWN_ISSUES）

| # | 问题 | 影响 | 状态 |
|---|---|---|---|
| KI-001 | 本机 uv/pnpm/docker 不在 PATH | 规范命令与 Docker 未实测 | 待环境补齐后验证 |
| KI-002 | 问卷星开放平台文档未登录核对，免费版 API 能力未知；公开链接导入已实测（2027-01-01 真实问卷 25 题解析成功，仅解析公开页面结构、不提交任何数据） | 官方 API 路径仍 UNVERIFIED；需登录/验证码的问卷链接无法导入，改用文本粘贴/文件上传 | 待旗舰版凭证/官方文档核对 |
| KI-003 | 无真实 LLM Key，各供应商 strict schema/限流未实测 | Provider 能力 UNVERIFIED | 待用户提供 Key 实测 |
| KI-004 | 依赖最新版本号为检索口径，未逐一查 PyPI/npm | 锁定版本可能偏差 | 脚手架时实查并写 lockfile |
| KI-005 | ~~前端/后端未开始~~ | — | 已解决：9 页面真实联调，截图 docs/assets/ |
| KI-006 | 依赖许可证未逐项核对 | 发布合规风险 | 发布前核对并生成清单 |
| KI-007 | ~~XLSX 导出 10000 条约 14s，导出全量载入内存~~ | — | 已解决：流式导出（xlsxwriter constant_memory + DB yield_per 分批 + CSV/JSON 增量写），万条 XLSX 直测 11.78s/100.1MB→5.19s/3.5MB；剩余限制：迭代器列发现只 peek 前 200 行、dataset 单 JSON 列仍驻留、>10 万条未压测，见 PERFORMANCE.md 流式导出小节 |
| KI-008 | PostgreSQL 迁移/运行未实测 | PG 部署路径 UNVERIFIED | 待 PG 环境验证 |
| KI-009 | 主密钥丢失则已存 API Key 不可恢复（设计如此） | 须删模型配置重录 | 部署文档已提醒备份主密钥 |
