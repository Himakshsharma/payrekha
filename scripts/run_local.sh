#!/usr/bin/env bash
# Run every service without Docker. Needs PostgreSQL and Redis on localhost, and Python 3.13.
# First time: psql -U postgres -h localhost -f scripts/init_db.sql
set -euo pipefail
cd "$(dirname "$0")/.."
export PAYREKHA_AGENT_KEY="${PAYREKHA_AGENT_KEY:-agk_local_demo_key_change_me}"
export GUARD_URL="${GUARD_URL:-http://localhost:8000}"
mkdir -p .run
python -m alembic upgrade head
trap 'kill 0' EXIT INT TERM
serve() { python -m uvicorn "$1" --factory --port "$2" --no-access-log >".run/$3.log" 2>&1 & }
serve apps.mock_shop.main:create_app 8002 shop
serve apps.mock_bank.main:create_app 8003 bank
serve apps.api.main:production_app 8000 api
serve apps.agent.main:create_app 8001 agent
python -m scripts.seed
python -m apps.worker.main >.run/worker.log 2>&1 &
echo "API on http://localhost:8000. Start the web app with: cd apps/web && npm install && npm run dev"
wait
