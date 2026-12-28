# Evaluation

The rules were fixed in [the protocol](../eval/PROTOCOL.md) before any held-out case was run. Raw results,
including failures, are in [`eval/results/`](../eval/results/).

**Read this first.** The test set is small, synthetic and written by the same AI assistant that built the
project: 12 development and 30 held-out cases over 12 short documents. The results show that the
workflow works on this corpus. They do not predict accuracy on other documents.

## Retrieval

Held-out set, 28 December 2026: 23 cases with 30 labelled passages. No language model is involved.

| Mode | Recall@1 | Recall@3 | Recall@5 | All evidence in top 5 | Missed | Median time |
|---|---|---|---|---|---|---|
| Lexical | 18/30 | 26/30 | 29/30 | 22/23 | h02 | 1.8 ms |
| Semantic | 22/30 | 29/30 | 29/30 | 22/23 | h28 | 15.5 ms |
| Hybrid | 20/30 | 28/30 | 30/30 | 23/23 | none | 17.7 ms |

**This is a tie.** Hybrid found one more passage than the others at k = 5, and the protocol treats a gap of
one or two as no difference. Semantic search ranked the right passage first more often. The corpus is also
so small that five results cover much of the text in scope.

Development set (9 cases, 12 passages), Recall@1/3/5: lexical 7/10/11, semantic 7/12/12, hybrid 7/11/12.
Nothing was tuned from these numbers.

## Answers from a live model

**Pending.** No complete live run has been recorded yet.

One partial development run exists, in `answers-dev-partial-contended.reconstructed.json`. The original file was
deleted and this copy was reconstructed from the session record; see the
[provenance note](../eval/results/answers-dev-partial-contended.reconstructed.PROVENANCE.md). The run used `qwen3:4b-instruct` through
a local Ollama server while another project was using the same machine. Two of its three cases finished and both were
correct: a price question with 2/2 valid citations, and an unanswerable question. The third (d05) failed because
the model server was shut down during the run. This shows that the workflow runs with a real model. It is
too little to judge answer quality, and its timings are not usable.

## Safety and reliability checks

These are automated tests with fixed pass criteria. Those that need a model use a scripted stand-in, so
they test the application's rules, not a model's judgement.

| Area | What was checked | Result |
|---|---|---|
| Access isolation | 26 tests: another session changes ids to read, search, cite, compare, export, delete or call MCP | All pass |
| Ingestion | 12 tests: duplicate upload, retry, expired lease, mixed index settings, scanned, damaged and oversized files | All pass |
| Agent rules | 27 tests: invented quotations, out-of-scope passages, limits, provider errors, off-switch, deleted sources | All pass |
| Worker killed during a 160-chunk ingestion | No partial chunks were visible. The second attempt stored 160 chunks, all distinct, with one index setting | Pass, recovered in 116 s |
| Browser journeys | 12 desktop and 1 mobile journey in real containers, with automated accessibility checks | 13/13 |

## Repeat it

The commands are at the top of `eval/run.py`. Retrieval is repeatable. Live answers vary between runs and
between models.
