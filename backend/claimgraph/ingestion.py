"""The ingestion flow, orchestrated by Prefect.

PostgreSQL holds the durable job queue; Prefect runs each attempt as a flow
with per-step retries, timeouts and recorded states. Everything is written in
one transaction at the end, with chunk ids derived from the version and index
configuration, so repeating an attempt cannot duplicate or mix chunks.
"""

import logging
import os
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from prefect import flow, task
from prefect.cache_policies import NO_CACHE
from prefect.runtime import flow_run
from psycopg.types.json import Jsonb

from . import extract
from .config import get_settings
from .db import Conn, connect
from .embeddings import get_embedder, index_config_id, index_settings, passage_input
from .errors import IngestError, where
from .text import Chunk, chunk_text

log = logging.getLogger("claimgraph.ingestion")
BATCH = 4  # Attention memory grows with batch size: 16 long passages need a 200 MB burst.
ALIVE = Path(os.environ.get("CLAIMGRAPH_WORKER_HEARTBEAT", "/tmp/claimgraph-worker"))


class LostJob(Exception):
    """The lease moved on or the document was deleted. Stop without writing."""


def _transient(_task: Any, _run: Any, state: Any) -> bool:
    exc = state.result(raise_on_failure=False)
    return not isinstance(exc, IngestError | LostJob)


STEP: dict[str, Any] = {"cache_policy": NO_CACHE, "persist_result": False, "log_prints": False,
                        "retry_condition_fn": _transient}


def claim_job(conn: Conn, owner: str) -> dict[str, Any] | None:
    """Take the oldest queued job, or one whose worker stopped renewing its lease."""
    s = get_settings()
    conn.execute(
        "WITH dead AS (UPDATE ingest_jobs SET status = 'failed', finished_at = now()"
        " WHERE status = 'running' AND lease_until < now() AND attempts >= %s RETURNING version_id)"
        " UPDATE versions SET status = 'failed', error_code = 'interrupted', error_message ="
        " 'Processing was interrupted several times. You can retry it.'"
        " FROM dead WHERE versions.id = dead.version_id", (s.job_max_attempts,))
    return conn.execute(
        "UPDATE ingest_jobs SET status = 'running', stage = 'starting', attempts = attempts + 1,"
        " lease_owner = %(owner)s, lease_until = now() + %(lease)s,"
        " started_at = now(), finished_at = NULL WHERE id = ("
        "  SELECT id FROM ingest_jobs WHERE status = 'queued'"
        "   OR (status = 'running' AND lease_until < now()) ORDER BY created_at"
        "  FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *",
        {"owner": owner, "lease": timedelta(seconds=s.job_lease_s)}).fetchone()


def heartbeat(job_id: UUID, owner: str, stage: str) -> None:
    ALIVE.touch()
    with connect() as conn:
        ok = conn.execute(
            "UPDATE ingest_jobs SET stage = %s, lease_until = now() + %s"
            " WHERE id = %s AND lease_owner = %s AND status = 'running' RETURNING id",
            (stage, timedelta(seconds=get_settings().job_lease_s), job_id, owner)).fetchone()
    if ok is None:
        raise LostJob


@task(name="load-source", retries=2, retry_delay_seconds=1, timeout_seconds=30, **STEP)
def load_source(job_id: UUID, owner: str) -> dict[str, Any]:
    heartbeat(job_id, owner, "loading")
    with connect() as conn:
        # The job's recorded owner and collection must still match the version.
        row = conn.execute(
            "UPDATE versions v SET status = 'processing' FROM ingest_jobs j, collections col,"
            " documents d, version_files f WHERE j.id = %s AND v.id = j.version_id"
            " AND col.id = v.collection_id AND col.id = j.collection_id"
            " AND col.session_id IS NOT DISTINCT FROM j.session_id"
            " AND d.id = v.document_id AND f.version_id = v.id"
            " RETURNING v.id, v.media_type, d.title, f.data", (job_id,)).fetchone()
    if row is None:
        raise LostJob
    return row


@task(name="extract-text", retries=1, retry_delay_seconds=1, timeout_seconds=70, **STEP)
def extract_text(job_id: UUID, owner: str, source: dict[str, Any]) -> extract.Extracted:
    heartbeat(job_id, owner, "extracting text")
    return extract.extract(source["media_type"], bytes(source["data"]))


@task(name="chunk", timeout_seconds=30, **STEP)
def make_chunks(source: dict[str, Any], doc: extract.Extracted) -> list[Chunk]:
    chunks = chunk_text(doc.text, doc.pages, source["media_type"] == "text/markdown")
    if not chunks:
        raise IngestError("no_text", "No text was found in this file.")
    return chunks


@task(name="embed", retries=2, retry_delay_seconds=2, timeout_seconds=900, **STEP)
def embed(job_id: UUID, owner: str, title: str, chunks: list[Chunk]) -> list[Any]:
    embedder = get_embedder()
    out: list[Any] = []
    for i in range(0, len(chunks), BATCH):
        heartbeat(job_id, owner, f"embedding {i + 1} of {len(chunks)}")
        batch = chunks[i:i + BATCH]
        out.extend(embedder.documents([passage_input(title, c.section, c.text) for c in batch]))
    return out


@task(name="write-index", retries=2, retry_delay_seconds=2, timeout_seconds=120, **STEP)
def write_index(job_id: UUID, owner: str, version_id: UUID, doc: extract.Extracted,
                chunks: list[Chunk], vectors: list[Any]) -> None:
    config = index_config_id()
    with connect() as conn:
        held = conn.execute(
            "SELECT j.id FROM ingest_jobs j JOIN versions v ON v.id = j.version_id"
            " WHERE j.id = %s AND j.lease_owner = %s AND j.status = 'running'"
            " AND v.id = %s FOR UPDATE", (job_id, owner, version_id)).fetchone()
        if held is None:
            raise LostJob
        conn.execute("INSERT INTO index_configs (id, settings) VALUES (%s, %s)"
                     " ON CONFLICT DO NOTHING", (config, Jsonb(index_settings())))
        conn.execute("DELETE FROM chunks WHERE version_id = %s", (version_id,))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO chunks (id, version_id, ordinal, text, section, char_start, char_end,"
                " page_index, page_label, line_start, line_end, index_config_id, embedding)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [(uuid5(version_id, f"{config}:{c.ordinal}"), version_id, c.ordinal, c.text,
                  c.section, c.char_start, c.char_end, c.page_index, c.page_label, c.line_start,
                  c.line_end, config, vec) for c, vec in zip(chunks, vectors, strict=True)])
        conn.execute(
            "UPDATE versions SET status = 'ready', error_code = NULL, error_message = NULL,"
            " text = %s, pages = %s, page_count = %s, notes = %s, index_config_id = %s,"
            " indexed_at = now() WHERE id = %s",
            (doc.text, Jsonb(doc.pages) if doc.pages else None,
             len(doc.pages) if doc.pages else None, Jsonb(doc.notes), config, version_id))
        conn.execute("UPDATE ingest_jobs SET status = 'done', stage = 'done', finished_at = now(),"
                     " lease_until = NULL WHERE id = %s", (job_id,))


@flow(name="ingest-version", log_prints=False, persist_result=False)
def ingest_version(job_id: UUID, owner: str) -> int:
    with connect() as conn:
        conn.execute("UPDATE ingest_jobs SET flow_run_id = %s WHERE id = %s",
                     (str(flow_run.id), job_id))
    source = load_source(job_id, owner)
    doc = extract_text(job_id, owner, source)
    chunks = make_chunks(source, doc)
    vectors = embed(job_id, owner, source["title"], chunks)
    write_index(job_id, owner, source["id"], doc, chunks, vectors)
    return len(chunks)


@flow(name="warm-up", persist_result=False)
def warm_up() -> None:
    """Start Prefect's local API before the first upload has to wait for it."""


def process(job: dict[str, Any], owner: str) -> str:
    """Run one attempt and record a failure that the user can understand."""
    try:
        n = ingest_version(job["id"], owner)
        log.info("ingested version=%s chunks=%d attempt=%d", job["version_id"], n, job["attempts"])
        return "done"
    except LostJob:
        log.info("abandoned version=%s (deleted or lease lost)", job["version_id"])
        return "lost"
    except IngestError as e:
        code, message, final = e.code, e.message, True
    except Exception as e:
        log.warning("ingest failed version=%s attempt=%d error=%s", job["version_id"],
                    job["attempts"], where(e))
        code, message = "internal", "Processing failed unexpectedly. You can retry it."
        final = job["attempts"] >= get_settings().job_max_attempts
    with connect() as conn:
        held = conn.execute(
            "UPDATE ingest_jobs SET status = %s, stage = %s, lease_owner = NULL,"
            " lease_until = NULL, finished_at = now() WHERE id = %s AND lease_owner = %s"
            " RETURNING version_id",
            ("failed" if final else "queued", "failed" if final else "waiting to retry",
             job["id"], owner)).fetchone()
        if held:
            conn.execute("UPDATE versions SET status = %s, error_code = %s, error_message = %s"
                         " WHERE id = %s", ("failed" if final else "queued", code, message,
                                            held["version_id"]))
    return "failed" if final else "requeued"
