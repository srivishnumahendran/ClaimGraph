# Resource requirements

**Status: ready for consolidation.** Measured on a laptop, not on a server. Values marked *unknown* were not measured and are not zero.

## Environment

MacBook Pro, Intel i9-8950HK (6 cores, 12 threads), 32 GB. Docker Desktop Linux VM with 12 vCPU and 7.75 GiB.
Measured on 28 December 2026 at about 17:25 AEDT with `scripts/benchmark.py`, run twice in a row. IncidentAtlas's
database and Redis containers were running but idle, its model container was not running, and a desktop editor
was open. Load average was about 3, mostly from the benchmark. These are laptop measurements. They are not AWS
results, and not upper or lower bounds for a server.

## Memory

Read from each container's cgroup, in MiB. The whole runtime is counted, including the database, the embedding
model and Prefect's local server.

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

Two investigations and one ingestion job can run at a time.

### Answers

30 held-out questions, one at a time, with `qwen3:4b-instruct` on this laptop's CPU:

| Per question | Median | Mean | Maximum |
|---|---|---|---|
| Total time | 136 s | 175 s | 377 s |
| Time outside the model (search, checks, database) | | | 0.13 s |
| Input / output tokens | | 12,186 / 558 | |

The local model server ran outside the containers and is not part of the planned deployment. Answer time with
Claude is **unknown**, because no API key was available.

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

Only the app calls an external API, and only for investigations. List prices used: Claude Opus 5.6 at US$4 per
million input tokens and US$20 per million output tokens (price table dated 10 December 2026; check again before
deploying).

- **Ceiling for one investigation:** 90,000 input and 16,000 output tokens is about **US$0.68**, before
  caching discounts or cache-write charges.
- **Rough typical cost:** about **US$0.06**, if Claude used the same number of tokens as the local model did. That is an
  assumption. Claude's token use has not been measured, and its thinking tokens would add to it.
- **Ceiling for one day at the default limit of 200 investigations:** about US$136. The request limits therefore
  do **not** protect a budget of A$60 a month, which is shared by all projects. Lower
  `CLAIMGRAPH_GLOBAL_RUNS_PER_DAY` and set a spend limit with the provider before any public deployment.

## Allocation

| | Memory | CPU | Disk |
|---|---|---|---|
| Measured peak, 40 documents, plus the app's peak while answering | 1.10 GiB | about 1 core | 1.9 GB of images plus data |
| Recommended | 1.7 GiB, the sum of the container limits | 2 vCPU | 10 GB, including the 2 GB upload quota, logs and an earlier image |

The recommendation is an estimate from these measurements. Keep the container limits so that ClaimGraph cannot take
memory from other projects on a shared host. With 1 vCPU it should still work, but uploads would slow searches down.
Measure again on the real host.
