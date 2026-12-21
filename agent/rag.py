"""Runbook retrieval with LlamaIndex: the only module that imports it.

Embeddings run locally (fastembed/ONNX), so retrieval costs nothing, needs no API key and
stays out of the LLM budget. The corpus is a handful of markdown files, so the index is built
in memory at first use; at larger scale this would move to a persistent vector store.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.embeddings.fastembed import FastEmbedEmbedding

RUNBOOK_DIR = Path(__file__).resolve().parent.parent / "runbooks"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"


@dataclass(frozen=True)
class Chunk:
    source: str  # runbook file name, e.g. "oom-killed.md"; what the report cites
    text: str
    score: float


def build_index(
    directory: Path = RUNBOOK_DIR, embed_model: BaseEmbedding | None = None
) -> VectorStoreIndex:
    docs = SimpleDirectoryReader(str(directory), required_exts=[".md"]).load_data()
    return VectorStoreIndex.from_documents(
        docs, embed_model=embed_model or FastEmbedEmbedding(model_name=EMBED_MODEL)
    )


@lru_cache(maxsize=1)
def default_index() -> VectorStoreIndex:
    return build_index()


def retrieve(query: str, k: int = 3, index: VectorStoreIndex | None = None) -> list[Chunk]:
    retriever = (index or default_index()).as_retriever(similarity_top_k=k)
    return [
        Chunk(
            source=str(hit.node.metadata["file_name"]),
            text=hit.node.get_content(),
            score=hit.score or 0.0,
        )
        for hit in retriever.retrieve(query)
    ]
