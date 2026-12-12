# Project: KubeTriage Agent (Autonomous Incident Triage + AI Observability)

## Goal & Context
Build a compact, production-minded reference project demonstrating:
1. **AI for Observability**: An autonomous incident-triage agent that queries live Prometheus metrics and Loki logs from Grafana Cloud via the official `grafana/mcp-grafana` MCP server to diagnose Kubernetes incidents.
2. **Observability for AI**: Full OpenTelemetry tracing (OpenLLMetry) of the agent's LLM calls, tool invocations, token usage, and latency exported to Grafana Cloud Tempo.
3. **Evaluation Pipeline**: Automated `pytest` eval suite verifying root-cause accuracy and PromQL/LogQL validity.

## Tech Stack & Standards
- **Python**: 3.12+, managed with `uv` (preferred) or `pip` + `venv`. Strict type hints (`mypy` / `ruff`).
- **Agent Framework**: `pydantic-ai` or `langgraph` (keep it minimal, < 250 lines of core agent logic).
- **MCP Integration**: Connect to `grafana/mcp-grafana` via stdio or SSE using environment variables (`GRAFANA_URL`, `GRAFANA_SERVICE_ACCOUNT_TOKEN`).
- **Observability**: OpenTelemetry SDK (`opentelemetry-exporter-otlp`) + `traceloop-sdk` (OpenLLMetry) sending traces to Grafana Cloud OTLP endpoint.
- **Infrastructure**: Local Kubernetes (`kind`), a lightweight Python FastAPI `demo-app` with deliberate `/oom` and `/error-spike` failure modes, and Terraform (`infra/terraform/`) managing Grafana Cloud alert rules & dashboards.

## Repository Structure
- `infra/`: `kind-config.yaml`, OTel Collector Helm/manifest config, and Terraform files for Grafana Cloud.
- `demo-app/`: Simple FastAPI service emitting Prometheus metrics & structured JSON logs with fault-injection endpoints.
- `agent/`: Core Python triage agent, MCP client setup, and OpenTelemetry instrumentation.
- `evals/`: Golden dataset (`scenarios.yaml`) + `pytest` evaluation runner (LLM-as-a-Judge).
- `tests/`: Fast unit tests (mocked MCP/LLM calls, no API spend).

## Commands
- Run unit tests (free): `pytest tests/`
- Run AI evals (uses API credits): `pytest evals/`
- Lint & format: `ruff check . && ruff format .`
- Run agent locally: `python -m agent.main --incident "High 5xx error rate on demo-app"`

## Cost & Engineering Guardrails (CRITICAL)
- **Model Selection**: Always default to `claude-haiku-5-5` (or `claude-sonnet-5-5` only for complex reasoning) inside the Python agent code to keep runtime API costs under $0.01 per run.
- **No Secrets in Git**: Never hardcode API keys or Grafana tokens. Always read from `.env` (gitignored) and maintain an up-to-date `.env.example`.
- **Keep It Focused**: Favor clean, readable, idiomatic code over over-engineered abstractions. Every design choice should be easy to justify and explain in a senior-level design review.
