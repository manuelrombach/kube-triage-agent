# Design decisions

Each choice: what, why, and what would change at scale. Cost numbers and known limits are in the
README under "Production trade-offs" and "Limitations".

## Agent and tools

- **pydantic-ai.** A short single-agent tool loop with a typed result: `output_type=TriageReport`
  gives validated output with no graph to maintain, and `FunctionModel` / `agent.override` let unit
  tests script the LLM for free. Approval steps, retries across tools or human hand-off would
  favour LangGraph's explicit state graph (wrapping the existing agent as a node).
- **MCP (`mcp-grafana`) instead of the Grafana API.** The server already implements datasource
  lookup, PromQL/LogQL queries and alert-rule reads with tested schemas, and the agent stays
  portable to other MCP backends. It runs over stdio as a local subprocess; a shared deployment
  would use the SSE/HTTP transport behind its own authentication.
- **Seven-tool read-only allowlist.** Triage needs no write access, and the full server's ~80 tool
  definitions dominated token cost. The allowlist is tuned to this demo.

## Observability of the agent

- **OpenLLMetry plus explicit spans.** Auto-instrumentation covers the Anthropic SDK (model,
  latency, tokens); explicit `triage`, `mcp.tool` and `rag.search_runbooks` spans add tool
  arguments, errors and the incident. The MCP auto-instrumentor is blocked because it targets an
  API the installed `mcp` no longer exports (see `agent/telemetry.py`).
- **Alloy for cluster telemetry, direct export for the agent.** Alloy collects demo-app telemetry
  and scrapes kube-state-metrics and cAdvisor, keeping credentials in one cluster Secret. The agent
  runs outside the cluster, so it exports straight to Grafana Cloud.

## Evals

- **Replay against an in-process fake MCP server.** Real tool and argument names with canned
  outputs make runs reproducible and cover failures that are hard to trigger on demand (CPU
  throttling, DNS, disk pressure). Canned data is easier than live data, so the README also shows
  live runs on the kind cluster.
- **Deterministic checks before the LLM judge.** Query-syntax and keyword checks are cheap; the
  judge only scores diagnosis and fix (1-5, pass at 4). The judge is the same model family as the
  agent and may favour its phrasing; a different or stronger judge and human spot checks would
  reduce that bias.

## Runbook retrieval (RAG)

- **RAG for remediation, MCP for diagnosis.** Live state comes from Grafana, static team knowledge
  from runbooks. The prompt orders the steps (diagnose, then `search_runbooks` once) so a stale
  document cannot override fresh evidence.
- **LlamaIndex only as the retriever.** `agent/rag.py` is the single LlamaIndex import, exposed as
  one tool; the agent loop stays in pydantic-ai.
- **Local embeddings (fastembed, `bge-small-en-v1.5`).** Anthropic has no embeddings API. A local
  model adds no cost or secret and makes the retrieval eval free and deterministic.
- **In-memory index.** Six short runbooks do not need a vector database. At scale: a persistent
  store, incremental indexing and metadata filters (service, severity).
- **Citations are checked, not trusted.** `sources` must be real files and the eval asserts it.
  Runbook text is untrusted model input, like log lines, which is another reason tools are
  read-only.
