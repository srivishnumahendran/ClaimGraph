"""Sessions and the single place where document visibility is decided.

A collection is visible when it belongs to the session or is the shared demo.
Only the owning session can change it. Retrieval SQL embeds VISIBLE directly,
so an id from another session matches no rows.
"""

import hashlib
import secrets
from typing import Any
from uuid import UUID, uuid4

from .db import Conn
from .errors import AppError, NotFound

# Requires table alias "col" and the named parameter %(session)s.
VISIBLE = "(col.is_demo OR col.session_id = %(session)s)"


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def create_session(conn: Conn) -> tuple[UUID, str]:
    token, sid = secrets.token_urlsafe(32), uuid4()
    conn.execute("INSERT INTO sessions (id, token_hash) VALUES (%s, %s)", (sid, _hash(token)))
    return sid, token


def find_session(conn: Conn, token: str | None) -> UUID | None:
    if not token or len(token) > 100:
        return None
    row = conn.execute(
        "UPDATE sessions SET last_seen_at = now() WHERE token_hash = %s RETURNING id",
        (_hash(token),),
    ).fetchone()
    return row["id"] if row else None


def _one(conn: Conn, sql: str, params: dict[str, Any], what: str) -> dict[str, Any]:
    row = conn.execute(sql, params).fetchone()
    if row is None:
        raise NotFound(what)
    return row


def collection(conn: Conn, session: UUID | None, cid: UUID, write: bool = False) -> dict[str, Any]:
    row = _one(
        conn,
        f"SELECT col.* FROM collections col WHERE col.id = %(id)s AND {VISIBLE}",
        {"id": cid, "session": session},
        "collection",
    )
    if write:
        _require_writable(row)
    return row


def document(conn: Conn, session: UUID | None, did: UUID, write: bool = False) -> dict[str, Any]:
    row = _one(
        conn,
        "SELECT d.*, col.is_demo, col.session_id FROM documents d"
        f" JOIN collections col ON col.id = d.collection_id WHERE d.id = %(id)s AND {VISIBLE}",
        {"id": did, "session": session},
        "document",
    )
    if write:
        _require_writable(row)
    return row


def version(conn: Conn, session: UUID | None, vid: UUID, write: bool = False) -> dict[str, Any]:
    row = _one(
        conn,
        "SELECT v.*, d.title, col.is_demo, col.session_id,"
        " v.number = (SELECT max(number) FROM versions x"
        "   WHERE x.document_id = v.document_id AND x.status = 'ready') AS is_latest"
        " FROM versions v JOIN documents d ON d.id = v.document_id"
        f" JOIN collections col ON col.id = v.collection_id WHERE v.id = %(id)s AND {VISIBLE}",
        {"id": vid, "session": session},
        "document version",
    )
    if write:
        _require_writable(row)
    return row


def run(conn: Conn, session: UUID | None, rid: UUID) -> dict[str, Any]:
    """Saved answers are always private to the session that asked."""
    return _one(
        conn,
        "SELECT * FROM runs WHERE id = %(id)s AND session_id = %(session)s",
        {"id": rid, "session": session},
        "saved answer",
    )


def _require_writable(row: dict[str, Any]) -> None:
    if row["is_demo"]:
        raise AppError("read_only", "The demonstration collection is read-only.", 403)
