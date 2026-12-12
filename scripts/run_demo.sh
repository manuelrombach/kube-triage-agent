#!/usr/bin/env bash
# End-to-end demo: generate real 500s in demo-app, wait for ingestion, run the triage agent.
set -euo pipefail

BASE_URL="${DEMO_APP_URL:-http://localhost:8080}"
REQUESTS="${DEMO_REQUESTS:-20}"
WAIT_SECONDS="${DEMO_WAIT_SECONDS:-15}"

cd "$(dirname "$0")/.."

echo "==> Checking demo-app at ${BASE_URL}/health"
if ! curl -fsS --max-time 5 "${BASE_URL}/health" >/dev/null; then
  echo "demo-app is not reachable at ${BASE_URL}. Is the kind cluster up and the pod ready?" >&2
  echo "  kubectl get pods -l app=demo-app" >&2
  exit 1
fi

echo "==> Firing ${REQUESTS} requests at /simulate-error"
for _ in $(seq 1 "${REQUESTS}"); do
  # /simulate-error intentionally returns 500, so don't use -f and ignore the status code.
  curl -s -o /dev/null --max-time 5 "${BASE_URL}/simulate-error" || true
done

echo "==> Waiting ${WAIT_SECONDS}s for telemetry to be ingested in Grafana Cloud"
sleep "${WAIT_SECONDS}"

echo "==> Running triage agent"
uv run python -m agent.main --incident "Investigate elevated 5xx errors on demo-app"
