# SurveyFlow AI

Open-source (MIT) platform for LLM-based survey simulation, authorized automation testing, and statistical analysis. Import a questionnaire, confirm its structure, configure your own model API key, describe generation rules in natural language, generate clearly-labeled **synthetic test samples**, validate them, run psychometric statistics, and export results. Web UI, CLI, and MCP share one core.

> Synthetic data is labeled everywhere and must never be presented as real respondents. This tool does not replace real research, does not bulk-submit to unauthorized surveys, does not alter/filter data to hit reliability targets, and does not bypass CAPTCHAs or anti-abuse systems.

## Features
- Import: authorized Wenjuanxing (WJX) preview pages, HTML, JSON, Excel, CSV, plain text, manual entry
- Question types: single/multiple choice, Likert, matrix, ranking, numeric, text, date/time, dropdown, cascader, skip logic, reverse-scored items
- Models (BYOK): OpenAI, DeepSeek, Anthropic, Gemini, Qwen, Ollama, OpenRouter, custom OpenAI-compatible; Mock provider works with no key
- Natural-language rules → structured, editable generation config
- Batch generation with progress, cancel/resume, per-sample validation
- Statistics: descriptives, Cronbach's alpha, McDonald's omega, CITC, KMO, Bartlett, correlations, EFA
- One-stop pipeline: pick/import survey → model + sample size + requirement → generate on the same page (live progress + tokens) → automatic statistics → report on the same page (metric cards, charts, auto conclusions); one-click report for existing tasks
- Export: report PDF/HTML, Excel (11 sheets), CSV, JSON, Wenjuanxing "Excel import responses" format; job history with config snapshots
- CLI + MCP server sharing the same core

## Architecture
Ten layers (presentation → API → application services → domain core → parser → adapters → LLM providers → scheduling/validation → statistics/export → infrastructure). See `docs/ARCHITECTURE.md` and `PROJECT_SPEC.md`.

## Screenshots
![Dashboard](docs/assets/dashboard.png)

![New task wizard](docs/assets/wizard.png)

## Quick start
### Docker (recommended; not yet verified in the current dev environment)
```bash
cp .env.example .env
docker compose up --build
# Frontend http://localhost:3000 · Backend http://localhost:8000/health
```
### Local
```bash
# Spec toolchain (uv + pnpm)
uv sync && uv run uvicorn backend.app.main:app --reload --port 8000
pnpm --dir frontend install && pnpm --dir frontend dev
# Fallback if uv/pnpm are unavailable: pip venv + npm (see docs/DEVELOPMENT.md)
```
No API key? Use the Mock provider to run the full import → export flow offline.

## Model setup
Bring your own key via environment variables (see `.env.example`) or the Models page. Keys are never committed, logged, exported, stored in localStorage, or echoed back. Providers without a real-key test are marked UNVERIFIED.

## Import & rules
Import from file/URL/text, review parsed questions (low-confidence items are highlighted), set dimensions and reverse-scored items, then describe rules in natural language and confirm the structured config before running.

## Statistics
Descriptives, alpha (with CI), omega, CITC, KMO/Bartlett, Pearson/Spearman correlations, EFA. Results are reported as-is; the tool never filters or edits samples to improve indices. See `docs/STATISTICS.md`.

## One-stop pipeline & WJX response import
The Pipeline page runs everything on one page: pick an existing survey or import by link/text → choose model, sample size and requirement → generate (live progress and token usage) → all statistics run automatically and the report (overview, auto conclusions, reliability/validity/correlation/descriptives/data quality) appears on the same page → download report PDF/HTML or data Excel/CSV. Existing tasks get a one-click report from the pipeline page, History, or Monitor.

The "WJX Excel import responses" export is a file you upload yourself in Wenjuanxing's "Excel import responses": header row is question number + title, one row per response, option text for choices, numeric scores for scales, no metadata columns, and a default "source = synthetic" column keeps the synthetic label. Official limits: free plan ≤20 columns, ≤10000 rows per upload, ≤2MB per file — row/file overflow is split by rows automatically; over 20 columns the page warns the free plan cannot import it (splitting by columns would break response integrity; upgrade the WJX plan or trim questions). This tool never auto-submits to live WJX surveys.

## CLI & MCP
```bash
surveyflow import examples/demo_survey.json
surveyflow run --config configs/example.yaml
surveyflow stats --job <id> && surveyflow export --job <id> --format xlsx
```
MCP tools: `import_survey, get_survey, create_generation_config, run_job, get_job_status, get_statistics, export_results, list_jobs` (stdio).

## FAQ
- **Can synthetic data replace real respondents?** No. It is for pretesting structure and analysis pipelines.
- **Does it submit to live surveys?** Not by default. Authorized test submission requires explicit opt-in, an authorization statement, and dry-run preview; CAPTCHAs stop the run.
- **Where is my key stored?** Fernet-encrypted in the local SQLite DB (master key from `SURVEYFLOW_MASTER_KEY` or an auto-generated 0600 key file in the data dir); never in the repo, logs, exports, or localStorage, and never echoed. Back up the master key together with the database — see docs/DEPLOYMENT.md.
- **Database migrations?** Alembic; the app upgrades to head on startup (legacy DBs are stamped), or run `surveyflow migrate` / `alembic upgrade head`.

## Privacy & boundaries
Local-first, BYOK, synthetic labeling everywhere, no unauthorized bulk submission, no CAPTCHA/anti-abuse bypass, no data manipulation for psychometric targets. See `SECURITY.md`.

## Contributing
See `CONTRIBUTING.md` and `AGENTS.md`. Progress: `docs/PROGRESS.md`.

## License
MIT. See `LICENSE`.
