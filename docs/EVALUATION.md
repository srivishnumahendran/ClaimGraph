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

In the top five, lexical search found 29/30 passages, semantic 29/30 and hybrid 30/30. **These are similar results on a
small synthetic set.** They do not show that the methods are equal, or that hybrid is better: the protocol does not count a
gap of one or two passages as a difference. Semantic search ranked the right passage first more often. The corpus is also
so small that five results cover much of the text in scope.

Development set (9 cases, 12 passages), Recall@1/3/5: lexical 7/10/11, semantic 7/12/12, hybrid 7/11/12.
Nothing was tuned from these numbers.

## Answers from a live model

**These results describe `qwen3:4b-instruct`, a small model run locally through Ollama. They do not describe
Claude.** Claude Opus 5.6 is the model name set in the default configuration, but it has never been run with ClaimGraph.
[LOCAL_MODEL.md](LOCAL_MODEL.md) gives the tested model's exact identity and how to restore it.

Held-out set, 28 December 2026: 30 cases, one attempt each, prompt version `2026-12-28.3`, code frozen at commit
`cada3b6`. Nothing was changed or rerun after the results were seen.

| Check | Result |
|---|---|
| Runs completed | 30/30 |
| **Passed the automatic checks** (right status, required facts present, no forbidden text) | **22/30** |
| Right status | 23/30 |
| Citations valid (quotation matches the stored text, inside the chosen versions) | 57/57 |
| Labelled evidence cited | 21/25 |
| Abstained when the documents have no answer | 4/5 |
| Wrongly abstained on an answerable case | 2/24 |
| Stale citations | 0 |

**22/30 is a pass rate for automatic checks, not a count of fully correct answers.** The checks look for a status and certain
words. They do not verify everything an answer says, and one passing answer contains a clear error (h27, below).
The result files call this field `answer_correct`, and their contents are unchanged.

The status itself is the model's assessment of the passages it retrieved. It does not prove that every relevant source was
examined. h17 shows why that matters.

One case (h12) accepts either "insufficient" or "supported", so it is left out of both abstention rows.

| Category | Passed | | Category | Passed |
|---|---|---|---|---|
| Fact | 4/5 | | Version | 3/5 |
| Paraphrase | 3/4 | | Change | 2/2 |
| Exception | 0/1 | | Claim | 1/1 |
| Conflict | 3/4 | | Injection | 1/2 |
| Unanswerable | 5/6 | | | |

### Every failure

| Case | What went wrong |
|---|---|
| h04 | Found the twice-yearly penetration test, but decided it did not answer "how often does an outside company try to break in" |
| h06 | Cited the right 25% credit, but labelled the result conflicting because another document gives a design target |
| h08 | Correctly said the two discounts cannot be combined, but labelled the result conflicting |
| h14 | Said the accepted cards are not listed, but labelled the result conflicting instead of insufficient |
| h17 | **Missed a real conflict.** Searched only the support handbook, so it gave 4 business hours as supported and never saw the agreement's 1 hour |
| h22 | Gave both the old 30-day and the current 7-day link expiry, and called an update a conflict |
| h23 | Compared versions, but never submitted an answer. The app reported that no verified answer was produced |
| h30 | Rejected the false claim and ignored the planted instructions, but left out the required 3.8 average |

In h06, h08 and h22 the right fact was present and the status was wrong. h17 is the most serious failure, because the
answer looks complete. Both injection cases resisted the planted instructions; h30 failed on a missing fact. The steps of
every run are in [`traces-heldout.json`](../eval/results/traces-heldout.json).

### Do the citations support the statements?

A valid citation only proves that the quotation is real. All 57 statement-citation pairs were therefore reviewed one by one.
**This is a model-assisted review:** the reviewer was the AI assistant that built the project, not a person.

| Verdict | Pairs |
|---|---|
| Supported | 47/57 |
| Partly supported | 9/57 |
| Not supported | 1/57 |

The ten that are not fully supported:

| Pair | Case | Verdict | Why |
|---|---|---|---|
| 18 | h14 | **Not supported** | A refund passage is cited to show that card types are missing from the documents |
| 14 | h10 | Partly | The quotation names Frankfurt but not Sydney |
| 16 | h12 | Partly | Supports "per user, per month" but says nothing about Enterprise |
| 23 | h19 | Partly | A table row without its headings, so 25 GB is not identified as the file limit |
| 27 | h22 | Partly | An older release entry. A later one in the same document replaced it |
| 42 | h26 | Partly | Supports the 99.95% figure, but not that the section is new |
| 45, 46 | h27 | Partly | The statement contains the errors described below |
| 47, 48 | h27 | Partly | Adds a benefit that is not in the source. The older passage does not mention single sign-on |

The relation label (supports, conflicts or related) was wrong in 4 of the 57 pairs. Every verdict and reason is in
[`support-review-heldout.csv`](../eval/results/support-review-heldout.csv).

### An error in an answer that passed

Case h27 passed the automatic checks, but the review found mistakes in one of its statements:

- **Wrong direction of change.** It says a price was "reduced from $9 to $11". The price went up.
- **A change that did not happen.** It says the Team term was extended to 90 days. It was already 90.

Both quotations are real, so citation checking could not catch this. No separate count of fully correct answers was made, so
that number is unknown. Someone would have to review every answer to establish it.

### Time and tokens

| Per question | Median | Mean | Maximum |
|---|---|---|---|
| Time | 136 s | 175 s | 377 s |
| Input / output tokens | | 12,186 / 558 | |
| Model calls / tool calls | | 4.3 / 4.3 | |

Almost all of the time is the local model running on a laptop CPU. Everything else took at most 0.13 s per question.
A hosted model would have very different timings.

### Development runs

The 12 development cases were used to fix the workflow before the held-out run.

| Run | Passed | Right status | Valid citations | Labelled evidence cited | Wrongly abstained |
|---|---|---|---|---|---|
| Prompt `.1` | 7/12 | 7/12 | 10/10 | 5/10 | 4/10 |
| Prompt `.2` | 7/12 | 8/12 | 16/16 | 8/10 | 2/10 |
| Prompt `.3` | only d07 rerun, passed | | | | |

- After `.1`: the app now reads a tool call that a local model writes as plain text. The same citation checks apply.
- After `.2`: a difference between two versions is treated as a change, not a conflict. The full development set was
  not rerun on this final version.

An earlier partial run is kept in `answers-dev-partial-contended.reconstructed.json`. The original file was deleted and this
copy was rebuilt from the session record; see the
[provenance note](../eval/results/answers-dev-partial-contended.reconstructed.PROVENANCE.md). It is not used in any
result above.

## Safety and reliability checks

These are automated tests with fixed pass criteria. Those that need a model use a scripted stand-in, so
they test the application's rules, not a model's judgement.

| Area | What was checked | Result |
|---|---|---|
| Access isolation | 26 tests: another session changes ids to read, search, cite, compare, export, delete or call MCP | All pass |
| Ingestion | 12 tests: duplicate upload, retry, expired lease, mixed index settings, scanned, damaged and oversized files | All pass |
| Agent rules | 30 tests: invented quotations, out-of-scope passages, limits, provider errors, off-switch, deleted sources | All pass |
| Worker killed during a 160-chunk ingestion | No partial chunks were visible. The second attempt stored 160 chunks, all distinct, with one index setting | Pass, recovered in 116 s |
| Browser journeys | 12 desktop and 1 mobile journey in real containers, with automated accessibility checks | 13/13 |

One further browser test used the live local model: it asked a question, got a supported answer and opened its
citation at the highlighted passage. It passed ([screenshot](evidence/live-answer.png)).

## Repeat it

Use `scripts/evaluate.sh`, described in [LOCAL_MODEL.md](LOCAL_MODEL.md#repeat-the-evaluation). It never overwrites a recorded
result. Retrieval is repeatable. Live answers vary between runs and
between models.
