# Privacy, limits and deletion

## Who can see what

There are no accounts. Each browser gets a random session token in an HttpOnly, SameSite=Strict cookie,
and only its hash is stored. Documents and answers belong to that session. Anyone with the cookie has the
session. Clearing cookies loses access, and there is no recovery. The demo collection is shared and
read-only.

A request for another session's item gets the same "not found" reply as an id that does not exist.

## What leaves the server

**AI answers are off by default, and while they are off nothing is sent.** When they are on and someone asks a question, checks a claim or asks for changes to be explained, the app sends these to the
model provider: the text they typed, the titles, labels and dates of the selected documents, and the passages
found. Whole files are not sent, but a small document may fit entirely in the passages. Search, comparison
and the graph send nothing. With the [local model](LOCAL_MODEL.md), the text goes to the model server on the same computer. The interface shows the provider and model before each request.

If Claude is used, Anthropic's rules apply. Checked on 29 December 2026:

- Claude Opus 5.6 is a "Covered Model". It needs 30-day data retention unless the organisation qualifies to use it with zero
  data retention. Standard API organisations already meet the 30-day requirement.
- Most other models do not keep conversation content by default.
- Content flagged by Anthropic's safety systems can be kept for up to 2 years under any arrangement.

Source: [Anthropic's API and data retention page](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention#model-specific-data-retention-requirements).
Check it again before accepting other people's documents.

## Limits

| Limit | Default |
|---|---|
| Upload size | 8 MB |
| PDF pages | 200 |
| Extracted text | 1.5 million characters |
| Collections per session | 5 |
| Files per session | 40 files or 40 MB |
| All uploads | 2 GB |
| Investigations per session | 5 in 24 hours, one at a time |
| Investigations in total | 10 in 24 hours, one running and up to three active |
| One investigation | 8 model calls, 12 tool calls, about 90,000 input and 16,000 output tokens |

A visitor can get a new session by clearing cookies, so the total limit is the real protection. These are
request limits. They do **not** guarantee a maximum cost: token limits are checked between calls using estimates, and a call that
times out or is retried may still be billed. Set a monthly spend limit in the provider's console as well.

`docker compose exec app python -m claimgraph.admin ai off` stops new investigations at once, without a
restart.

## Deletion and retention

| Event | What is removed |
|---|---|
| Delete a document or collection | Its files, text, chunks, vectors and jobs, immediately |
| | In saved answers, the quotations taken from it. The answer text, document title and location stay, marked "source unavailable" |
| Delete an answer | The question, statements, citations and steps |
| Delete all my data | The session and everything it owns |
| 7 days without a visit | The same, removed by an hourly job |

- An answer's own wording can still reflect a deleted document. Delete the answer too if that matters.
- Uploading the same file again does not reconnect old answers to it.
- Backups keep deleted data until the operator deletes the backup.
- PostgreSQL frees disk space for reuse after routine vacuuming, not at the moment of deletion.

## Logs

Logs hold method, path, status, duration, ids, counts and error types. They do not hold questions, document
text, file names, cookies, keys or client addresses. Each container keeps at most three 10 MB files.
