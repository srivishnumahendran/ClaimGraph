# The tested local model

Every live result in [EVALUATION.md](EVALUATION.md) came from this configuration. It is for one person's computer. It
is not a deployment recommendation. **Claude has not been tested with ClaimGraph.**

## What was tested

| Item | Identity |
|---|---|
| Model | `qwen3:4b-instruct` from the Ollama library: 4.0B parameters, Q4_K_M, GGUF, 2.5 GB |
| Model digest | `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0` |
| Weights layer | `sha256:85e4a5b7b8ef0e48af0e8658f5aaab9c2324c76c1641493f4d1e25fce54b18b9` |
| Runtime | Ollama v0.40.26, `ollama-darwin.tgz` |
| Runtime SHA-256 | `9398294c675959cbe0e01aa87682dc01efd36a38d307eaa7ce1ba4bae040ab3c` |
| Runtime settings | One request at a time, 16,384-token context |
| Computer | macOS 15.7.9, Intel i9-8950HK, running on the CPU |
| App | Commit `cada3b6`, prompt version `2026-12-28.3` |

The digest was recorded from the server used for the tests. On 29 December 2026 the Ollama registry still served the same
digest under this name. The downloaded files were deleted after the evaluation. These steps were written from the commands
used, but the download was not repeated.

## Restore it

You need about 3 GB of disk space. Memory needs are not fully known: one reading of the model process showed 4.9 GiB, and
its peak was not measured. It uses more than seven of this computer's 12 CPU threads, so check that no other project is running a benchmark.

1. Download Ollama into a folder of its own and check it:

   ```
   mkdir -p ~/claimgraph-ollama/bin && cd ~/claimgraph-ollama
   curl -fL -o ollama.tgz https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-darwin.tgz
   echo "9398294c675959cbe0e01aa87682dc01efd36a38d307eaa7ce1ba4bae040ab3c  ollama.tgz" | shasum -a 256 -c
   tar -xzf ollama.tgz -C bin
   ```

2. Start it on its own port, and leave it running:

   ```
   OLLAMA_HOST=127.0.0.1:51555 OLLAMA_MODELS="$PWD/models" OLLAMA_NUM_PARALLEL=1 OLLAMA_CONTEXT_LENGTH=16384 bin/ollama serve
   ```

3. In a second terminal, download the model and check its digest:

   ```
   cd ~/claimgraph-ollama
   OLLAMA_HOST=127.0.0.1:51555 bin/ollama pull qwen3:4b-instruct
   curl -s http://127.0.0.1:51555/api/tags | grep -o '"digest":"[0-9a-f]*"'
   ```

   If the digest differs from the table, the name now points to another model, and the recorded results do not
   describe it.

4. In the ClaimGraph folder, start the app with the local settings added:

   ```
   docker compose --env-file .env --env-file deploy/local-model.env up -d --build --wait
   ```

   `deploy/local-model.env` turns AI on, points it at port 51555 and blanks the Anthropic key, so nothing goes to a paid API.
   To go back, run `docker compose up -d --wait`.

On Linux, `host.docker.internal` needs an extra Compose setting and Ollama has a different download. That setup was
not tested.

## Repeat the evaluation

The recorded held-out results are frozen. `scripts/evaluate.sh` refuses to overwrite a result file, so give each run a
new name. Report any new held-out run as a repeat, because these cases have already been seen.

```
scripts/evaluate.sh repeat-dev-d01 answers dev --only d01      # one case, a few minutes
scripts/evaluate.sh repeat-dev answers dev                     # 12 cases
scripts/evaluate.sh repeat-heldout answers heldout             # 30 cases, about 90 minutes on the test computer
scripts/evaluate.sh repeat-retrieval retrieval heldout         # search only, needs no model
```

Add `--resume` to continue an interrupted run under the same name. Answers vary between runs, so a repeat will not match
the recorded results exactly.
