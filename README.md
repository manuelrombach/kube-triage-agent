# KubeTriage Agent

Autonomous incident triage for Kubernetes, with the agent itself fully observable.

1. **AI for observability** – an LLM agent queries live Prometheus metrics and Loki logs in Grafana Cloud through the official [`grafana/mcp-grafana`](https://github.com/grafana/mcp-grafana) MCP server and returns a structured root-cause report.
2. **Observability for AI** – OpenTelemetry/OpenLLMetry traces every LLM call, MCP tool call, token count and latency into Grafana Cloud Tempo.
3. **Evals** – a `pytest` suite replays six incident scenarios against the agent and grades it (LLM-as-a-judge + deterministic PromQL/LogQL syntax checks).

## Architecture

```mermaid
flowchart LR
    subgraph kind["kind cluster"]
        app["demo-app (FastAPI)<br/>/oom, /simulate-error"]
        otel["OTel Collector"]
        app -- metrics + JSON logs --> otel
    end
    otel --> gc[("Grafana Cloud<br/>Prometheus · Loki · Tempo")]
    alert["Alert rule<br/>(Terraform)"] -. fires .-> gc
    agent["Triage agent<br/>pydantic-ai + Claude Haiku"] -- stdio --> mcp["mcp-grafana"]
    mcp -- PromQL / LogQL --> gc
    agent -- "LLM / tool spans (OpenLLMetry)" --> gc
    evals["pytest evals<br/>mocked MCP + LLM judge"] -- runs --> agent
```

## Repository layout

| Path | Purpose |
|---|---|
| `demo-app/` | FastAPI service with OTel metrics, JSON logs and fault-injection endpoints |
| `agent/` | Triage agent, MCP client setup, OpenTelemetry instrumentation |
| `evals/` | Golden scenarios (`scenarios.yaml`), eval runner, PromQL/LogQL validator |
| `tests/` | Fast unit tests (mocked MCP/LLM, no API spend) |
| `infra/terraform/` | Grafana dashboard + alert rule (`grafana/grafana` provider) |

## Quickstart

Prerequisites: Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Terraform, a Grafana Cloud stack and an Anthropic API key.

```bash
uv sync --all-extras                  # install dependencies
cp .env.example .env                  # fill in ANTHROPIC_API_KEY, GRAFANA_*, OTEL_*
set -a; source .env; set +a

# Dashboard + alert rule in Grafana Cloud
export TF_VAR_grafana_url="$GRAFANA_URL"
export TF_VAR_grafana_service_account_token="$GRAFANA_SERVICE_ACCOUNT_TOKEN"
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform apply

# Run the agent against live data
uv run python -m agent.main --incident "High 5xx error rate on demo-app"

# Free unit tests / paid evals (~6 Haiku runs + 6 judge calls)
uv run pytest tests/
uv run pytest evals/
```

Evals are skipped automatically when `ANTHROPIC_API_KEY` is unset. CI (`.github/workflows/ci.yml`) runs `ruff`, `pytest tests/` and `terraform validate` on every push – never the paid evals.

## How the evals work

- Each scenario in `evals/scenarios.yaml` (OOMKilled after rollout, 5xx from DB pool exhaustion, CPU throttling, CrashLoopBackOff, CoreDNS failures, node DiskPressure) contains canned Prometheus/Loki outputs and the expected root cause.
- The real agent and real LLM run against an in-process fake MCP server that exposes the same tool names as `mcp-grafana`, so runs are reproducible without a cluster.
- Checks per scenario: the agent actually queried data; every executed PromQL/LogQL query is syntactically valid; root cause contains expected keywords; a Haiku judge scores diagnosis accuracy and fix quality (1–5, pass ≥ 4).

## Production trade-offs

- **Context-window limits on large log volumes.** Raw logs do not fit in the context window (and cost tokens). The agent should aggregate server-side (`count_over_time`, `topk`, `| json | level="error"`), query narrow time windows and cap `limit`. Next step: truncate/sample tool results in the MCP layer and let the agent drill down iteratively instead of dumping logs.
- **Read-only guardrails.** Triage needs no write access. Use a Grafana service account with the Viewer role, scoped to the needed datasources, and run `mcp-grafana` with write tools disabled. Remediation is only *recommended*, never executed; a human (or a separate, approval-gated workflow) acts on it.
- **Cost vs. latency.** Default model is `claude-haiku-5-5` with a ~6 tool-call budget: a run costs well under a cent and finishes in seconds. Escalating to Sonnet for ambiguous incidents improves reasoning but costs more per run and adds latency; the token and latency panels in the dashboard make this trade-off measurable.
- **Non-determinism.** LLM output varies between runs; evals use a score threshold rather than exact matches, and the judge model is itself an approximation – spot-check failures manually.
