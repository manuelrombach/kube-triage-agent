"""Retrieval eval: does the runbook index surface the right runbook for each scenario?

Free (local embeddings, no LLM): the query is the scenario's ground-truth root cause, i.e. what
a correct diagnosis would ask for. Downloads the small embedding model on first run.
`uv run pytest evals/test_retrieval.py`
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from agent.rag import retrieve

K = 3
SCENARIOS: list[dict[str, Any]] = yaml.safe_load(
    (Path(__file__).parent / "scenarios.yaml").read_text()
)["scenarios"]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_expected_runbook_is_top_ranked(scenario: dict[str, Any]) -> None:
    hits = [c.source for c in retrieve(scenario["expected_root_cause"], k=K)]
    assert hits[0] == scenario["expected_runbook"], f"top-{K} was {hits}"
