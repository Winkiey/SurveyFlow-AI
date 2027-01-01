# API（REST / CLI / MCP）

## REST（前缀 /api/v1，规划，UNVERIFIED）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /health | 健康检查 |
| POST | /surveys/import | 导入（文件/URL/文本/JSON），含授权声明字段 |
| GET/PUT/DELETE | /surveys/{id} | 查询/确认编辑/删除 |
| GET/POST | /providers | 列表（掩码）/新建 |
| POST | /providers/{id}/test | 连接测试（最小请求） |
| POST | /configs/parse-natural-language | 自然语言转结构化配置 |
| POST | /jobs | 创建任务 |
| POST | /jobs/{id}/run · /cancel · /resume | 运行控制 |
| GET | /jobs/{id} · /jobs/{id}/events（SSE） | 状态与进度 |
| GET | /jobs/{id}/samples | 分页样本 |
| POST/GET | /jobs/{id}/statistics | 计算/查询统计 |
| POST/GET | /jobs/{id}/exports | 生成/下载导出 |

统一响应：`{data, error: {code, message, details}}`；分页 `page/page_size/total`；错误码含 VALIDATION_ERROR、PROVIDER_ERROR、UNAUTHORIZED_SOURCE、CAPTCHA_BLOCKED、RATE_LIMITED。

## CLI（规划）
`surveyflow import|confirm|config|run|validate|stats|export|jobs|serve`；`--config configs/example.yaml`；`--json` 输出；退出码 0 成功、2 参数错误、3 校验失败、4 Provider 错误、5 边界拒绝。

## MCP（规划）
Tools：`import_survey, get_survey, create_generation_config, run_job, get_job_status, get_statistics, export_results, list_jobs`。stdio 传输，日志走 stderr；工具描述写明合成标识与边界，拒绝未授权提交类请求。
