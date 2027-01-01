#!/usr/bin/env bash
# SurveyFlow AI — single-port production deploy for the Altare free node.
#
# Idempotent: safe to re-run after an instance restart (data + .env are kept).
#   bash scripts/deploy_altare.sh            # install/update + (re)start
#   PORT=31199 bash scripts/deploy_altare.sh # override port
#
# What it does:
#   1. clone (or git pull) the public repo into ~/SurveyFlow-AI
#   2. create .env on first run with a random access password (printed ONCE)
#   3. python venv + pip install, npm install + production frontend build
#   4. (re)start one uvicorn process serving API + frontend on $PORT
#   5. health-check /api/v1/health
#
# Restart recovery: Altare free instances do not guarantee systemd. After an
# instance restart, SSH/console in and re-run this script; it reuses the
# existing checkout, database, master key and .env. If systemd is available
# it also installs a unit (surveyflow.service) for boot autostart.
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Winkiey/SurveyFlow-AI.git}"
APP_DIR="${APP_DIR:-$HOME/SurveyFlow-AI}"
PORT="${PORT:-31199}"
HOST="${HOST:-0.0.0.0}"

echo "==> SurveyFlow AI deploy (dir=$APP_DIR port=$PORT)"

# --- 1. code -------------------------------------------------------------
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull --ff-only || echo "git pull failed; keeping existing checkout"
elif [ -f "$APP_DIR/pyproject.toml" ]; then
  echo "Using existing non-git checkout at $APP_DIR"
else
  git clone "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"

# --- 2. environment / access password ------------------------------------
if [ ! -f .env ]; then
  PW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(18))')"
  umask 077
  cat > .env <<EOF
SURVEYFLOW_ACCESS_PASSWORD=$PW
SURVEYFLOW_SERVE_FRONTEND=1
SURVEYFLOW_HOST=$HOST
SURVEYFLOW_PORT=$PORT
SURVEYFLOW_DATA_DIR=$APP_DIR/data
EOF
  echo "=================================================================="
  echo "ACCESS PASSWORD (shown once — save it now): $PW"
  echo "Stored in $APP_DIR/.env (chmod 600). Delete that line to disable"
  echo "the gate (not recommended on a public port)."
  echo "=================================================================="
else
  echo "Keeping existing .env (access password unchanged)"
fi
chmod 600 .env || true

# --- 3. dependencies + frontend build ------------------------------------
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
pip install --upgrade pip -q
pip install -e . -q
if command -v npm >/dev/null 2>&1; then
  npm --prefix frontend install --no-audit --no-fund
  npm --prefix frontend run build
else
  echo "ERROR: npm not found — install Node.js 20+ first" >&2; exit 1
fi

# --- 4. start (systemd if available, else nohup) --------------------------
set -a; . ./.env; set +a
export SURVEYFLOW_SERVE_FRONTEND=1 SURVEYFLOW_HOST="$HOST" SURVEYFLOW_PORT="$PORT"

if command -v systemctl >/dev/null 2>&1 && systemctl is-system-running >/dev/null 2>&1; then
  sudo tee /etc/systemd/system/surveyflow.service >/dev/null <<EOF
[Unit]
Description=SurveyFlow AI (single-port)
After=network.target
[Service]
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
Environment=SURVEYFLOW_SERVE_FRONTEND=1
ExecStart=$APP_DIR/.venv/bin/uvicorn backend.app.main:app --host $HOST --port $PORT
Restart=on-failure
[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable --now surveyflow.service
  sudo systemctl restart surveyflow.service
  echo "Started via systemd (surveyflow.service, boot autostart enabled)"
else
  # no systemd (typical Altare free node): nohup + pidfile; re-run this
  # script after an instance restart to bring the service back.
  if [ -f .surveyflow.pid ] && kill -0 "$(cat .surveyflow.pid)" 2>/dev/null; then
    kill "$(cat .surveyflow.pid)" || true; sleep 2
  fi
  nohup .venv/bin/uvicorn backend.app.main:app --host "$HOST" --port "$PORT" \
    > surveyflow.log 2>&1 &
  echo $! > .surveyflow.pid
  echo "Started via nohup (pid $(cat .surveyflow.pid), log: $APP_DIR/surveyflow.log)"
  echo "NOTE: no systemd — after an instance restart, re-run: bash $APP_DIR/scripts/deploy_altare.sh"
fi

# --- 5. health check -------------------------------------------------------
for i in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then
    echo "Healthy: http://127.0.0.1:$PORT/api/v1/health"
    echo "Open the public URL for port $PORT and enter the access password."
    exit 0
  fi
  sleep 2
done
echo "ERROR: health check failed; see surveyflow.log / journalctl -u surveyflow" >&2
exit 1
