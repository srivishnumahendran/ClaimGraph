# Operations and deployment preparation

ClaimGraph is **not deployed publicly**. This page covers running it locally and what a future
deployment needs.

## Run it

```
cp .env.example .env && chmod 600 .env      # set POSTGRES_PASSWORD and ANTHROPIC_API_KEY
docker compose up -d --build --wait
open http://127.0.0.1:58280/claimgraph/
```

The first build downloads a pinned 133 MB embedding model and checks its SHA-256.

| Endpoint | Meaning |
|---|---|
| `/claimgraph/health` | The process is running |
| `/claimgraph/ready` | The database and schema are available. It does not call the model provider |

`docker compose ps` also shows worker health, based on a file the worker updates.

## Operator commands

```
docker compose exec app python -m claimgraph.admin ai off        # or on
docker compose exec app python -m claimgraph.admin usage         # daily runs and tokens
docker compose exec app python -m claimgraph.admin reindex       # after changing index settings
docker compose exec app python -m claimgraph.admin seed-demo     # safe to repeat
```

## Settings

`.env.example` lists the settings Compose passes through. Every other default is in
`backend/claimgraph/config.py`, as an environment variable with the prefix `CLAIMGRAPH_`. To change one of
those, add it to the service's `environment` in `compose.yaml`.

## Back up and restore

```
scripts/backup.sh                                   # writes backups/claimgraph-<time>.dump
scripts/restore.sh backups/claimgraph-<time>.dump --yes
```

A backup holds every upload, answer and session hash, so store it as private data. Restore **replaces** the
current database and briefly stops the app and worker. `scripts/check_stack.sh` tests both on a disposable
stack.

## Future deployment

Do this only after the owner approves a host and the spending.

1. **Host.** Linux x86_64 with Docker and Compose. Take the memory allocation from
   [RESOURCE_REQUIREMENTS.md](RESOURCE_REQUIREMENTS.md).
2. **Get the code and image.** Check out the release commit. Set `CLAIMGRAPH_TAG` to its short hash and run
   `docker compose build`. Building on a small host is slow, so consider building elsewhere and moving the
   image with `docker save` and `docker load`.
3. **Configure.** Create `.env` on the host with a new `POSTGRES_PASSWORD`, the API key,
   `CLAIMGRAPH_COOKIE_SECURE=true` and conservative daily limits. Set a spend limit in the provider's console.
4. **Start.** `docker compose up -d --wait`. The app listens on `127.0.0.1:58280` only.
5. **Route.** Pass the path through unchanged. The app expects the `/claimgraph` prefix:

   ```
   redir /claimgraph /claimgraph/ 308
   handle /claimgraph/* {
       request_body {
           max_size 9MB
       }
       reverse_proxy 127.0.0.1:58280
   }
   ```

   If the proxy runs in a container, attach it to the `edge` network and use `app:8080`.
6. **Verify.** Check `/ready`, ask a demo question, upload and delete a test file, and confirm that no
   database port is open.
7. **Schedule** a daily `scripts/backup.sh`, copy it off the host, and delete old backups on a stated date.

### Update

```
scripts/backup.sh
git fetch && git checkout <commit>
CLAIMGRAPH_TAG=<commit> docker compose up -d --build --wait
```

Set `CLAIMGRAPH_TAG` in `.env` so that later commands use the same image.

### Roll back

- **Code only:** set `CLAIMGRAPH_TAG` to the previous tag, check out its commit and run
  `docker compose up -d --wait`. Keep the previous image until the new one is proven.
- **After a migration:** stop the app and worker, restore the backup taken before the update, then
  start the previous tag. Restoring discards anything added since the backup.

## Troubleshooting

| Sign | Likely cause |
|---|---|
| "No AI model is configured" | `ANTHROPIC_API_KEY` is empty. Edit `.env`, then `docker compose up -d` |
| "rejected this server's credentials" | The key is wrong or revoked |
| Uploads stay "Waiting to process" | The worker is stopped or unhealthy: `docker compose logs worker` |
| "no ready documents" after an update | Index settings changed. Run `admin reindex` |
| Password error from the database | `POSTGRES_PASSWORD` changed after the volume was created. Restore the old value, or change it inside PostgreSQL |
