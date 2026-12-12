# KubeTriage Agent

Autonomous incident triage for Kubernetes, with the agent itself fully observable.

1. **AI for observability** – an LLM agent queries live Prometheus metrics and Loki logs in Grafana Cloud through the official [`grafana/mcp-grafana`](https://github.com/grafana/mcp-grafana) MCP server and returns a structured root-cause report.
2. **Observability for AI** – OpenTelemetry/OpenLLMetry traces every LLM call, MCP tool call, token count and latency into Grafana Cloud Tempo.
3. **Evals** – a `pytest` suite replays six incident scenarios against the agent and grades it (LLM-as-a-judge + deterministic PromQL/LogQL syntax checks).

## Architecture

```mermaid
flowchart LR
    subgraph kind["kind cluster"]
        app["demo-app (FastAPI)<br/>/oom, /error-spike, /simulate-error"]
        ksm["kube-state-metrics<br/>restarts, waiting reasons"]
        cadvisor["kubelet cAdvisor<br/>container memory, CPU"]
        alloy["Grafana Alloy<br/>(OTel collector stage)"]
        app -- "OTLP metrics + logs" --> alloy
        ksm -- scrape --> alloy
        cadvisor -- scrape --> alloy
    end
    alloy -- "OTLP/HTTP (auth from Secret)" --> gc[("Grafana Cloud<br/>Prometheus · Loki · Tempo")]
    alert["Alert rule<br/>(Terraform)"] -. fires .-> gc
    agent["Triage agent<br/>pydantic-ai + Claude Haiku"] -- stdio --> mcp["mcp-grafana"]
    mcp -- PromQL / LogQL --> gc
    agent -- "LLM / tool spans (OpenLLMetry)" --> gc
    evals["pytest evals<br/>mocked MCP + LLM judge"] -- runs --> agent
```

The agent runs on your machine and exports its own traces straight to Grafana Cloud. Only the cluster telemetry goes through Alloy.

## Repository layout

| Path | Purpose |
|---|---|
| `demo-app/` | FastAPI service with OTel metrics, JSON logs and fault-injection endpoints |
| `agent/` | Triage agent, MCP client setup, OpenTelemetry instrumentation |
| `evals/` | Golden scenarios (`scenarios.yaml`), eval runner, PromQL/LogQL validator |
| `tests/` | Fast unit tests (mocked MCP/LLM, no API spend) |
| `infra/k8s/` | kind config and Kubernetes manifests for `demo-app` |
| `infra/otel-collector/` | Grafana Alloy (the OTel collector stage): Helm values and the Grafana Cloud credentials Secret |
| `scripts/` | `run_demo.sh` end-to-end chaos + triage demo |
| `infra/terraform/` | Grafana dashboard + alert rule (`grafana/grafana` provider) |

## Quickstart

Prerequisites: Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Terraform, a Grafana Cloud stack and an Anthropic API key.

```bash
uv sync --all-extras                  # install dependencies
cp .env.example .env                  # fill in ANTHROPIC_API_KEY, GRAFANA_*, OTEL_*
set -a; source .env; set +a

# Dashboard + alert rule in Grafana Cloud
export TF_VAR_grafana_url="$GRAFANA_URL"
export TF_VAR_grafana_service_account_token="$GRAFANA_SERVICE_ACCOUNT_TOKEN_TERRAFORM"
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform apply

# Run the agent against live data
uv run python -m agent.main --incident "High 5xx error rate on demo-app"

# Lint, types, free unit tests / paid evals (~6 Haiku runs + 6 judge calls)
uv run ruff check . && uv run ruff format --check .
uv run mypy agent evals tests demo-app/app
uv run pytest tests/
uv run pytest evals/
```

Evals are skipped automatically when `ANTHROPIC_API_KEY` is unset. CI (`.github/workflows/ci.yml`) runs `ruff`, `pytest tests/` and `terraform validate` on every push – never the paid evals.

## Local Kubernetes Quickstart (kind)

Runs `demo-app` in a local [kind](https://kind.sigs.k8s.io/) cluster. `demo-app` sends OTLP to Grafana Alloy in the `monitoring` namespace, which also scrapes kube-state-metrics and cAdvisor, then forwards everything to Grafana Cloud. Prerequisites: Docker, `kind`, `kubectl`, Helm, Terraform, `uv`, and a filled-in `.env` (see Quickstart).

```bash
# 1. Cluster (NodePort 30080 -> http://localhost:8080)
kind create cluster --config infra/k8s/kind-config.yaml

# 2. Build the demo-app image and load it into the cluster
docker build -t demo-app:latest demo-app/
kind load docker-image demo-app:latest --name kube-triage

# 3. Collector stage (namespace monitoring): Grafana Cloud credentials, kube-state-metrics, Alloy
kubectl create namespace monitoring
cp infra/otel-collector/secret.yaml.example infra/otel-collector/secret.yaml   # fill in (gitignored)
kubectl apply -f infra/otel-collector/secret.yaml
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm upgrade --install kube-state-metrics prometheus-community/kube-state-metrics --version 9.2.0 -n monitoring
helm upgrade --install alloy grafana/alloy --version 1.16.1 -n monitoring -f infra/otel-collector/alloy-values.yaml

# 4. Deploy demo-app (sends OTLP to alloy.monitoring:4318)
kubectl apply -f infra/k8s/deployment.yaml -f infra/k8s/service.yaml
kubectl rollout status deployment/demo-app
curl localhost:8080/health

# 5. Dashboard + alert rule in Grafana Cloud
set -a; source .env; set +a
export TF_VAR_grafana_url="$GRAFANA_URL"
export TF_VAR_grafana_service_account_token="$GRAFANA_SERVICE_ACCOUNT_TOKEN"
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform apply

# 6. Chaos + triage (pick a failure mode)
./scripts/run_demo.sh error-spike   # 60 s of 500s on /work, wait 15 s, run the agent (default)
./scripts/run_demo.sh oom           # leak memory until OOMKilled, wait 45 s, run the agent
```

Tear down with `kind delete cluster --name kube-triage`. The script honours `DEMO_APP_URL`, `DEMO_REQUESTS`, `DEMO_WAIT_SECONDS`.

### Failure modes (demo-app)

| Endpoint | Effect |
|---|---|
| `GET /error-spike?duration_seconds=60` | For the next N seconds (max 300) `/work` returns 500 and logs errors. |
| `GET /oom` | Leaks memory in a background thread until the 256Mi container limit kills the container (`OOMKilled`, exit 137). The pod then restarts. |
| `GET /simulate-error` | Single request returns 500 with a structured error log. |

`/oom` has a safety cap (`OOM_CAP_MB`, default 4096) so running it outside the cluster cannot exhaust a laptop's RAM.

## How the evals work

- Each scenario in `evals/scenarios.yaml` (OOMKilled after rollout, 5xx from DB pool exhaustion, CPU throttling, CrashLoopBackOff, CoreDNS failures, node DiskPressure) contains canned Prometheus/Loki outputs and the expected root cause.
- The real agent and real LLM run against an in-process fake MCP server that exposes the same tool names as `mcp-grafana`, so runs are reproducible without a cluster.
- Checks per scenario: the agent actually queried data; every executed PromQL/LogQL query is syntactically valid; root cause contains expected keywords; a Haiku judge scores diagnosis accuracy and fix quality (1–5, pass ≥ 4).

## Production trade-offs

- **Context-window limits on large log volumes.** Raw logs do not fit in the context window (and cost tokens). The agent should aggregate server-side (`count_over_time`, `topk`, `| json | level="error"`), query narrow time windows and cap `limit`. Next step: truncate/sample tool results in the MCP layer and let the agent drill down iteratively instead of dumping logs.
- **Read-only guardrails.** Triage needs no write access. Use a Grafana service account with the Viewer role, scoped to the needed datasources, and run `mcp-grafana` with write tools disabled. Remediation is only *recommended*, never executed; a human (or a separate, approval-gated workflow) acts on it.
- **Cost vs. latency.** Default model is `claude-haiku-5-5` with a ~6 tool-call budget: a run costs well under a cent and finishes in seconds. Escalating to Sonnet for ambiguous incidents improves reasoning but costs more per run and adds latency; the token and latency panels in the dashboard make this trade-off measurable.
- **Non-determinism.** LLM output varies between runs; evals use a score threshold rather than exact matches, and the judge model is itself an approximation – spot-check failures manually.
