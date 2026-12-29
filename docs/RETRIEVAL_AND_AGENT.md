# Retrieval and the investigation agent

## Search

- **Lexical:** PostgreSQL full-text search with English stemming. Any query word may match, and
  `ts_rank_cd` orders the results. It does not weigh rare words more heavily, as BM25 would.
- **Semantic:** cosine similarity between `bge-small-en-v1.5` vectors. The document title and section
  heading are embedded with each chunk.
- **Hybrid:** reciprocal rank fusion of the top 30 from each: the sum of `1 / (60 + rank)`.

Collection, session, version and index-settings filters are part of the SQL, so other text is never
fetched. Measured results are in [EVALUATION.md](EVALUATION.md).

## The agent

```
investigate ──> act ──> investigate ...
     └────────> check ──> conclude
                  └─────> investigate   (repair, at most twice)
```

The model chooses each step from four functions:

| Function | Purpose |
|---|---|
| `search_passages` | Lexical, semantic or hybrid search, optionally in one document |
| `read_passage` | Read a found passage with its surroundings, through the MCP tool |
| `compare_versions` | List exact text changes between two selected versions |
| `submit_answer` | Finish with a status, statements, citations, interpretation and open points |

The code, not the model, enforces these rules:

- Only passages found in this investigation can be cited.
- Each quotation must match the stored text. Whitespace, quotation marks, dashes and Markdown emphasis are
  ignored when matching, and the stored text is what is displayed.
- "Supported" needs a supporting citation and no conflicting one. "Conflicting" needs a conflicting one.
- "Insufficient" is accepted only after two different searches.
- An answer about a change must cite both versions.
- A rejected answer goes back with the reasons. After two repairs, statements that still fail are
  removed. If nothing valid is left, the result is "insufficient evidence".

### Limits for one investigation

| Limit | Default |
|---|---|
| Model calls | 8 |
| Tool calls | 12 |
| Time | 150 s |
| Input tokens, including cached | 90,000 |
| Output tokens | 16,000 |
| SDK retries for one call | 1 |

Near a limit, the agent is told to finish with what it has. At the limit, it stops.

### What is recorded

Each step stores the action, its permitted arguments, evidence ids, time, tokens and outcome. The model's
private reasoning is not requested, stored or shown.

## What the checks do not prove

The status (supported, conflicting or insufficient) is the model's assessment of the passages it retrieved. It does not prove
that every relevant source was examined. In the evaluation, one answer was labelled "supported" although a document the
model never searched disagreed.

A matching quotation proves where the words came from. It does not prove that they support the
statement. The interface says so, and flags any number in a statement that is missing from its cited
passages. Read the passage before relying on an answer.

## MCP

`inspect_passage(passage_id, context_chars)` is read-only. The caller's session and permitted versions are
fixed when the server starts and are not arguments. For an external MCP client over stdio:

```
docker compose exec -T -e CLAIMGRAPH_SESSION_TOKEN app python -m claimgraph.mcp_server
```

Without a token it can read only the demo collection. A token gives access to that session's documents, so
treat it as a password.

## Changing the model

Only `qwen3:4b-instruct` has been tested; see [LOCAL_MODEL.md](LOCAL_MODEL.md). Claude has not.

Set `CLAIMGRAPH_MODEL` to any Messages API model id. `CLAIMGRAPH_LLM_BASE_URL` can point to another
server that speaks the same API, such as a local Ollama. Small local models sometimes write a tool call as JSON
text instead of making it. With `CLAIMGRAPH_LLM_IS_LOCAL=true` the app reads such text as the call it describes,
for the four known functions only, and applies the same checks. Results differ between models, so run the
evaluation again after a change.
