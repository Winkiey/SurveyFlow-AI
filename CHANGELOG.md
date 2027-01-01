# Changelog

All notable changes to this project will be documented in this file.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: Semantic Versioning.

## [Unreleased]
### Added
- API keys encrypted at rest (Fernet, `SURVEYFLOW_MASTER_KEY` / 0600 key file, legacy plaintext auto-migrated).
- Alembic migrations (initial 11-table schema, startup upgrade, legacy stamp, `surveyflow migrate` CLI).
- Mock performance benchmark `scripts/perf_benchmark.py` + docs/PERFORMANCE.md (10k samples: 57.1s -> 16.2s after batched persistence + WAL).
### Added
- Project specification, research report, and documentation set (Phase 0).
- Repository scaffolding: README (EN/CN), AGENTS, security/contributing docs, CI, Docker Compose, example survey and config.
