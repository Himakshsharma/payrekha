#!/usr/bin/env bash
# Two load runs against a stack started with a high AGENT_RATE_LIMIT_PER_MINUTE.
#   ./loadtest/run.sh real       one order for each of 5,000 agents, with the real risk model
#   ./loadtest/run.sh contended  100 orders for each of 50 agents. Start the API with
#                                RISK_MODEL_PATH=loadtest/neutral-model.json, because the real
#                                model asks the user about such bursts and no money would move.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-real}" in
  real) agents=5000 orders=1 ;;
  contended) agents=50 orders=100 ;;
  *) echo "use: real or contended" >&2; exit 2 ;;
esac
python -m loadtest.prepare --agents "$agents" --orders "$orders"
if [ -n "${BANK_URL:-}" ]; then  # 200 payments debited by the bank but never answered
  curl -fsS -X POST "$BANK_URL/_control/mode" -H 'content-type: application/json' \
    -d '{"mode":"timeout_after_debit","count":200}'; echo
fi
k6 run --quiet --no-usage-report --summary-export "loadtest/results-$1.json" loadtest/k6.js
echo "Waiting for the outbox to empty..."
export PGPASSWORD="${PGPASSWORD:-payrekha_app}"
db=(psql -h "${PGHOST:-localhost}" -U "${PGUSER:-payrekha_app}" "${PGDATABASE:-payrekha}")
until [ "$("${db[@]}" -Atc "SELECT count(*) FROM outbox_jobs WHERE status IN ('READY','RUNNING')")" = 0 ]; do
  sleep 2
done
"${db[@]}" -f loadtest/verify.sql
"${db[@]}" -c "SELECT status, count(*) FROM payments GROUP BY 1 ORDER BY 2 DESC"
