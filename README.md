# KubeTriage Agent

Autonomous incident triage for Kubernetes, with the agent itself fully observable.

1. **AI for observability** – an LLM agent queries live Prometheus metrics and Loki logs in Grafana Cloud through the official [`grafana/mcp-grafana`](https://github.com/grafana/mcp-grafana) MCP server and returns a structured root-cause report. Remediation advice is grounded in markdown runbooks retrieved with LlamaIndex (RAG) and cited in the report.
2. **Observability for AI** – OpenTelemetry/OpenLLMetry traces every LLM call, MCP tool call, token count and latency into Grafana Cloud Tempo.
3. **Evals** – a `pytest` suite replays six incident scenarios against the agent and grades it (LLM-as-a-judge + deterministic PromQL/LogQL syntax checks, runbook retrieval and citation checks).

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
    agent -- "search_runbooks" --> rag["LlamaIndex<br/>local embeddings · runbooks/"]
    agent -- "LLM / tool spans (OpenLLMetry)" --> gc
    evals["pytest evals<br/>mocked MCP + LLM judge"] -- runs --> agent
```

The agent runs on your machine and exports its own traces straight to Grafana Cloud. Only the cluster telemetry goes through Alloy.

## Screenshots

Both are provisioned by Terraform.

Dashboard: demo-app 5xx ratio and latency, plus the triage agent's token usage, latency, tool calls and tool-call errors (from OpenLLMetry spans in Tempo).

![Grafana dashboard](docs/Dashboard.png)

Alert rule `demo-app high 5xx error rate`: state history showing Normal → Pending → Alerting → Normal around the injected error spikes.

![Grafana alert rule history](docs/Alerts.png)

## Repository layout

| Path | Purpose |
|---|---|
| `demo-app/` | FastAPI service with OTel metrics, JSON logs and fault-injection endpoints |
| `agent/` | Triage agent, MCP client setup, runbook retrieval (`rag.py`), OpenTelemetry instrumentation |
| `runbooks/` | Remediation playbooks (markdown), the RAG corpus |
| `evals/` | Golden scenarios (`scenarios.yaml`), eval runner, PromQL/LogQL validator |
| `tests/` | Fast unit tests (mocked MCP/LLM, no API spend) |
| `infra/k8s/` | kind config and Kubernetes manifests for `demo-app` |
| `infra/otel-collector/` | Grafana Alloy (the OTel collector stage): Helm values and the Grafana Cloud credentials Secret |
| `infra/terraform/` | Grafana dashboard + alert rule (`grafana/grafana` provider) |
| `scripts/` | `run_demo.sh` end-to-end chaos + triage demo |

## Quickstart

Prerequisites: Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Docker, [`kind`](https://kind.sigs.k8s.io/), `kubectl`, Helm, Terraform, a Grafana Cloud stack and an Anthropic API key.

```bash
uv sync --all-extras                  # install dependencies
cp .env.example .env                  # fill in ANTHROPIC_API_KEY, GRAFANA_*, OTEL_*
```

Two Grafana service account tokens are used: `GRAFANA_SERVICE_ACCOUNT_TOKEN` (Viewer role, read-only, for the agent via `mcp-grafana`) and `GRAFANA_SERVICE_ACCOUNT_TOKEN_TERRAFORM` (with permission to create dashboards and alert rules, for Terraform only).

### Run the demo on a local kind cluster

`demo-app` sends OTLP to Grafana Alloy in the `monitoring` namespace, which also scrapes kube-state-metrics and cAdvisor, then forwards everything to Grafana Cloud.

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
export TF_VAR_grafana_service_account_token="$GRAFANA_SERVICE_ACCOUNT_TOKEN_TERRAFORM"
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform apply

# 6. Chaos + triage (pick a failure mode)
./scripts/run_demo.sh error-spike   # 60 s of 500s on /work, wait 15 s, run the agent (default)
./scripts/run_demo.sh oom           # leak memory until OOMKilled, wait 45 s, run the agent
```

Tear down with `kind delete cluster --name kube-triage`. The script honours `DEMO_APP_URL`, `DEMO_REQUESTS`, `DEMO_WAIT_SECONDS`. The failure-mode endpoints (`/error-spike`, `/oom`, `/simulate-error`) are documented in [`demo-app/README.md`](demo-app/README.md).

To run the agent alone against data that is already in Grafana Cloud:

```bash
set -a; source .env; set +a
uv run python -m agent.main --incident "High 5xx error rate on demo-app"
```

### Checks

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy agent evals tests demo-app/app
uv run pytest tests/      # free unit tests
uv run pytest evals/      # paid: ~6 Haiku runs + 6 judge calls
uv run pytest evals/test_retrieval.py   # free: runbook retrieval only (local embeddings)
```

Evals are skipped automatically when `ANTHROPIC_API_KEY` is unset. CI (`.github/workflows/ci.yml`) runs `ruff check`, `ruff format --check`, `mypy`, `pytest tests/`, `terraform fmt -check` and `terraform validate` on every push, never the paid evals.

## How the evals work

- Each scenario in `evals/scenarios.yaml` (OOMKilled after rollout, 5xx from DB pool exhaustion, CPU throttling, CrashLoopBackOff, CoreDNS failures, node DiskPressure) contains canned Prometheus/Loki outputs and the expected root cause.
- The real agent and real LLM run against an in-process fake MCP server that exposes the same tool names as `mcp-grafana`, so runs are reproducible without a cluster.
- Checks per scenario: the agent actually queried data; every executed PromQL/LogQL query is syntactically valid; root cause contains expected keywords; a Haiku judge scores diagnosis accuracy and fix quality (1–5, pass ≥ 4).

- **Retrieval eval** (`evals/test_retrieval.py`, free): for each scenario, the ground-truth root cause is used as the query and the `expected_runbook` must rank first. All six pass.
- **Grounding checks** (in the paid eval): every cited `sources` entry is a real file in `runbooks/` (no invented sources), and the expected runbook is among them.

## Design decisions

The reasoning behind the main choices is in [DESIGN.md](DESIGN.md). In short:

- **pydantic-ai** for a single-agent tool loop with typed output; if the workflow grows approval steps or hand-offs, LangGraph would wrap it rather than replace it.
- **`mcp-grafana` over MCP**, restricted to a seven-tool read-only allowlist.
- **OpenLLMetry plus explicit spans** for the agent's own traces; **Alloy** for cluster telemetry.
- **Replay evals** with deterministic checks before an LLM judge.
- **LlamaIndex RAG** for runbook-based remediation, with local embeddings and checked citations.

## Results

**Eval suite** (`uv run pytest evals/`): real Haiku agent, Haiku judge, six replayed scenarios. A scenario passes when the root cause contains an expected keyword and both judge scores are at least 4 of 5. Scores are diagnosis / fix, as seen in six runs with runbook retrieval enabled (identical in every run unless noted):

| Scenario | Diagnosis / fix | Result |
|---|---|---|
| oomkilled-after-rollout | 5 / 5 | pass |
| http-500-db-pool-exhaustion | 5 / 5 | pass |
| cpu-throttling | 5 / 4 (twice 5 / 5) | pass |
| crashloopbackoff-bad-config | 5 / 5 | pass |
| coredns-resolution-failures | 4 / 4 (once 3 / 4, once 5 / 4) | pass in 5 of 6 runs |
| node-disk-pressure | 5 / 5 (once 5 / 4) | pass |

The six runs passed 6, 6, 6, 6, 5 and 6 of 6, and every report cited only existing runbooks and included the expected one. `coredns-resolution-failures` is the flaky scenario: it failed once, when the agent blamed an upstream resolver at 10.96.0.1 (the Kubernetes API service IP, so unsupported by the data) and did not check CoreDNS pod readiness. The same pattern kept its other runs at 4 / 4. Elsewhere the 4s on fix quality are remediations the judge found generic or hedged. The diagnoses were correct in every other case. Treat the judge as a noisy signal, not a precise score.

**Live runs** (kind cluster, Grafana Cloud):
- `error-spike`: the agent identifies the 500s on `/work` and cites the matching Loki error lines (confidence 0.6–0.7).
- `oom`: the agent identifies the `/oom` memory leak as the cause of the OOMKills and restarts, using the OOMKilled termination reason, the 256 MiB limit, restart counts and the app's `allocated_mb` logs (confidence 0.8 in two of three runs). In the third run the agent filtered the logs with only `|= "error"`, matched stale `ErrorSpike` lines instead of the leak's log lines, and reported an inconclusive cause with confidence 0.35. The memory peak before each kill is not measured directly, because Alloy scrapes cAdvisor at its default interval, which is longer than the ramp.

## Production trade-offs

- **Context-window limits on large log volumes.** Raw logs do not fit in the context window (and cost tokens). The agent should aggregate server-side (`count_over_time`, `topk`, `| json | level="error"`), query narrow time windows and cap `limit`. Next step: truncate/sample tool results in the MCP layer and let the agent drill down iteratively instead of dumping logs.
- **Read-only guardrails.** Triage needs no write access, so the agent only gets a read-only tool allowlist (see [DESIGN.md](DESIGN.md)). As defence in depth, use a Grafana service account with the Viewer role, scoped to the needed datasources. Remediation is only *recommended*, never executed; a human (or a separate, approval-gated workflow) acts on it.
- **Cost vs. latency.** Default model is `claude-haiku-5-5`, prompted to use at most ~6 tool calls. Three live runs against a running error spike used 4–5 model requests and 45k–62k total tokens. That is a small sample, so treat it as a range, not a benchmark. The $0.01-per-run target has not been verified and may not be met. Prompt caching of the tool definitions is the next cost lever, and incidents that need traces or dashboards would require widening the tool allowlist. Escalating to Sonnet would cost more per run; the token and latency panels in the dashboard make this trade-off measurable.
- **Non-determinism.** LLM output varies between runs; evals use a score threshold rather than exact matches, and the judge model is itself an approximation – spot-check failures manually.

## Limitations

- **Local demo only.** kind, NodePort, a single replica and no hardening. The cAdvisor scrape skips certificate verification because kind's kubelet uses a self-signed certificate.
- **Peak memory.** Short memory ramps can fall between samples. OOM diagnosis relies on the OOMKilled reason and app logs.
- **`/oom` is a real memory-eating endpoint.** It is capped by `OOM_CAP_MB` (default 4096) and should only run in a disposable demo cluster.
- **Retrieval eval is easy.** Queries are the ground-truth root causes and the corpus has six distinct runbooks, so top-1 accuracy is expected to be high. It guards against regressions in chunking or embedding choices; it is not a measure of retrieval quality on a real corpus.
