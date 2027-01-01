#!/usr/bin/env bash
# Local start (Linux/macOS). Spec toolchain uv+pnpm; falls back to pip venv+npm.
set -euo pipefail
cd "$(dirname "$0")/.."
if command -v uv >/dev/null 2>&1; then uv sync; else
  [ -d .venv ] || python3 -m venv .venv
  . .venv/bin/activate
  pip install -e ".[dev]" || true
fi
if command -v pnpm >/dev/null 2>&1; then pnpm --dir frontend install; else npm --prefix frontend install || true; fi
echo "Backend:  uvicorn backend.app.main:app --reload --port 8000"
echo "Frontend: npm --prefix frontend run dev  (http://localhost:3000)"
echo "No API key? Use the Mock provider."
