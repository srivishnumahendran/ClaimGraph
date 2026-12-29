# ClaimGraph

Upload versioned documents, ask questions or check claims, and see the exact passages behind each answer.

ClaimGraph is a source-grounded research tool, not a truth detector. Each result carries one of three labels:

- **Supported by the selected sources**
- **Conflicting evidence**
- **Insufficient evidence.** This does not mean that a claim is false.

The label is a model's judgement of the passages it found. It does not prove that every relevant source was examined.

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

You need Docker with Compose and about 1.7 GB of memory for the containers. Search, comparison and the demo library
work straight away. **AI answers are off until you choose a model and switch them on.**

```
cp .env.example .env && chmod 600 .env    # then set POSTGRES_PASSWORD in .env
docker compose up -d --build --wait
open http://127.0.0.1:58280/claimgraph/
```

| AI option | Status | How to switch it on |
|---|---|---|
| Local `qwen3:4b-instruct` through Ollama | Tested. Needs several more GB of memory; the exact amount was not measured | [Local model](docs/LOCAL_MODEL.md) |
| Claude through the Anthropic API | **Never tested with ClaimGraph.** Paid | Set `ANTHROPIC_API_KEY` **and** `CLAIMGRAPH_AI_ENABLED=true` in `.env`, then restart |

A key alone starts nothing. By default, everyone together can ask 10 questions in 24 hours. That limits requests, not
spending, so set a spend limit with the provider before using a paid key.

Keys go in `.env` only, which git ignores. With Claude, questions and the passages found for them are sent to Anthropic. [Privacy and limits](docs/PRIVACY_AND_LIMITS.md) has the details.

## Documentation

| Page | Contents |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Components, what each is for, and decisions |
| [Data model](docs/DATA_MODEL.md) | Collections, versions, provenance, ingestion and "latest" |
| [Retrieval and agent](docs/RETRIEVAL_AND_AGENT.md) | Search, agent limits, citation checks and MCP |
| [Evaluation](docs/EVALUATION.md) | Results, failures and what they do not show |
| [Local model](docs/LOCAL_MODEL.md) | The tested model's exact identity and how to restore it |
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
scripts/check_safe_defaults.sh             # a key alone must not switch AI on
```

Browser journeys are in `frontend/e2e/`. CI uses a scripted model server, never a paid API. Scripted answers
test the workflow, not answer quality.

## How well it works

A small local model (`qwen3:4b-instruct`) was tested on 30 held-out synthetic cases:

- **22/30 passed the automatic checks.** That is not the same as 22 fully correct answers. One that passed says a price
  was "reduced from $9 to $11".
- **57/57 citations matched the stored text.** A review judged that 47 fully support their statement, 9 partly and 1 not.
- **It missed one real conflict** by searching only one document, and labelled the answer "supported".
- **Search found the right passage in the top five** for 29/30 (lexical), 29/30 (semantic) and 30/30 (hybrid).
  These are similar results on a small set and do not show that one method is better.

These results say nothing about Claude, which has not been tested. The test set and the review were made by the AI assistant
that built the project. [Evaluation](docs/EVALUATION.md) lists every failure.

## Two additions beyond the core

| Addition | Accepted when |
|---|---|
| **Unmatched figures.** A number in a statement that is missing from its cited passages is flagged | A wrong price with a valid quotation is flagged, and a right one is not |
| **Evidence export.** Any result downloads as Markdown with its scope, citations, relations and limits | The file holds each quotation with its version and location, and another session gets "not found" |

## Licence

MIT. See [third-party notices](THIRD_PARTY_NOTICES.md).
