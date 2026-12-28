"""Collections, documents and versions: create, list, delete, view."""

import hashlib
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation

from . import access, extract
from .config import get_settings
from .db import Conn
from .embeddings import index_config_id
from .errors import AppError
from .text import location

VERSION_FIELDS = (
    "v.id, v.document_id, v.collection_id, v.number, v.label, v.filename, v.media_type,"
    " v.byte_size, v.content_hash, v.document_date, v.uploaded_at, v.status, v.error_code,"
    " v.error_message, v.notes, v.page_count, v.index_config_id, v.indexed_at"
)


def list_collections(conn: Conn, session: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        "SELECT col.id, col.name, col.description, col.is_demo, col.created_at,"
        " (SELECT count(*) FROM documents d WHERE d.collection_id = col.id) AS documents,"
        " (SELECT count(*) FROM versions v WHERE v.collection_id = col.id) AS versions"
        f" FROM collections col WHERE {access.VISIBLE} ORDER BY col.is_demo DESC, col.created_at",
        {"session": session},
    ).fetchall()


def create_collection(conn: Conn, session: UUID, name: str, description: str) -> dict[str, Any]:
    s = get_settings()
    conn.execute("SELECT 1 FROM sessions WHERE id = %s FOR UPDATE", (session,))
    n = conn.execute(
        "SELECT count(*) AS n FROM collections WHERE session_id = %s", (session,)).fetchone()
    if n and n["n"] >= s.max_collections:
        raise AppError("quota", f"You can have at most {s.max_collections} collections."
                       " Delete one to create another.", 409)
    row = conn.execute(
        "INSERT INTO collections (id, session_id, name, description) VALUES (%s, %s, %s, %s)"
        " RETURNING *", (uuid4(), session, name, description)).fetchone()
    assert row
    return row


def list_documents(conn: Conn, session: UUID, cid: UUID) -> list[dict[str, Any]]:
    access.collection(conn, session, cid)
    docs = conn.execute(
        "SELECT id, title, created_at FROM documents WHERE collection_id = %s ORDER BY title, id",
        (cid,)).fetchall()
    rows = conn.execute(
        f"SELECT {VERSION_FIELDS}, j.stage, j.attempts FROM versions v"
        " LEFT JOIN ingest_jobs j ON j.version_id = v.id"
        " WHERE v.collection_id = %s ORDER BY v.number DESC", (cid,)).fetchall()
    for d in docs:
        d["versions"] = [r for r in rows if r["document_id"] == d["id"]]
        ready = [r["number"] for r in d["versions"] if r["status"] == "ready"]
        for r in d["versions"]:
            r["is_latest"] = bool(ready) and r["number"] == max(ready)
    return docs


def add_version(
    conn: Conn, session: UUID | None, cid: UUID, *, data: bytes, filename: str,
    document_id: UUID | None = None, title: str | None = None, label: str | None = None,
    document_date: date | None = None, demo_seed: bool = False,
) -> dict[str, Any]:
    """Store an upload and queue it. Identical content in a collection is stored once."""
    s = get_settings()
    if not demo_seed:
        access.collection(conn, session, cid, write=True)
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1][:200] or "document"
    if len(data) > s.max_upload_bytes:
        raise AppError("too_large", f"The file is larger than {s.max_upload_bytes // 2**20} MB.", 413)
    media = extract.sniff(filename, data)
    digest = hashlib.sha256(data).hexdigest()

    # Serialise uploads per collection: version numbers, quota and duplicates.
    conn.execute("SELECT 1 FROM collections WHERE id = %s FOR UPDATE", (cid,))
    dup = conn.execute(
        f"SELECT {VERSION_FIELDS}, d.title FROM versions v JOIN documents d ON d.id = v.document_id"
        " WHERE v.collection_id = %s AND v.content_hash = %s", (cid, digest)).fetchone()
    if dup:
        return {**dup, "duplicate": True}
    if not demo_seed:
        _check_quota(conn, session, len(data))

    if document_id:
        doc = conn.execute(
            "SELECT id, title FROM documents WHERE id = %s AND collection_id = %s",
            (document_id, cid)).fetchone()
        if doc is None:
            raise access.NotFound("document")
        title = doc["title"]
    else:
        document_id = uuid4()
        title = (title or "").strip()[:200] or filename.rsplit(".", 1)[0]
        conn.execute("INSERT INTO documents (id, collection_id, title) VALUES (%s, %s, %s)",
                     (document_id, cid, title))
    vid = uuid4()
    try:
        row = conn.execute(
            "INSERT INTO versions AS v (id, document_id, collection_id, number, label, filename,"
            " media_type, byte_size, content_hash, document_date) VALUES (%s, %s, %s,"
            " (SELECT coalesce(max(number), 0) + 1 FROM versions WHERE document_id = %s),"
            f" %s, %s, %s, %s, %s, %s) RETURNING {VERSION_FIELDS}",
            (vid, document_id, cid, document_id, (label or "").strip()[:80] or None, filename,
             media, len(data), digest, document_date)).fetchone()
    except UniqueViolation:
        raise AppError("conflict", "This file is already being uploaded.", 409) from None
    assert row
    conn.execute("INSERT INTO version_files (version_id, data) VALUES (%s, %s)", (vid, data))
    conn.execute("INSERT INTO ingest_jobs (id, version_id, collection_id, session_id)"
                 " VALUES (%s, %s, %s, %s)", (uuid4(), vid, cid, session))
    return {**row, "title": title, "duplicate": False}


def _check_quota(conn: Conn, session: UUID | None, size: int) -> None:
    s = get_settings()
    conn.execute("SELECT 1 FROM sessions WHERE id = %s FOR UPDATE", (session,))
    own = conn.execute(
        "SELECT count(*) AS n, coalesce(sum(v.byte_size), 0) AS bytes FROM versions v"
        " JOIN collections col ON col.id = v.collection_id WHERE col.session_id = %s",
        (session,)).fetchone()
    total = conn.execute("SELECT coalesce(sum(byte_size), 0) AS bytes FROM versions").fetchone()
    assert own and total
    if own["n"] >= s.max_versions_per_session or own["bytes"] + size > s.max_session_bytes:
        raise AppError("quota", f"Your storage limit is {s.max_versions_per_session} files or"
                       f" {s.max_session_bytes // 2**20} MB. Delete a document to free space.", 409)
    if total["bytes"] + size > s.max_total_bytes:
        raise AppError("storage_full", "The service's storage is full. Try again later.", 507)


def retry(conn: Conn, session: UUID, vid: UUID) -> None:
    access.version(conn, session, vid, write=True)
    done = conn.execute(
        "UPDATE ingest_jobs SET status = 'queued', stage = 'queued', attempts = 0,"
        " lease_owner = NULL, lease_until = NULL WHERE version_id = %s AND status = 'failed'"
        " RETURNING id", (vid,)).fetchone()
    if done is None:
        raise AppError("not_failed", "Only a failed upload can be retried.", 409)
    conn.execute("UPDATE versions SET status = 'queued', error_code = NULL, error_message = NULL"
                 " WHERE id = %s", (vid,))


def resolve_scope(conn: Conn, session: UUID | None, cid: UUID, mode: str,
                  version_ids: list[UUID] | None = None) -> list[dict[str, Any]]:
    """Turn a scope choice into an explicit list of searchable versions.

    latest   the highest-numbered ready version of each document (upload order,
             not document date)
    all      every ready version
    versions exactly the versions listed; every one must be available
    """
    access.collection(conn, session, cid)
    rows = conn.execute(
        "SELECT v.id, v.document_id, v.number, v.label, v.document_date, v.media_type, d.title,"
        " v.number = max(v.number) OVER (PARTITION BY v.document_id) AS is_latest"
        " FROM versions v JOIN documents d ON d.id = v.document_id"
        " WHERE v.collection_id = %s AND v.status = 'ready' AND v.index_config_id = %s"
        " ORDER BY d.title, d.id, v.number", (cid, index_config_id())).fetchall()
    if mode == "latest":
        rows = [r for r in rows if r["is_latest"]]
    elif mode == "versions":
        wanted = set(version_ids or [])
        rows = [r for r in rows if r["id"] in wanted]
        if not wanted or len(rows) != len(wanted):
            raise access.NotFound("document version")
    elif mode != "all":
        raise AppError("bad_scope", "Unknown version scope.")
    if not rows:
        raise AppError("empty_scope", "There are no ready documents in this selection yet.", 409)
    return rows


def excerpt(conn: Conn, session: UUID | None, vid: UUID, start: int, end: int,
            context: int = 700) -> dict[str, Any]:
    """An exact slice of the stored text with surrounding context."""
    v = access.version(conn, session, vid)
    text = v["text"]
    if v["status"] != "ready" or text is None:
        raise AppError("not_ready", "This version has not finished processing.", 409)
    if not 0 <= start < end <= len(text) or end - start > 5000:
        raise access.NotFound("passage")
    lo, hi = max(0, start - context), min(len(text), end + context)
    page = page_at(v["pages"], start)
    if page:
        lo, hi = max(lo, page["start"]), min(hi, max(page["end"], end))
    if lo > 0 and (not page or lo > page["start"]):
        cut = text.find("\n", lo, start)
        lo = cut + 1 if cut != -1 else lo
    if hi < len(text) and (not page or hi < page["end"]):
        cut = text.rfind("\n", end, hi)
        hi = cut if cut != -1 else hi
    return {
        "version_id": v["id"], "document_id": v["document_id"],
        "collection_id": v["collection_id"], "document_title": v["title"],
        "version_number": v["number"], "version_label": v["label"], "is_latest": v["is_latest"],
        "document_date": v["document_date"], "uploaded_at": v["uploaded_at"],
        "media_type": v["media_type"], "content_hash": v["content_hash"],
        "location": locate(conn, v, start, end),
        "before": text[lo:start], "text": text[start:end], "after": text[end:hi],
        "start": start, "end": end,
    }


def page_at(pages: list[dict[str, Any]] | None, pos: int) -> dict[str, Any] | None:
    for p in pages or []:
        if p["start"] <= pos <= p["end"]:
            return p
    return None


def locate(conn: Conn, v: dict[str, Any], start: int, end: int) -> dict[str, Any]:
    page = page_at(v["pages"], start)
    text = v["text"]
    chunk = conn.execute(
        "SELECT section FROM chunks WHERE version_id = %s AND char_start <= %s"
        " ORDER BY char_start DESC LIMIT 1", (v["id"], start)).fetchone()
    return location({
        "page_index": page["index"] if page else None,
        "page_label": page["label"] if page else None,
        "line_start": None if page else text.count("\n", 0, start) + 1,
        "line_end": None if page else text.count("\n", 0, end) + 1,
        "section": chunk["section"] if chunk else None,
    })


def delete_expired(conn: Conn) -> int:
    """Remove idle sessions with everything they own, and empty ones after a day."""
    return conn.execute(
        "DELETE FROM sessions s WHERE last_seen_at < now() - make_interval(days => %s)"
        " OR (last_seen_at < now() - interval '1 day'"
        "  AND NOT EXISTS (SELECT 1 FROM collections c WHERE c.session_id = s.id)"
        "  AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.session_id = s.id))",
        (get_settings().session_ttl_days,)).rowcount
