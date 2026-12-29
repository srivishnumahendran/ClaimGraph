# Resource requirements

**Status: ready for consolidation.** Measured on a laptop, not on a server. Values marked *unknown* were not measured and are not zero.

## Environment

MacBook Pro, Intel i9-8950HK (6 cores, 12 threads), 32 GB. Docker Desktop Linux VM with 12 vCPU and 7.75 GiB.
Measured on 28 December 2026 at about 17:25 AEDT with `scripts/benchmark.py`, run twice in a row. IncidentAtlas's
database and Redis containers were running but idle, its model container was not running, and a desktop editor
was open. Load average was about 3, mostly from the benchmark. These are laptop measurements. They are not AWS
results, and not upper or lower bounds for a server.

## What the figures include

| Part | In the 875 MiB idle and 1,124 MiB peak? |
|---|---|
| Application: API, interface and agent | Yes |
| PostgreSQL with pgvector | Yes |
| Embedding model | Yes. It runs inside the app and the worker, not as a separate process |
| Ingestion worker, with Prefect's local server | Yes |
| **Local answer model (`qwen3:4b-instruct` in Ollama)** | **No.** It ran outside the containers |

- **875 MiB idle:** the three containers, 40 seconds after starting.
- **1,063 MiB peak:** the same containers while ingesting 40 documents and searching, with no questions asked.
- **1,124 MiB peak:** the figure above with the app's part replaced by its peak while answering 30 questions one at a time. It adds
  peaks from two separate runs, so it is an estimate for doing both at once.

### Two configurations

| | A. External API (planned) | B. Local model (tested) |
|---|---|---|
| ClaimGraph containers, idle / peak | 875 / 1,124 MiB | 875 / 1,124 MiB |
| Answer model | Runs at the provider | One reading of 4.9 GiB while answering. **Peak unknown** |
| Total memory | 1,124 MiB peak | **Unknown.** At least about 6 GiB from that one reading |
| Recommended memory | 1.7 GB | **None given.** 1.7 GB is not enough |
| CPU for answers | Not used for the model | More than 7 of 12 laptop threads in one reading |
| Tested with real answers | **No.** Claude has never been run | Yes |

The 4.9 GiB is the resident memory of the model process, read once at 17:30 on 28 December during a development
run. It does not include Ollama's own server process. In A, the app's peak was measured while a local model answered.

## Memory

Read from each container's cgroup, in MiB. These are the containers only, without the local answer model.

| Service | Limit | Idle, 40 s after start | Peak, first 20 documents | Peak, 40 documents |
|---|---|---|---|---|
| app (API, agent, query embedding) | 640 | 340 | 355 | 361 |
| worker (Prefect, PDF parsing, document embedding) | 768 | 504 | 598 | 617 |
| db (PostgreSQL + pgvector) | 256 | 32 | 78 | 86 |
| **Total** | **1,664** | **875** | **1,030** | **1,063** |

- The totals add each service's own peak, so they slightly overstate the combined peak.
- Prefect's local server accounts for about 205 MiB of the worker.
- The worker grows by about 1 MiB per document. It restarts itself after 100 jobs to clear that.
- The first benchmark found a fault. The worker reached its 768 MiB limit because it embedded 16 passages at once.
  It now embeds 4 at once. The earlier result is kept in `docs/evidence/`.
- The one-off `migrate` container has a 256 MiB limit and then exits.
- **While answering questions:** the app process peaked at 421 MiB over 30 live questions, one at a time. With the worker and
  database peaks above, that makes about 1,124 MiB. Two questions at once were not measured.
- During that live run the app container also touched its 640 MiB limit, with no process killed. A debugging process
  had been started inside the container and loaded a second copy of the embedding model. Repeating that
  reproduced the limit. In a clean container,
  one live question peaked at 359 MiB and never reached the limit.

## Speed and CPU

| Measure | Run 1 | Run 2 |
|---|---|---|
| Ingestion, 20 documents, 284,128 characters, 400 chunks | 72.9 s, 5.5 chunks/s | 71.4 s, 5.6 chunks/s |
| Worker CPU during ingestion (limit 1 CPU) | about 0.8 | about 0.8 |
| Hybrid search over HTTP, 1 at a time, p50 / p95 | 68 / 79 ms | 69 / 87 ms |
| Hybrid search, 4 at a time | 207 / 307 ms | 199 / 298 ms |
| Hybrid search, 8 at a time | 513 / 689 ms | 496 / 832 ms |

Search throughput levels off at 15 to 19 requests a second, because embedding each query uses the whole of the
app's 1 CPU. Inside the app, without HTTP and with a smaller corpus, the median was 1.8 ms for lexical,
15.5 ms for semantic and 17.7 ms for hybrid search.

By default one investigation and one ingestion job can run at a time. The measurements were taken when the default allowed
two investigations, but only one was ever running.

### Answers

30 held-out questions, one at a time, with `qwen3:4b-instruct` on this laptop's CPU:

| Per question | Median | Mean | Maximum |
|---|---|---|---|
| Total time | 136 s | 175 s | 377 s |
| Time outside the model (search, checks, database) | | | 0.13 s |
| Input / output tokens | | 12,186 / 558 | |

These times describe configuration B only. Answer time with Claude is **unknown**, because it has never been run.

## Storage

| Item | Size |
|---|---|
| Application image | 1.19 GB on disk, 286 MB compressed |
| Database image | 686 MB on disk, 172 MB compressed |
| Embedding model, included in the application image | 133 MB |
| Database growth, 284,128 characters in 400 chunks | 1.4 MB, of which 1.2 MB is chunks and indexes: about 4.9 bytes per character |
| Empty database with the demo corpus | 9.9 MB |
| Upload quota | 2 GB in total, 40 MB per session |
| Temporary space, in memory | app 64 MB, worker 128 MB |
| Logs | at most 30 MB per container |

Session data is deleted after 7 days without a visit. No GPU is needed.

## Model cost

This applies to configuration A only. AI answers are off by default, so a new installation costs nothing in API fees. When they
are on, only investigations call the API.

[Anthropic's price list](https://platform.claude.com/docs/en/about-claude/pricing), checked on 29 December 2026, gives these
prices for `claude-opus-5-6` per million tokens: US$4 input, US$5 for five-minute cache writes, US$0.20 cache reads and US$20
output. No paid request has been made, so everything below is an estimate.

- **One investigation at its token limits:** about **US$0.77**, with 90,000 input tokens at the cache-write price and 16,000 output
  tokens.
- **Rough typical cost:** about **US$0.06**, if Claude used the same number of tokens as the local model did. That is an
  assumption. Claude's token use has not been measured, and its thinking tokens would add to it.
- **A full day at the default limit of 10 investigations:** up to about US$7.70, or about US$230 in a 30-day month.

**None of these figures is a guaranteed maximum.** Token limits are checked between calls using estimates, and calls that time
out or are retried may still be billed. Even the low default could exceed the A$60 a month shared by all projects. Set a spend
limit with the provider before switching on paid answers.

## Allocation for configuration A (external API)

| | Memory | CPU | Disk |
|---|---|---|---|
| Measured peak, 40 documents, plus the app's peak while answering | 1.10 GiB | about 1 core | 1.9 GB of images plus data |
| Recommended | 1.7 GB (1,664 MiB), the sum of the container limits | 2 vCPU | 10 GB, including the 2 GB upload quota, logs and an earlier image |

The recommendation is an estimate from these measurements. Keep the container limits so that ClaimGraph cannot take
memory from other projects on a shared host. With 1 vCPU it should still work, but uploads would slow searches down.
Measure again on the real host. There is no recommendation for configuration B, because its peak memory is unknown.
