# Tool register

Versions are pinned in `backend/requirements.txt`, `frontend/package-lock.json` and `compose.yaml`.
"Runs in production" means that it executes in a container while the app is in use.

## Runs in production

| Tool | Version | What it does here |
|---|---|---|
| Python | 3.12 | App and worker |
| FastAPI / Uvicorn | 0.165.2 / 0.58.0 | API, sessions and static page |
| PostgreSQL + pgvector | 17, image `pgvector/pgvector:pg17` | All durable data, full-text search, vector distance, job queue |
| psycopg, pgvector (Python) | 3.3.11, 0.5.1 | Database access |
| Alembic, SQLAlchemy | 1.20.1, 2.1.10 | Migrations only |
| LangGraph | 1.3.6 | The investigation state machine and its loop limits |
| Anthropic SDK | 2.25.0 | Model calls. Tested against a local Ollama server, never against Claude |
| MCP Python SDK | 2.4.1 | The `inspect_passage` tool, and the in-process client the agent uses to call it |
| Prefect | 3.9.9 | Runs each ingestion attempt in the worker. No hosted account |
| ONNX Runtime, tokenizers, NumPy | 1.23.2, 1.0.1, 2.5.5 | Embedding on the CPU |
| `BAAI/bge-small-en-v1.5` | revision `5c38ec7c` | Embedding model, 384 dimensions |
| pypdf | 7.4.2 | PDF text, in a limited child process |
| pydantic-settings, python-multipart | 2.16.4, 0.0.37 | Settings and upload parsing |
| React | 19.3.1 | Interface |

## Used to build and check

| Tool | What it does here |
|---|---|
| Docker, Compose | Build and run everything |
| Vite, TypeScript | Build and type-check the interface |
| pytest, Vitest | Backend and layout tests |
| Playwright, axe-core | Browser journeys and accessibility checks |
| Ruff, mypy | Lint and type checks |
| ReportLab | Generates the synthetic PDFs |
| GitHub Actions, gitleaks | CI and secret scanning |
| Ollama | Optional local model server, v0.40.26. Ran `qwen3:4b-instruct` for the recorded live evaluation |

## Not used

No Redis, Celery, Kubernetes, graph database, separate vector database, OCR, web crawler, hosted Prefect,
LangSmith, model training, fine-tuning or graph neural network. `langchain-core` is installed because
LangGraph requires it, and is not used directly.
