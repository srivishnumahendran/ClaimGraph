"""Lexical, vector and hybrid retrieval.

Visibility, version scope and index configuration are part of the SQL that
selects candidates, so out-of-scope text is never fetched and then discarded.
Vector search is an exact scan of the versions in scope: collections are small
and an approximate index would lose recall under these filters.
"""

from typing import Any
from uuid import UUID

from . import access
from .db import Conn
from .embeddings import get_embedder, index_config_id
from .text import location

MODES = ("lexical", "semantic", "hybrid")
RRF_K = 60
POOL = 30

_SELECT = """
    SELECT c.id, c.version_id, c.text, c.section, c.char_start, c.char_end, c.page_index,
           c.page_label, c.line_start, c.line_end, v.document_id, v.number AS version_number,
           v.label AS version_label, v.document_date, v.uploaded_at, d.title AS document_title,
           v.number = (SELECT max(number) FROM versions x WHERE x.document_id = v.document_id
                       AND x.status = 'ready') AS is_latest"""
_FROM = f"""
    FROM chunks c JOIN versions v ON v.id = c.version_id
    JOIN documents d ON d.id = v.document_id JOIN collections col ON col.id = v.collection_id
    WHERE {access.VISIBLE} AND col.id = %(collection)s AND v.id = ANY(%(versions)s)
      AND v.status = 'ready' AND c.index_config_id = %(config)s"""


def _params(session: UUID | None, collection: UUID, versions: list[UUID]) -> dict[str, Any]:
    return {"session": session, "collection": collection, "versions": versions,
            "config": index_config_id()}


def search(conn: Conn, session: UUID | None, collection: UUID, versions: list[UUID], query: str,
           mode: str = "hybrid", k: int = 6) -> list[dict[str, Any]]:
    query = query.strip()[:1000]
    p = _params(session, collection, versions)
    if mode == "lexical":
        rows = _lexical(conn, p, query, k)
    elif mode == "semantic":
        rows = _semantic(conn, p, query, k)
    else:
        rows = fuse(_lexical(conn, p, query, POOL), _semantic(conn, p, query, POOL))[:k]
    for r in rows:
        r["location"] = location(r)
    return rows


def _lexical(conn: Conn, p: dict[str, Any], query: str, k: int) -> list[dict[str, Any]]:
    # Any query word may match; ts_rank_cd orders by weight and proximity.
    return conn.execute(
        "WITH q AS (SELECT string_agg(quote_literal(lexeme), ' | ')::tsquery AS q"
        " FROM unnest(to_tsvector('english', %(query)s)))"
        f"{_SELECT}, ts_rank_cd(c.tsv, (SELECT q FROM q), 1) AS score {_FROM}"
        " AND c.tsv @@ (SELECT q FROM q) ORDER BY score DESC, c.id LIMIT %(k)s",
        {**p, "query": query, "k": k}).fetchall()


def _semantic(conn: Conn, p: dict[str, Any], query: str, k: int) -> list[dict[str, Any]]:
    return conn.execute(
        f"{_SELECT}, 1 - (c.embedding <=> %(vec)s) AS score {_FROM}"
        " ORDER BY c.embedding <=> %(vec)s, c.id LIMIT %(k)s",
        {**p, "vec": get_embedder().query(query), "k": k}).fetchall()


def fuse(*rankings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reciprocal rank fusion: score = sum of 1 / (60 + rank)."""
    rows: dict[UUID, dict[str, Any]] = {}
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        for rank, row in enumerate(ranking, start=1):
            rows.setdefault(row["id"], row)
            scores[row["id"]] = scores.get(row["id"], 0.0) + 1 / (RRF_K + rank)
    order = sorted(rows, key=lambda i: (-scores[i], str(i)))
    return [{**rows[i], "score": scores[i]} for i in order]


def get_chunks(conn: Conn, session: UUID | None, collection: UUID, versions: list[UUID],
               where: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch chunks under the same filters. `where` is a constant from this package."""
    rows = conn.execute(f"{_SELECT} {_FROM} AND {where} ORDER BY c.version_id, c.ordinal",
                        {**_params(session, collection, versions), **params}).fetchall()
    for r in rows:
        r["location"] = location(r)
    return rows
