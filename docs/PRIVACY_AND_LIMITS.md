# Privacy, limits and deletion

## Who can see what

There are no accounts. Each browser gets a random session token in an HttpOnly, SameSite=Strict cookie,
and only its hash is stored. Documents and answers belong to that session. Anyone with the cookie has the
session. Clearing cookies loses access, and there is no recovery. The demo collection is shared and
read-only.

A request for another session's item gets the same "not found" reply as an id that does not exist.

## What leaves the server

When someone asks a question, checks a claim or asks for changes to be explained, the app sends these to the
model provider: the text they typed, the titles, labels and dates of the selected documents, and the passages
found. Whole files are not sent, but a small document may fit entirely in the passages. Search, comparison
and the graph send nothing. The interface shows the provider and model before each request.

Claude Opus 5.6 requires the provider's 30-day retention. Check the provider's current terms before accepting
other people's documents.

## Limits

| Limit | Default |
|---|---|
| Upload size | 8 MB |
| PDF pages | 200 |
| Extracted text | 1.5 million characters |
| Collections per session | 5 |
| Files per session | 40 files or 40 MB |
| All uploads | 2 GB |
| Investigations per session | 20 in 24 hours, one at a time |
| Investigations in total | 200 in 24 hours, two running and six active |

A visitor can get a new session by clearing cookies, so the total limit is the real protection. These are
request limits, not a spending cap. Set a monthly spend limit in the provider's console as well.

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
