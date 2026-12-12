"""Eval suite: run the real agent (real LLM) against replayed Grafana MCP responses.

Each scenario gets (1) deterministic checks on the PromQL/LogQL the agent actually executed and
(2) an LLM-as-a-judge score (1-5) for diagnosis accuracy and fix quality.
Costs API credits: `uv run pytest evals/`.
"""

import os
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from dotenv import load_dotenv
from fastmcp import FastMCP
from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.mcp import MCPToolset

from agent.main import TriageReport, build_agent, triage
from agent.telemetry import traced_tool_call
from evals.promql_validate import logql_errors, promql_errors

load_dotenv()

JUDGE_MODEL = "claude-haiku-5-5"
MIN_SCORE = 4
SCENARIOS: list[dict[str, Any]] = yaml.safe_load(
    (Path(__file__).parent / "scenarios.yaml").read_text()
)["scenarios"]

pytestmark = pytest.mark.skipif(
    not os.getenv("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set (evals spend credits)"
)


class Verdict(BaseModel):
    diagnosis_score: int = Field(ge=1, le=5, description="Does the root cause match the truth?")
    fix_score: int = Field(ge=1, le=5, description="Is the remediation correct and actionable?")
    reasoning: str


class Recorder:
    """Collects every query the agent sent through the fake MCP server."""

    def __init__(self) -> None:
        self.promql: list[str] = []
        self.logql: list[str] = []


def _replay(rules: list[dict[str, str]], query: str) -> str:
    for rule in rules:
        if re.search(rule["match"], query, re.IGNORECASE):
            return rule["output"]
    return '{"result":[]}'


def fake_grafana(scenario: dict[str, Any], rec: Recorder) -> FastMCP:
    """In-process stand-in for mcp-grafana, using its real tool names and argument names."""
    server = FastMCP("fake-grafana")

    @server.tool
    def list_datasources(type: str | None = None) -> str:  # noqa: A002
        """List Grafana datasources, optionally filtered by type (prometheus, loki)."""
        return (
            '[{"uid":"prom","name":"grafanacloud-prom","type":"prometheus"},'
            '{"uid":"loki","name":"grafanacloud-logs","type":"loki"}]'
        )

    @server.tool
    def query_prometheus(datasourceUid: str, expr: str, startTime: str = "now") -> str:
        """Run a PromQL instant query against a Prometheus datasource."""
        rec.promql.append(expr)
        return _replay(scenario["prometheus"], expr)

    @server.tool
    def query_loki_logs(datasourceUid: str, logql: str, limit: int = 100) -> str:
        """Run a LogQL query against a Loki datasource and return log lines."""
        rec.logql.append(logql)
        return _replay(scenario["loki"], logql)

    return server


def build_judge() -> Agent[None, Verdict]:
    return Agent(
        f"anthropic:{JUDGE_MODEL}",
        output_type=Verdict,
        instructions=(
            "You grade an SRE triage report against the ground truth. Score 1-5 each: "
            "diagnosis_score (5 = same root cause, 1 = wrong or missing) and fix_score "
            "(5 = correct, specific, actionable remediation; 1 = harmful or irrelevant). "
            "Judge meaning, not wording. Be strict about unsupported claims."
        ),
    )


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
async def test_scenario(scenario: dict[str, Any]) -> None:
    rec = Recorder()
    toolset = MCPToolset(fake_grafana(scenario, rec), process_tool_call=traced_tool_call)
    report: TriageReport = await triage(build_agent(toolset), scenario["incident"])

    # 1. Deterministic: the agent actually queried data, and every query is syntactically valid.
    assert rec.promql or rec.logql, "agent answered without querying any data"
    errors = [f"PromQL {q!r}: {e}" for q in rec.promql for e in promql_errors(q)]
    errors += [f"LogQL {q!r}: {e}" for q in rec.logql for e in logql_errors(q)]
    assert not errors, "invalid queries:\n" + "\n".join(errors)

    # 2. Cheap keyword sanity check (every any-of group must hit the root cause).
    cause = report.root_cause.lower()
    for group in scenario["expected_keywords"]:
        assert any(k in cause for k in group), f"root cause misses any of {group}: {cause!r}"

    # 3. LLM-as-a-judge.
    prompt = (
        f"Incident: {scenario['incident']}\n"
        f"TRUE root cause: {scenario['expected_root_cause']}\n"
        f"Expected fix: {scenario['expected_fix']}\n\n"
        f"Agent report:\n{report.model_dump_json(indent=2)}"
    )
    verdict = (await build_judge().run(prompt)).output
    print(f"\n[{scenario['id']}] {verdict.model_dump_json()}")
    assert verdict.diagnosis_score >= MIN_SCORE, verdict.reasoning
    assert verdict.fix_score >= MIN_SCORE, verdict.reasoning
