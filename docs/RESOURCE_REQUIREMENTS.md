# Resource requirements

**Status: provisional.** The benchmark (`scripts/benchmark.py`) has not been run yet, because another project
is running its own benchmark on the same machine. Values marked *pending* are unknown, not zero.

## Environment

MacBook Pro, Intel i9-8950HK (6 cores, 12 threads), 32 GB. Docker Desktop Linux VM with 12 vCPU and 7.75 GiB,
shared with IncidentAtlas, whose model was using about 6 vCPU. These are contended laptop observations. They are not AWS
results, and not upper or lower bounds for a server.

## Memory and CPU

| Service | Configured limit | Observed about a minute after start | Peak |
|---|---|---|---|
| app (API, agent, query embedding) | 640 MiB, 1 CPU | 393 MiB | pending |
| worker (Prefect, PDF parsing, document embedding) | 768 MiB, 1 CPU | 527 MiB | pending |
| db (PostgreSQL + pgvector) | 256 MiB, 1 CPU | 44 MiB | pending |
| **Total** | **1,664 MiB** | **964 MiB** | pending |

Observed with `docker stats`, one sample. Earlier samples under use were 335-344 MiB for the app, 571-603 MiB for the
worker and 31-66 MiB for the database. The one-off `migrate` container has a 256 MiB limit and then exits.

## Speed

| Measure | Value |
|---|---|
| Retrieval inside the app, median of 23 held-out queries | lexical 1.8 ms, semantic 15.5 ms, hybrid 17.7 ms |
| Search over HTTP at 1, 4 and 8 concurrent requests | pending |
| Ingestion throughput | pending |
| Answer latency, with model time shown separately | pending |

Concurrency is limited to two investigations at a time and one ingestion job at a time.

## Storage

| Item | Size |
|---|---|
| Application image | 1.19 GB on disk, 286 MB compressed |
| Database image | 686 MB on disk, 172 MB compressed |
| Embedding model, included in the application image | 133 MB |
| Database growth for a defined corpus | pending |
| Upload quota | 2 GB in total, 40 MB per session |
| Temporary space, in memory | app 64 MB, worker 128 MB |
| Logs | at most 30 MB per container |

Session data is deleted after 7 days without a visit. No GPU is needed.

## Model cost

Only the app calls an external API, and only for investigations. List prices used: Claude Opus 5.6 at US$4 per
million input tokens and US$20 per million output tokens (price table dated 10 December 2026; check again before
deploying).

- **Ceiling for one investigation:** 90,000 input and 16,000 output tokens is about **US$0.68**, before
  caching discounts or cache-write charges. Typical use should be far lower, but it has not been measured with
  this model.
- **Ceiling for one day at the default limit of 200 investigations:** about US$136. The request limits therefore
  do **not** protect a budget of A$60 a month, which is shared by all projects. Lower
  `CLAIMGRAPH_GLOBAL_RUNS_PER_DAY` and set a spend limit with the provider before any public deployment.

## Allocation

Provisional, from the configured limits: 1.7 GB of memory, 1 to 2 vCPU and 10 GB of disk. This will be confirmed or
changed when peaks have been measured.
