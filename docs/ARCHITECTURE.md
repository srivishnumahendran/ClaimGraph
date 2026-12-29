# Architecture

```
browser ── /claimgraph/ ──> app (FastAPI: API + built React page)
                             │  runs investigations (LangGraph) ──> model server (off by default)
                             ▼
                        PostgreSQL + pgvector  <── worker (Prefect ingestion flow, clean-up)
```

Three long-running containers share one image and one database. `migrate` runs once at start-up. It
applies migrations and loads the demo collection.

## What each component does

| Component | What it does here | Where |
|---|---|---|
| React + TypeScript | The whole interface. No UI, state or graph library | `frontend/src/` |
| FastAPI | API, sessions, access checks and the built page, under one base path | `backend/claimgraph/api.py` |
| PostgreSQL | Everything durable: files, text, chunks, job queue, answers, sessions | `backend/migrations/` |
| pgvector | Stores 384-dimension vectors and computes exact cosine distance | `retrieval.py` |
| ONNX Runtime + tokenizers | Runs `BAAI/bge-small-en-v1.5` on the CPU, in the app (queries) and the worker (documents) | `embeddings.py` |
| Prefect | Runs each ingestion attempt as a flow of five tasks, with retries, timeouts and recorded states | `ingestion.py` |
| LangGraph | The state machine for one investigation: investigate, act, check, conclude | `agent/graph.py` |
| MCP | One read-only tool, `inspect_passage`. The agent calls it through an in-process MCP client | `mcp_server.py` |
| Anthropic SDK | The only model integration. Tested with a local Ollama server, never with Claude | `agent/provider.py` |
| Alembic | Schema migrations. SQLAlchemy is installed for Alembic only; queries are plain SQL | `backend/migrations/` |

## Decisions

- **PostgreSQL stores uploaded files.** Uploads are at most 8 MB, so one backup covers everything,
  and deleting a document cannot leave files behind.
- **PostgreSQL is the durable job queue; Prefect is the runner.** Prefect starts a temporary local API
  inside the worker, with its state in the container's temporary storage. There is no Prefect account
  or server to operate. If that state is lost, no work is lost, because jobs live in PostgreSQL.
- **Exact vector search, no approximate index.** Every search is filtered to one collection and a
  list of versions. At this size an exact scan is fast and never misses a match. If one collection grows
  past roughly 50,000 chunks, measure again and consider an HNSW index.
- **Citations point to a version and character offsets,** not to a chunk. Re-indexing with other
  settings does not break them.
- **The evidence graph is a view of the citation rows.** It is not a graph database, a trained
  model or causal inference.
- **Investigations run in the app process,** one at a time by default. One app process is assumed. A restart marks
  unfinished runs as interrupted, and the user can ask again.
- **No Redis, separate vector database, graph database or Kubernetes.** Nothing here needs them.

## Request limits and trust boundaries

- Every query that touches documents joins `collections` and applies one visibility rule, defined in
  `access.py`: your own session, or the shared demo.
- Document text enters the model only as tool results. It is never placed in the system prompt.
- The model can call four functions. None accepts a path, URL, command, session or collection id.
- The worker and database have no internet access. Only the app can reach the model provider.
- PDF parsing runs in a child process with memory, CPU and time limits.
