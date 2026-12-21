"""Runbook index and agent wiring, with a mock embedding model (no model download, no spend)."""

from pathlib import Path

from llama_index.core.embeddings import MockEmbedding

from agent.rag import RUNBOOK_DIR, Chunk, build_index, retrieve


def test_every_runbook_is_indexed_and_retrievable() -> None:
    index = build_index(embed_model=MockEmbedding(embed_dim=8))
    names = {p.name for p in RUNBOOK_DIR.glob("*.md")}
    hits = retrieve("anything", k=len(names), index=index)
    assert {c.source for c in hits} == names
    assert all(isinstance(c, Chunk) and c.text for c in hits)


def test_k_limits_results(tmp_path: Path) -> None:
    for i in range(4):
        (tmp_path / f"r{i}.md").write_text(f"# Runbook {i}\nsteps")
    index = build_index(tmp_path, MockEmbedding(embed_dim=8))
    assert len(retrieve("q", k=2, index=index)) == 2
