#!/usr/bin/env bash
# End-to-end demo: inject a failure into demo-app, wait for ingestion, run the triage agent.
#
# Usage: scripts/run_demo.sh [error-spike|oom]
#   error-spike (default): 60 s window where /work returns 500, then traffic to /work
#   oom:                   leak memory until the container is OOMKilled and restarted
set -euo pipefail

SCENARIO="${1:-error-spike}"
BASE_URL="${DEMO_APP_URL:-http://localhost:8080}"
REQUESTS="${DEMO_REQUESTS:-20}"

cd "$(dirname "$0")/.."

echo "==> Checking demo-app at ${BASE_URL}/health"
if ! curl -fsS --max-time 5 "${BASE_URL}/health" >/dev/null; then
  echo "demo-app is not reachable at ${BASE_URL}. Is the kind cluster up and the pod ready?" >&2
  echo "  kubectl get pods -l app=demo-app" >&2
  exit 1
fi

case "${SCENARIO}" in
  error-spike)
    WAIT_SECONDS="${DEMO_WAIT_SECONDS:-15}"
    INCIDENT="High 5xx error rate on demo-app"
    echo "==> Starting a 60 s error spike, then sending ${REQUESTS} requests to /work"
    curl -fsS --max-time 5 "${BASE_URL}/error-spike?duration_seconds=60" >/dev/null
    for _ in $(seq 1 "${REQUESTS}"); do
      # /work intentionally returns 500 during the spike, so ignore the status code.
      curl -s -o /dev/null --max-time 5 "${BASE_URL}/work" || true
    done
    ;;
  oom)
    # ~1 MiB per 50 ms: the 256Mi limit is reached in roughly 15 s, then the pod restarts.
    WAIT_SECONDS="${DEMO_WAIT_SECONDS:-45}"
    INCIDENT="demo-app pods keep restarting (OOMKilled)"
    echo "==> Starting memory leak; the container should be OOMKilled"
    curl -fsS --max-time 5 "${BASE_URL}/oom" >/dev/null
    ;;
  *)
    echo "Unknown scenario '${SCENARIO}'. Use: error-spike | oom" >&2
    exit 2
    ;;
esac

echo "==> Waiting ${WAIT_SECONDS}s for telemetry to be ingested in Grafana Cloud"
sleep "${WAIT_SECONDS}"

echo "==> Running triage agent: ${INCIDENT}"
uv run python -m agent.main --incident "${INCIDENT}"
