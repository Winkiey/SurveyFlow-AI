@echo off
rem Local start (Windows). Spec toolchain uv+pnpm; falls back to pip venv+npm.
cd /d %~dp0\..
where uv >nul 2>nul && (uv sync) || (
  if not exist .venv python -m venv .venv
  call .venv\Scripts\activate.bat
  pip install -e ".[dev]"
)
where pnpm >nul 2>nul && (pnpm --dir frontend install) || (npm --prefix frontend install)
echo Backend:  uvicorn backend.app.main:app --reload --port 8000
echo Frontend: npm --prefix frontend run dev  (http://localhost:3000)
echo No API key? Use the Mock provider.
pause
