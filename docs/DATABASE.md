# 数据库（DATABASE）

默认 SQLite（文件位于数据卷 `data/surveyflow.db`），`DATABASE_URL` 可切换 PostgreSQL。SQLAlchemy 2 + Alembic 迁移（规划）。

| 表 | 关键字段 | 说明 |
|---|---|---|
| surveys | id, title, description, source_type, source_ref, status, created_at | 问卷 |
| questions | id, survey_id, source_id, index, type, title, required, options_json, rows_json, columns_json, scale_min, scale_max, reverse_scored, visibility_json, skip_logic_json, metadata_json | 题项 |
| dimensions | id, survey_id, name, description | 量表维度 |
| question_dimensions | question_id, dimension_id | 多对多 |
| provider_configs | id, name, provider, model, base_url, api_key_ref（环境变量名）或 api_key_encrypted, params_json | Key 永不明文、永不回显 |
| generation_configs | id, survey_id, natural_language, structured_json, seed | 规则快照 |
| jobs | id, survey_id, config_id, status, progress, error, created_at, finished_at | 任务状态机 |
| samples | id, job_id, sample_index, persona_json, status, provider, model, token_usage_json | 合成样本（标识 synthetic） |
| sample_answers | id, sample_id, question_id, value_json, text_value | 答案 |
| validation_reports | id, job_id, summary_json, details_json | 校验 |
| statistics_reports | id, job_id, config_json, results_json | 统计 |
| exports | id, job_id, format, file_path, created_at | 导出文件 |
| audit_logs | id, actor, action, target, detail_json（脱敏）, created_at | 审计 |

索引：jobs(status, created_at)、samples(job_id)、sample_answers(sample_id, question_id)。删除问卷级联删除其任务与样本（导出文件同步清理）。
