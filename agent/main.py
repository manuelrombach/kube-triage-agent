"""KubeTriage agent: diagnoses incidents by querying Prometheus/Loki through mcp-grafana."""

import argparse
import asyncio
import os
import sys

from dotenv import load_dotenv
from fastmcp.client import Client
from fastmcp.client.transports import StdioTransport
from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset

from agent.rag import Chunk, retrieve
from agent.telemetry import init_tracing, traced_tool_call, tracer

DEFAULT_MODEL = "claude-haiku-5-5"  # cheap default, see CLAUDE.md cost guardrails

# Read-only tools the triage loop needs: what fired, what data exists, metrics, logs.
# mcp-grafana exposes ~80 tools; their definitions are sent with every model request, so
# exposing all of them dominated the token cost.
ALLOWED_TOOLS = frozenset(
    {
        "alerting_rules_read",  # which alert fired (read-only twin of alerting_rules_write)
        "list_datasources",
        "list_prometheus_metric_names",
        "query_prometheus",
        "list_loki_label_names",  # discover log labels instead of guessing a stream selector
        "list_loki_label_values",
        "query_loki_logs",
    }
)

SYSTEM_PROMPT = """You are an SRE incident-triage agent for a Kubernetes cluster.
Use the Grafana tools to investigate: find the Prometheus and Loki datasources, run PromQL
for metrics (error rate, latency, restarts, memory) and LogQL for logs around the incident.
Keep investigations short (at most ~6 tool calls). Base every claim on evidence you queried;
include the exact PromQL/LogQL queries you ran. If evidence is insufficient, say so and lower
confidence.

Known telemetry names (demo-app exports OpenTelemetry metrics and logs, it is NOT scraped
via /metrics, so do not assume Prometheus-client names such as http_requests_total):
- HTTP metrics: http_server_duration_milliseconds_count with labels service_name="demo-app"
  and http_status_code (e.g. sum by (http_status_code) (rate(...)) for the 5xx ratio).
- Logs: {service_name="demo-app"}; error lines carry error_type (e.g. ErrorSpike).
- Kubernetes metrics (labels pod, container, namespace): kube_pod_container_status_restarts_total,
  kube_pod_container_status_last_terminated_reason{reason="OOMKilled"} (the direct OOM signal),
  kube_pod_container_resource_limits{resource="memory"}, container_memory_working_set_bytes.
If a metric query returns no series, call list_prometheus_metric_names with a regex to find
the real name, then retry once. If a log query returns nothing, call list_loki_label_names /
list_loki_label_values to find the real stream labels. Do not guess repeatedly.
To see which alert fired, call alerting_rules_read with operation "list" and states ["firing"].

Once the evidence points to a root cause, call search_runbooks once with a short description of
that diagnosis. Base the remediation on the retrieved runbook text, and list the runbook file
names you used in `sources`. Never cite a runbook you did not retrieve; leave `sources` empty
if nothing relevant came back.

Triage playbook (check in this order, stop when the evidence is clear):
- Latency up but no 5xx and no restarts: check CPU throttling first
  (container_cpu_cfs_throttled_periods_total / container_cpu_cfs_periods_total), then
  connection-pool timeouts and slow downstream calls in the logs.
- CrashLoopBackOff: read the exception in the last log lines (missing env/config is common).
- Name-resolution errors: check CoreDNS errors and pod readiness.
- Restarts or OOM: check the OOMKilled reason and the memory limit.

Pods restart, so an instant query shows the state after the last restart, not the failure.
For restarts, OOM kills and memory, use range queries (queryType "range") over the incident
window (e.g. last 1h) to see the peak before each kill."""


class TriageReport(BaseModel):
    root_cause: str = Field(description="Most likely root cause, one or two sentences")
    evidence: list[str] = Field(description="Observations from metrics/logs supporting it")
    queries: list[str] = Field(description="PromQL/LogQL queries that were executed")
    remediation: str = Field(description="Recommended next step, grounded in the runbook")
    sources: list[str] = Field(
        default_factory=list, description="Runbook file names the remediation is based on"
    )
    confidence: float = Field(ge=0, le=1)


def grafana_toolset() -> MCPToolset:
    """Spawn the official mcp-grafana server over stdio (needs `uvx`)."""
    env = {
        "GRAFANA_URL": os.environ["GRAFANA_URL"],
        "GRAFANA_SERVICE_ACCOUNT_TOKEN": os.environ["GRAFANA_SERVICE_ACCOUNT_TOKEN"],
    }
    transport = StdioTransport(command="uvx", args=["mcp-grafana"], env=env)
    return MCPToolset(Client(transport), process_tool_call=traced_tool_call)


def _is_allowed(ctx: RunContext[None], tool_def: ToolDefinition) -> bool:
    return tool_def.name in ALLOWED_TOOLS


def build_agent(
    toolset: AbstractToolset[None], model: str | None = None
) -> Agent[None, TriageReport]:
    model_name = model or os.getenv("AGENT_MODEL", DEFAULT_MODEL)
    agent = Agent(
        f"anthropic:{model_name}",
        instructions=SYSTEM_PROMPT,
        output_type=TriageReport,
        toolsets=[toolset.filtered(_is_allowed)],
    )

    @agent.tool_plain
    def search_runbooks(query: str) -> list[Chunk]:
        """Find remediation runbooks matching a diagnosed failure mode (local vector search)."""
        with tracer.start_as_current_span("rag.search_runbooks") as span:
            span.set_attribute("rag.query", query)
            chunks = retrieve(query)
            span.set_attribute("rag.sources", [c.source for c in chunks])
            return chunks

    return agent


async def triage(agent: Agent[None, TriageReport], incident: str) -> TriageReport:
    with tracer.start_as_current_span("triage") as span:
        span.set_attribute("incident", incident)
        result = await agent.run(f"Incident: {incident}")
        usage = result.usage
        span.set_attribute("llm.total_tokens", usage.total_tokens or 0)
        span.set_attribute("llm.requests", usage.requests)
        return result.output


async def run(incident: str) -> TriageReport:
    return await triage(build_agent(grafana_toolset()), incident)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="KubeTriage incident triage agent")
    parser.add_argument("--incident", required=True, help="Incident description")
    args = parser.parse_args()
    init_tracing()
    try:
        report = asyncio.run(run(args.incident))
    except KeyError as missing:
        sys.exit(f"Missing environment variable: {missing}")
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
