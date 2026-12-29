"""Operator commands: python -m claimgraph.admin <command>"""

import argparse
import json
from datetime import date
from uuid import UUID

from psycopg.types.json import Jsonb

from . import library
from .config import get_settings
from .db import close, connect
from .embeddings import index_config_id

DEMO_ID = UUID("5e2f4c1a-0000-4000-8000-c1a16e9a0001")


def seed_demo() -> None:
    """Load the synthetic demonstration collection. Safe to repeat."""
    root = get_settings().demo_dir
    manifest = json.loads((root / "manifest.json").read_text())
    added = 0
    with connect() as conn:
        conn.execute(
            "INSERT INTO collections (id, is_demo, name, description) VALUES (%s, true, %s, %s)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name,"
            " description = excluded.description",
            (DEMO_ID, manifest["name"], manifest["description"]))
        for doc in manifest["documents"]:
            existing = conn.execute("SELECT id FROM documents WHERE collection_id = %s"
                                    " AND title = %s", (DEMO_ID, doc["title"])).fetchone()
            did = existing["id"] if existing else None
            for v in doc["versions"]:
                path = root / v["file"]
                row = library.add_version(
                    conn, None, DEMO_ID, data=path.read_bytes(), filename=path.name,
                    document_id=did, title=doc["title"], label=v["label"],
                    document_date=date.fromisoformat(v["date"]) if v.get("date") else None,
                    demo_seed=True)
                did = row["document_id"]
                added += not row["duplicate"]
    print(f"demo collection ready: {added} new version(s) queued")


def reindex() -> None:
    """Queue every version whose index was built with other settings."""
    with connect() as conn:
        n = conn.execute(
            "WITH stale AS (UPDATE versions SET status = 'queued' WHERE status = 'ready'"
            " AND index_config_id IS DISTINCT FROM %s RETURNING id)"
            " UPDATE ingest_jobs SET status = 'queued', stage = 'queued', attempts = 0,"
            " lease_owner = NULL, lease_until = NULL FROM stale WHERE version_id = stale.id",
            (index_config_id(),)).rowcount
    print(f"{n} version(s) queued for re-indexing")


def set_ai(on: bool) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO operator_settings (key, value) VALUES ('ai_enabled', %s)"
                     " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = now()",
                     (Jsonb(on),))
    if on and not get_settings().ai_enabled:
        print("AI answers stay off: CLAIMGRAPH_AI_ENABLED is not true. Set it in .env and restart.")
    else:
        print(f"AI answers are now {'on' if on else 'off'}")


def usage() -> None:
    with connect() as conn:
        for r in conn.execute(
            "SELECT date_trunc('day', created_at)::date AS day, count(*) AS runs,"
            " count(*) FILTER (WHERE status = 'failed') AS failed,"
            " sum((usage->>'model_calls')::int) AS model_calls,"
            " sum((usage->>'input_tokens')::int) AS input_tokens,"
            " sum((usage->>'cache_read_tokens')::int) AS cache_read_tokens,"
            " sum((usage->>'cache_write_tokens')::int) AS cache_write_tokens,"
            " sum((usage->>'output_tokens')::int) AS output_tokens"
            " FROM runs GROUP BY 1 ORDER BY 1 DESC LIMIT 31"):
            print(json.dumps(r, default=str))


def create_session() -> None:
    """Print a new session token, for MCP clients and evaluation. Treat it as a secret."""
    from . import access

    with connect() as conn:
        _, token = access.create_session(conn)
    print(token)


def main() -> None:
    p = argparse.ArgumentParser(prog="claimgraph.admin", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("seed-demo", "reindex", "usage", "create-session"):
        sub.add_parser(name)
    sub.add_parser("ai").add_argument("state", choices=["on", "off"])
    a = p.parse_args()
    {"seed-demo": seed_demo, "reindex": reindex, "usage": usage, "create-session": create_session,
     "ai": lambda: set_ai(a.state == "on")}[a.command]()
    close()


if __name__ == "__main__":
    main()
