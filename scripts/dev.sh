#!/usr/bin/env bash
# Start everything for local development in one terminal:
#   API (http://localhost:8000), CPU worker, mock GPU worker, frontend (http://localhost:5173).
# Press Ctrl+C to stop all of them.
#
# Works with macOS's built-in bash 3.2.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="$ROOT/.venv/bin/python"

fail() { printf '\n  %s\n\n' "$1" >&2; exit 1; }

[ -x "$PY" ] || fail "Python environment missing. Run: make setup"
[ -d frontend/node_modules ] || fail "Frontend packages missing. Run: make setup"
[ -f .env ] || fail "Missing .env. Run: cp .env.example .env   (then set LIPSYNC_API_TOKEN)"
[ -f frontend/.env.local ] || cp frontend/.env.example frontend/.env.local

for port in 8000 5173; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    fail "Port $port is already in use. Stop the other process first (for example an old 'make dev-backend')."
  fi
done

env_value() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- || true; }
# Set KEY=VALUE in .env, replacing an existing line (values are URL-safe tokens).
set_env() {
  if grep -qE "^$1=" .env; then
    sed -i '' "s|^$1=.*|$1=$2|" .env
  else
    printf '%s=%s\n' "$1" "$2" >> .env
  fi
}
new_secret() { "$PY" -c 'import secrets; print(secrets.token_urlsafe(32))'; }
is_placeholder() { case "$1" in ""|change-me|change-me-too|changeme) return 0 ;; *) return 1 ;; esac; }

# One-time setup of local secrets (stored only in .env, which git ignores).
if is_placeholder "$(env_value LIPSYNC_API_TOKEN)"; then
  set_env LIPSYNC_API_TOKEN "$(new_secret)"
  echo "Generated LIPSYNC_API_TOKEN in .env (you sign in with it)"
fi
if is_placeholder "$(env_value LIPSYNC_SIGNING_SECRET)"; then
  set_env LIPSYNC_SIGNING_SECRET "$(new_secret)"
  echo "Generated LIPSYNC_SIGNING_SECRET in .env"
fi

echo "Preparing database and face model..."
(cd backend && ../.venv/bin/alembic upgrade head >/dev/null && "$PY" -m app.cli download-models)

if [ -z "$(env_value LIPSYNC_WORKER_TOKEN)" ]; then
  token="$(cd backend && "$PY" -m app.cli create-worker --name local-mock --quiet)"
  set_env LIPSYNC_WORKER_TOKEN "$token"
  echo "Registered the local mock GPU worker (token saved in .env)"
fi
WORKER_TOKEN="$(env_value LIPSYNC_WORKER_TOKEN)"

pids=""
cleanup() {
  trap - INT TERM EXIT
  echo
  echo "Stopping..."
  # shellcheck disable=SC2086
  kill $pids 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

(cd backend && exec ../.venv/bin/uvicorn app.main:create_app --factory --reload --port 8000) &
pids="$pids $!"
(cd backend && exec "$PY" -m app.workers.cpu) &
pids="$pids $!"
sleep 2
(LIPSYNC_BACKEND_URL=http://localhost:8000 LIPSYNC_WORKER_TOKEN="$WORKER_TOKEN" \
  LIPSYNC_WORKER_ADAPTERS=mock exec "$PY" -m lipsync_ai.worker) &
pids="$pids $!"
(cd frontend && exec npm run dev -- --clearScreen false) &
pids="$pids $!"

cat <<EOF

  Everything is starting:
    App:       http://localhost:5173
    API docs:  http://localhost:8000/api/docs
  Sign in with LIPSYNC_API_TOKEN from .env. Press Ctrl+C to stop.

EOF
wait
