"""Agent logic with a fake in-process MCP server and a scripted LLM (no network, no spend)."""

import pytest
from fastmcp import FastMCP
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent, ModelResponse, ToolCallPart
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent.main import TriageReport, build_agent, triage
from agent.rag import Chunk
from agent.telemetry import traced_tool_call

FAKE_PROMQL = 'sum(rate(http_requests_total{status=~"5.."}[5m]))'

fake_grafana = FastMCP("fake-grafana")
calls: list[dict[str, str]] = []


@fake_grafana.tool
def query_prometheus(expr: str) -> str:
    """Run a PromQL instant query."""
    calls.append({"expr": expr})
    return '{"result": [{"value": [0, "12.5"]}]}'


def scripted_llm(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """First turn: call the Prometheus tool. Second turn: return the final structured report."""
    if len(messages) == 1:
        return ModelResponse(parts=[ToolCallPart("query_prometheus", {"expr": FAKE_PROMQL})])
    output_tool = info.output_tools[0].name
    report = {
        "root_cause": "demo-app returns HTTP 500 on /simulate-error",
        "evidence": ["5xx rate 12.5 req/s"],
        "queries": [FAKE_PROMQL],
        "remediation": "Roll back the faulty release",
        "confidence": 0.8,
    }
    return ModelResponse(parts=[ToolCallPart(output_tool, report)])


@pytest.fixture
def agent() -> Agent[None, TriageReport]:
    calls.clear()
    toolset = MCPToolset(fake_grafana, process_tool_call=traced_tool_call)
    return build_agent(toolset, model="claude-haiku-5-5")


async def test_triage_queries_mcp_and_returns_report(agent: Agent[None, TriageReport]) -> None:
    with agent.override(model=FunctionModel(scripted_llm)):
        report = await triage(agent, "High 5xx error rate on demo-app")

    assert isinstance(report, TriageReport)
    assert "500" in report.root_cause
    assert report.queries == [FAKE_PROMQL]
    assert calls == [{"expr": FAKE_PROMQL}]  # the tool really ran on the MCP server


async def test_tool_call_and_triage_spans_are_emitted(
    agent: Agent[None, TriageReport],
    spans: InMemorySpanExporter,
) -> None:
    with agent.override(model=FunctionModel(scripted_llm)):
        await triage(agent, "High 5xx error rate on demo-app")

    by_name = {s.name: s for s in spans.get_finished_spans()}
    tool_span = by_name["mcp.tool query_prometheus"]
    assert tool_span.attributes is not None
    assert tool_span.attributes["mcp.tool.name"] == "query_prometheus"
    assert "triage" in by_name
    assert by_name["triage"].attributes["incident"] == "High 5xx error rate on demo-app"  # type: ignore[index]


async def test_tool_error_marks_span_failed(spans: InMemorySpanExporter) -> None:
    async def boom(name: str, args: dict[str, object], **_: object) -> str:
        raise RuntimeError("grafana down")

    with pytest.raises(RuntimeError):
        await traced_tool_call(None, boom, "query_loki", {"q": "{}"})  # type: ignore[arg-type]

    (span,) = spans.get_finished_spans()
    assert span.status.status_code.name == "ERROR"


def test_default_model_is_haiku(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENT_MODEL", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    a = build_agent(MCPToolset(fake_grafana))
    assert a.model.model_name == "claude-haiku-5-5"  # type: ignore[union-attr]


def test_allowed_tools_are_read_only() -> None:
    from agent.main import ALLOWED_TOOLS

    assert not [t for t in ALLOWED_TOOLS if "write" in t or t.startswith(("create_", "update_"))]


async def test_search_runbooks_tool_is_called_and_traced(
    agent: Agent[None, TriageReport],
    spans: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chunk = Chunk(source="oom-killed.md", text="raise limit", score=0.9)
    monkeypatch.setattr("agent.main.retrieve", lambda q: [chunk])

    def llm(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(messages) == 1:
            return ModelResponse(parts=[ToolCallPart("search_runbooks", {"query": "OOM kill"})])
        report = {
            "root_cause": "OOMKilled",
            "evidence": [],
            "queries": [],
            "remediation": "raise limit",
            "sources": ["oom-killed.md"],
            "confidence": 0.9,
        }
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, report)])

    with agent.override(model=FunctionModel(llm)):
        report = await triage(agent, "pods restarting")

    assert report.sources == ["oom-killed.md"]
    rag_span = next(s for s in spans.get_finished_spans() if s.name == "rag.search_runbooks")
    assert rag_span.attributes["rag.query"] == "OOM kill"  # type: ignore[index]
