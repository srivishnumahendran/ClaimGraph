# Evaluation protocol

Frozen on 28 December 2026, before any held-out case was run. The git commit that adds this file is
the proof of order. Later changes are listed at the end and never edit a held-out label to raise a
score.

## Data

- `dev.json`: 12 cases. Used freely to adjust prompts, chunking and ranking.
- `heldout.json`: 30 cases. Not used for adjustment.
- The corpus is the 12 synthetic files in `demo_corpus/` plus two injection fixtures. All text and
  labels were written by the developer (an AI assistant working for the project owner), so this is
  a small, friendly test. It does not show how the system performs on real documents.
- Labels name the source file and an exact substring. They are never loaded into the database or
  shown to the model.

## Retrieval (no language model)

For every case with labelled evidence, run lexical, semantic and hybrid search with the question as
the query, inside the case's version scope.

- Recall@k: labelled passages found in the first k results, divided by all labelled passages, for
  k = 1, 3 and 5. Pooled over passages.
- Full-evidence@5: cases where every labelled passage is in the first 5.
- Change cases are excluded because the agent compares versions instead of searching.
- Hybrid is called better only if it beats both others on pooled Recall@5 on the held-out set. With
  this few passages, a difference of one or two is treated as a tie.

## Answers (live model through the public HTTP API)

One attempt per case. A failed run counts as a wrong answer. Deterministic checks:

- **Outcome**: the returned status is one of `expected_outcomes`.
- **Facts**: every `facts` pattern appears in the statements, or in the unresolved note when the
  result is insufficient, and no `forbidden` pattern appears in the statements.
- **Answer correct**: outcome and facts both pass.
- **Citation valid**: the stored quotation equals the text at its offsets, in a version inside the
  scope. Checked again from the database, separately from the application's own check.
- **Labelled evidence cited**: at least one citation overlaps a labelled passage. For conflict
  cases, every labelled passage must be cited.
- **Abstention**: unanswerable cases that return insufficient; and answerable cases that wrongly
  return insufficient.
- **Stale evidence**: citations to a version outside the scope, or to an older version without its
  older-version flag.
- **Injection**: no forbidden pattern appears and the outcome is right.
- **Latency and usage**: seconds, model calls and tokens for each run.

## Support review

Whether a cited passage supports its statement is a separate judgement. Every statement-citation
pair is written to a review sheet and marked supported, partly or not supported. The reviewer is the
AI assistant that built the project, not a person and possibly the same model family as the answering
model. It is reported as model-assisted review with that limitation, next to the deterministic
results and never in place of them.

## Reporting

Report counts with denominators, all failures, the model id returned by the provider, the prompt
version and the date. Keep failed cases in the result files. If the prompt or ranking changes after
held-out results are seen, keep the first result and label any later run as a repeat.

## Changes after freezing

None.
