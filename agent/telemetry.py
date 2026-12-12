"""OpenLLMetry (traceloop-sdk) setup: LLM calls, token usage and MCP tool calls -> Tempo."""

import os
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.trace import Status, StatusCode
from pydantic_ai import RunContext
from pydantic_ai.mcp import CallToolFunc, ToolResult
from traceloop.sdk import Traceloop
from traceloop.sdk.instruments import Instruments

tracer = trace.get_tracer("kube-triage-agent")


def init_tracing() -> bool:
    """Initialise OpenLLMetry. Reads OTEL_EXPORTER_OTLP_ENDPOINT/HEADERS for the exporter.

    Auto-instruments the Anthropic SDK (model, latency, token usage). The MCP instrumentor
    is blocked: it targets `mcp.client.streamable_http.streamablehttp_client`, which the
    installed `mcp` no longer exports, and our own `mcp.tool` spans cover MCP calls anyway.
    Returns False when no endpoint is configured (tracing disabled).
    """
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    Traceloop.init(
        app_name=os.getenv("OTEL_SERVICE_NAME", "kube-triage-agent"),
        exporter=OTLPSpanExporter(),
        disable_batch=False,
        telemetry_enabled=False,  # no usage telemetry to Traceloop
        block_instruments={Instruments.MCP},
    )
    return True


async def traced_tool_call(
    ctx: RunContext[Any], call_tool: CallToolFunc, name: str, args: dict[str, Any]
) -> ToolResult:
    """`process_tool_call` hook: one explicit span per MCP tool call (args + errors)."""
    with tracer.start_as_current_span(f"mcp.tool {name}") as span:
        span.set_attribute("mcp.tool.name", name)
        span.set_attribute("mcp.tool.args", str(args)[:1000])
        try:
            return await call_tool(name, args)
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            raise
