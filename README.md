# ClaimGraph

Upload versioned documents, ask questions or check claims, and see the exact passages behind each answer.

ClaimGraph is a source-grounded research tool, not a truth detector. Each result carries one of three labels:

- **Supported by the selected sources**
- **Conflicting evidence**
- **Insufficient evidence.** This does not mean that a claim is false.

A newer document is not treated as more authoritative than an older one.

**Live demo:** not deployed yet.

## What it does

- Organises text PDFs, Markdown and plain text into collections, with immutable versions.
- Answers questions with citations that open the stored passage in context, with version and page or lines.
- Checks a claim against the documents and versions you select.
- Compares two versions with exact before and after text. A model's explanation is labelled as
  interpretation and must cite both versions.
- Shows claims and passages as a graph, with the same content as a list.
- Shows the steps the agent took: searches, passages read, time and tokens.

A synthetic demo about a fictional service, *Kestrel Relay*, is included, so no upload is needed.

**Not supported:** scanned PDFs (they get a clear message), Office files, web pages, accounts and sharing.

## Run it

You need Docker with Compose, about 1.7 GB of memory for the containers, and an Anthropic API key for the
AI features. Search, comparison and the demo library work without a key.

```
cp .env.example .env && chmod 600 .env    # then edit .env: POSTGRES_PASSWORD, ANTHROPIC_API_KEY
docker compose up -d --build --wait
open http://127.0.0.1:58280/claimgraph/
```

Keys go in `.env` only, which git ignores. Questions and the passages found for them are sent to the model
provider. [Privacy and limits](docs/PRIVACY_AND_LIMITS.md) has the details.

## Documentation

| Page | Contents |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Components, what each is for, and decisions |
| [Data model](docs/DATA_MODEL.md) | Collections, versions, provenance, ingestion and "latest" |
| [Retrieval and agent](docs/RETRIEVAL_AND_AGENT.md) | Search, agent limits, citation checks and MCP |
| [Evaluation](docs/EVALUATION.md) | Results, failures and what they do not show |
| [Privacy and limits](docs/PRIVACY_AND_LIMITS.md) | What is sent, stored and deleted |
| [Operations](docs/OPERATIONS.md) | Settings, backup, future deployment and rollback |
| [Resource requirements](docs/RESOURCE_REQUIREMENTS.md) | Measured memory, CPU, storage and cost assumptions |
| [Tool register](docs/TOOLS.md) | Every tool and library, and why it is here |

## Development

```
python3.12 -m venv backend/.venv
backend/.venv/bin/pip install --only-binary :all: -r backend/requirements-dev.txt
scripts/fetch_model.sh                     # embedding model, 133 MB, checksum verified
docker run -d --name claimgraph-dev-db -p 127.0.0.1:55439:5432 -e POSTGRES_USER=claimgraph \
  -e POSTGRES_PASSWORD=claimgraph -e POSTGRES_DB=claimgraph pgvector/pgvector:pg17
scripts/test_backend.sh                    # backend tests, in four parallel groups
(cd frontend && npm ci && npm test && npm run build)
scripts/check_stack.sh                     # container checks on a disposable stack
```

Browser journeys are in `frontend/e2e/`. CI uses a scripted model server, never a paid API. Scripted answers
test the workflow, not answer quality.

## How well it works

On 30 held-out synthetic cases, a small local model (`qwen3:4b-instruct`) answered 22 correctly, and all 57 of its
citations matched the stored text. Claude, the default model, has not been tested yet. The test set is small and was written by the
AI assistant that built the project. [Evaluation](docs/EVALUATION.md) lists every failure.

## Two additions beyond the core

| Addition | Accepted when |
|---|---|
| **Unmatched figures.** A number in a statement that is missing from its cited passages is flagged | A wrong price with a valid quotation is flagged, and a right one is not |
| **Evidence export.** Any result downloads as Markdown with its scope, citations, relations and limits | The file holds each quotation with its version and location, and another session gets "not found" |

## Licence

MIT. See [third-party notices](THIRD_PARTY_NOTICES.md).
