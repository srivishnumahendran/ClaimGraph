"""Start investigations, enforce request limits, and save or read results."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from . import access, library
from .agent.evidence import Ledger
from .agent.graph import Investigation, Result
from .agent.provider import MESSAGES, ProviderError
from .config import get_settings
from .db import Conn, connect
from .errors import AppError, where

log = logging.getLogger("claimgraph.runs")
_executor: ThreadPoolExecutor | None = None

RUN_ERRORS = {**MESSAGES, "interrupted": "The server restarted while this was running. Ask again.",
              "internal": "Something went wrong while investigating. Your question is saved; try"
                          " again."}


def ai_status(conn: Conn) -> dict[str, Any]:
    s = get_settings()
    row = conn.execute("SELECT value FROM operator_settings WHERE key = 'ai_enabled'").fetchone()
    switched_on = s.ai_enabled and (row is None or row["value"] is True)
    reason = None
    if not switched_on:
        reason = "AI answers are switched off by the operator. Search and comparison still work."
    elif not s.llm_configured:
        reason = MESSAGES["not_configured"]
    return {"available": reason is None, "reason": reason, "model": s.model,
            "provider": s.llm_provider_name, "is_local": s.llm_is_local}


def remaining(conn: Conn, session: UUID) -> int:
    s = get_settings()
    row = conn.execute(
        "SELECT count(*) FILTER (WHERE session_id = %s) AS mine, count(*) AS total FROM runs"
        " WHERE created_at > now() - interval '1 day'", (session,)).fetchone()
    assert row
    return max(0, min(s.session_runs_per_day - row["mine"], s.global_runs_per_day - row["total"]))


def start(conn: Conn, session: UUID, collection: UUID, kind: str, question: str, mode: str,
          version_ids: list[UUID] | None) -> UUID:
    s = get_settings()
    ai = ai_status(conn)
    if not ai["available"]:
        raise AppError("ai_unavailable", ai["reason"], 503)
    col = access.collection(conn, session, collection)
    scope = library.resolve_scope(conn, session, collection, mode, version_ids)
    if kind == "change" and (len(scope) != 2 or scope[0]["document_id"] != scope[1]["document_id"]):
        raise AppError("bad_scope", "Choose two versions of the same document.")
    # One lock for all counting, so concurrent requests cannot pass a limit together.
    conn.execute("SELECT pg_advisory_xact_lock(7201)")
    if remaining(conn, session) <= 0:
        raise AppError("quota", "The daily limit for AI investigations has been reached. Search"
                       " and comparison still work.", 429)
    active = conn.execute(
        "SELECT count(*) FILTER (WHERE session_id = %s) AS mine, count(*) AS total FROM runs"
        " WHERE status IN ('queued', 'running')", (session,)).fetchone()
    assert active
    if active["mine"]:
        raise AppError("busy", "Another investigation is still running. Wait for it to finish.", 429)
    if active["total"] >= s.run_queue_max:
        raise AppError("busy", "The service is busy. Try again in a minute.", 429)
    rid = uuid4()
    saved = {"mode": mode, "versions": [
        {"id": str(v["id"]), "title": v["title"], "number": v["number"], "label": v["label"],
         "is_latest": v["is_latest"]} for v in scope]}
    conn.execute(
        "INSERT INTO runs (id, session_id, collection_id, collection_name, kind, question, scope)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (rid, session, collection, col["name"], kind, question, Jsonb(saved)))
    return rid


def submit(rid: UUID) -> None:
    """Call after the creating transaction has committed."""
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(get_settings().run_workers, thread_name_prefix="run")
    _executor.submit(execute, rid)


def shutdown() -> None:
    global _executor
    if _executor:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None


def fail_interrupted(conn: Conn) -> None:
    conn.execute("UPDATE runs SET status = 'failed', error_code = 'interrupted',"
                 " finished_at = now() WHERE status IN ('queued', 'running')")


def execute(rid: UUID) -> None:
    inv = None
    try:
        with connect() as conn:
            run = conn.execute("UPDATE runs SET status = 'running' WHERE id = %s AND"
                               " status = 'queued' RETURNING *", (rid,)).fetchone()
            if run is None:
                return
            # Resolve again under the session's own access at execution time.
            scope = library.resolve_scope(conn, run["session_id"], run["collection_id"], "versions",
                                          [UUID(v["id"]) for v in run["scope"]["versions"]])
        latest = {v["id"]: v["is_latest"] for v in run["scope"]["versions"]}
        for v in scope:
            v["is_latest"] = latest[str(v["id"])]
        inv = Investigation(Ledger(run["session_id"], run["collection_id"], run["kind"], scope),
                            run["question"], get_settings(),
                            on_trace=lambda t, u: _save_progress(rid, t, u))
        result = inv.run()
        with connect() as conn:
            _save(conn, rid, result, inv)
        log.info("run=%s kind=%s outcome=%s calls=%d tools=%d seconds=%s", rid, run["kind"],
                 result.outcome, inv.usage["model_calls"], inv.usage["tool_calls"],
                 inv.usage.get("seconds"))
    except ProviderError as e:
        _fail(rid, e.code, inv)
    except AppError:
        _fail(rid, "internal", inv)
    except Exception as e:
        log.error("run=%s error=%s", rid, where(e))
        _fail(rid, "internal", inv)


def _save_progress(rid: UUID, trace: list[dict[str, Any]], usage: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute("UPDATE runs SET trace = %s, usage = %s WHERE id = %s",
                     (Jsonb(trace), Jsonb(usage), rid))


def _fail(rid: UUID, code: str, inv: Investigation | None) -> None:
    log.warning("run=%s failed code=%s", rid, code)
    with connect() as conn:
        conn.execute("UPDATE runs SET status = 'failed', error_code = %s, finished_at = now(),"
                     " usage = coalesce(%s, usage) WHERE id = %s",
                     (code, Jsonb(inv.usage) if inv else None, rid))


def _save(conn: Conn, rid: UUID, result: Result, inv: Investigation) -> None:
    versions = [c["evidence"].row["version_id"] for s in result.statements for c in s["citations"]]
    # Lock cited versions; any deleted during the run are recorded as unavailable.
    alive = {r["id"]: r for r in conn.execute(
        "SELECT * FROM versions WHERE id = ANY(%s) ORDER BY id FOR SHARE", (versions,))}
    row = conn.execute(
        "UPDATE runs SET status = 'done', outcome = %s, interpretation = %s, unresolved = %s,"
        " notices = %s, trace = %s, usage = %s, finished_at = now() WHERE id = %s RETURNING id",
        (result.outcome, result.interpretation, result.unresolved, Jsonb(result.notices),
         Jsonb(inv.trace), Jsonb(inv.usage), rid)).fetchone()
    if row is None:
        return  # the user deleted the run or their session
    for i, s in enumerate(result.statements):
        sid = uuid4()
        conn.execute("INSERT INTO statements (id, run_id, ordinal, text, unmatched_figures)"
                     " VALUES (%s, %s, %s, %s, %s)",
                     (sid, rid, i, s["text"], Jsonb(s["unmatched_figures"])))
        for j, c in enumerate(s["citations"]):
            r = c["evidence"].row
            v = alive.get(r["version_id"])
            chunk = conn.execute("SELECT id FROM chunks WHERE id = %s", (r["id"],)).fetchone()
            if v and v["text"][c["start"]:c["end"]] != c["quote"]:
                raise AssertionError("quote does not match stored text")
            where = library.locate(conn, v, c["start"], c["end"]) if v else r["location"]
            conn.execute(
                "INSERT INTO citations (id, statement_id, ordinal, chunk_id, version_id, relation,"
                " quote, quote_start, quote_end, document_title, version_number, version_label,"
                " location, was_latest) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
                " %s, %s)",
                (uuid4(), sid, j, chunk["id"] if chunk else None, r["version_id"] if v else None,
                 c["relation"], c["quote"] if v else None, c["start"] if v else None,
                 c["end"] if v else None, r["document_title"], r["version_number"],
                 r["version_label"], Jsonb(where), r["is_latest"]))


# --- reading ----------------------------------------------------------------


def get(conn: Conn, session: UUID, rid: UUID) -> dict[str, Any]:
    run = access.run(conn, session, rid)
    run.pop("session_id")
    run["error"] = RUN_ERRORS.get(run["error_code"], RUN_ERRORS["internal"]) \
        if run["error_code"] else None
    run["statements"] = conn.execute(
        "SELECT id, ordinal, text, unmatched_figures FROM statements WHERE run_id = %s"
        " ORDER BY ordinal", (rid,)).fetchall()
    cites = conn.execute(
        "SELECT c.*, v.id IS NOT NULL AS available, v.number = (SELECT max(number) FROM versions x"
        "  WHERE x.document_id = v.document_id AND x.status = 'ready') AS is_latest"
        " FROM citations c JOIN statements s ON s.id = c.statement_id"
        " LEFT JOIN versions v ON v.id = c.version_id WHERE s.run_id = %s"
        " ORDER BY s.ordinal, c.ordinal", (rid,)).fetchall()
    for n, c in enumerate(cites, start=1):
        c["n"] = n
    for s in run["statements"]:
        s["citations"] = [c for c in cites if c["statement_id"] == s["id"]]
    return run


def list_runs(conn: Conn, session: UUID, collection: UUID | None) -> list[dict[str, Any]]:
    return conn.execute(
        "SELECT id, collection_id, collection_name, kind, question, status, outcome, error_code,"
        " created_at FROM runs WHERE session_id = %(s)s"
        " AND (%(c)s::uuid IS NULL OR collection_id = %(c)s) ORDER BY created_at DESC LIMIT 100",
        {"s": session, "c": collection}).fetchall()


def graph(conn: Conn, session: UUID, run_ids: list[UUID]) -> dict[str, Any]:
    """Claims, passages and versions as nodes; stored citations as edges."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    for rid in run_ids:
        run = get(conn, session, rid)
        for s in run["statements"]:
            # A claim check's relations refer to the user's claim, so that is the node.
            is_claim = run["kind"] == "claim"
            cid = f"claim:{run['id'] if is_claim else s['id']}"
            nodes[cid] = {"id": cid, "type": "claim", "run_id": run["id"], "kind": run["kind"],
                          "label": run["question"] if is_claim else s["text"],
                          "outcome": run["outcome"]}
            for c in s["citations"]:
                pid = (f"passage:{c['version_id']}:{c['quote_start']}-{c['quote_end']}"
                       if c["available"] else f"passage:gone:{c['id']}")
                vid = f"version:{c['version_id']}" if c["available"] else f"version:gone:{c['id']}"
                nodes[pid] = {
                    "id": pid, "type": "passage", "label": c["quote"] or "Source unavailable",
                    "available": c["available"], "version_id": c["version_id"],
                    "start": c["quote_start"], "end": c["quote_end"],
                    "location": c["location"]["text"]}
                nodes[vid] = {
                    "id": vid, "type": "version", "available": c["available"],
                    "label": c["document_title"], "number": c["version_number"],
                    "version_label": c["version_label"], "is_latest": c["is_latest"]}
                for e in ({"from": cid, "to": pid, "relation": c["relation"]},
                          {"from": pid, "to": vid, "relation": "from"}):
                    if e not in edges:
                        edges.append(e)
    return {"nodes": list(nodes.values()), "edges": edges}


OUTCOMES = {"supported": "Supported by the selected sources",
            "conflicting": "Conflicting evidence", "insufficient": "Insufficient evidence"}


def export_markdown(run: dict[str, Any]) -> str:
    title = {"ask": "Question", "claim": "Claim check", "change": "Version change"}[run["kind"]]
    out = [f"# {title}", "", run["question"], "",
           f"**Result:** {OUTCOMES.get(run['outcome'] or '', 'Not completed')}", "",
           f"Collection: {run['collection_name']}  ",
           f"Asked: {run['created_at']:%Y-%m-%d %H:%M} UTC  ",
           f"Model: {', '.join(run['usage'].get('models', [])) or 'none'}", ""]
    if run["statements"]:
        out += ["## Statements from the sources", ""]
    for s in run["statements"]:
        out += [s["text"], ""]
        for c in s["citations"]:
            age = "" if c["is_latest"] or not c["available"] else ", older version"
            src = (f"{c['document_title']}, version {c['version_number']}{age},"
                   f" {c['location']['text']}")
            quote = " ".join(c["quote"].split()) if c["available"] else "Source unavailable (deleted)"
            out += [f"- [{c['n']}] {c['relation']}: {src}", f"  > {quote}"]
        if s["unmatched_figures"]:
            out.append(f"- Check: {', '.join(s['unmatched_figures'])} not found in the cited"
                       " passages")
        out.append("")
    if run["interpretation"]:
        out += ["## Model's interpretation (not a source statement)", "", run["interpretation"], ""]
    if run["unresolved"]:
        out += ["## Unresolved", "", run["unresolved"], ""]
    out += ["---", "", "The result is the model's judgement of the passages it found. It may have"
            " missed other relevant text. Quotations were matched against the stored source text."
            " That does not prove a passage supports a statement; read the passages. Missing"
            " evidence does not show that a claim is false.", ""]
    return "\n".join(out)
