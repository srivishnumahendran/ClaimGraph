"""One session must not reach another session's documents by any route."""

import asyncio
import json
import os
import sys
from uuid import uuid4

import pytest
from conftest import Browser, work
from mcp import Client, StdioServerParameters

from claimgraph import ingestion, mcp_server, retrieval
from claimgraph.api import COOKIE
from claimgraph.db import connect

SECRET = "The launch code is heliotrope seven."


def make_owned(browser):
    cid = browser.collection("Private")
    v1 = browser.upload(cid, "a.txt", SECRET).json()
    work()
    v2 = browser.revise(v1["document_id"], "a.txt", SECRET + " Now it is eight.").json()
    work()
    run = browser.run(cid, "What is the launch code?")
    with connect() as conn:
        chunk = conn.execute("SELECT id FROM chunks WHERE version_id = %s", (v1["id"],)).fetchone()
        session = conn.execute("SELECT session_id FROM collections WHERE id = %s", (cid,)).fetchone()
    return {"cid": cid, "did": v1["document_id"], "v1": v1["id"], "v2": v2["id"], "run": run["id"],
            "chunk": chunk["id"], "session": session["session_id"], "browser": browser}


@pytest.fixture(scope="module")
def owned(app):
    """Shared: these tests only try, and fail, to reach or change it."""
    return make_owned(Browser(app))


ROUTES = [
    ("GET", "collections/{cid}/documents", None),
    ("DELETE", "collections/{cid}", None),
    ("DELETE", "documents/{did}", None),
    ("POST", "versions/{v1}/retry", None),
    ("GET", "versions/{v1}/excerpt?start=0&end=10", None),
    ("GET", "compare?old={v1}&new={v2}", None),
    ("POST", "collections/{cid}/search", {"query": "launch code"}),
    ("POST", "runs", {"collection_id": "{cid}", "kind": "ask", "question": "launch code?"}),
    ("GET", "runs/{run}", None),
    ("GET", "runs/{run}/export", None),
    ("GET", "runs/{run}/graph", None),
    ("GET", "collections/{cid}/graph", None),
    ("DELETE", "runs/{run}", None),
]


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_other_session_gets_not_found(owned, other, method, path, body):
    body = json.loads(json.dumps(body).replace("{cid}", owned["cid"])) if body else None
    r = other.http.request(method, path.format(**owned), json=body)
    assert r.status_code == 404 and "heliotrope" not in r.text
    # The same answer as for an id that does not exist.
    ghost = {k: str(uuid4()) for k in owned if k != "browser"}
    body = json.loads(json.dumps(body).replace(owned["cid"], ghost["cid"])) if body else None
    r2 = other.http.request(method, path.format(**ghost), json=body)
    assert (r2.status_code, r2.json()) == (r.status_code, r.json())


def test_other_session_cannot_upload_into_it(owned, other):
    assert other.upload(owned["cid"], "x.txt", "injected").status_code == 404
    assert other.revise(owned["did"], "x.txt", "injected").status_code == 404


def test_foreign_versions_cannot_join_a_scope(owned, other, demo):
    scope = {"mode": "versions", "version_ids": [owned["v1"]]}
    mine = other.collection()
    other.upload(mine, "m.txt", "My own text.")
    work()
    for cid in (mine, demo):
        assert other.http.post(f"collections/{cid}/search",
                               json={"query": "launch", "scope": scope}).status_code == 404
        assert other.http.post("runs", json={"collection_id": cid, "kind": "ask", "question": "q",
                                             "scope": scope}).status_code == 404


@pytest.mark.parametrize("mode", retrieval.MODES)
def test_retrieval_sql_filters_by_session(owned, mode):
    with connect() as conn:
        args = (owned["cid"], [owned["v1"], owned["v2"]], "launch code", mode)
        assert retrieval.search(conn, owned["session"], *args)
        assert retrieval.search(conn, uuid4(), *args) == []
        assert retrieval.search(conn, None, *args) == []


def test_lists_contain_only_visible_items(owned, other, demo):
    assert [c["id"] for c in other.http.get("collections").json()] == [demo]
    assert other.http.get("runs").json() == []


def mcp_call(server, passage):
    async def go():
        async with Client(server) as client:
            tools = (await client.list_tools()).tools
            res = await client.call_tool("inspect_passage", {"passage_id": str(passage)})
            return [t.name for t in tools], tools[0], res

    return asyncio.run(go())


def test_mcp_tool_enforces_session_and_version_scope(owned):
    P = mcp_server.Principal
    names, tool, ok = mcp_call(mcp_server.build(P(owned["session"])), owned["chunk"])
    assert names == ["inspect_passage"] and tool.annotations.read_only_hint
    assert set(tool.input_schema["properties"]) == {"passage_id", "context_chars"}
    assert ok.structured_content["text"] == SECRET
    from uuid import UUID
    for principal in (P(uuid4()), P(None), P(owned["session"], frozenset([UUID(owned["v2"])]))):
        _, _, res = mcp_call(mcp_server.build(principal), owned["chunk"])
        assert res.is_error and "heliotrope" not in str(res.content)
    for bad in ("../../etc/passwd", "http://example.com", "'; DROP TABLE chunks; --"):
        _, _, res = mcp_call(mcp_server.build(P(owned["session"])), bad)
        assert res.is_error


def test_mcp_over_stdio_uses_the_session_token(owned):
    token = owned["browser"].http.cookies.get(COOKIE)

    def params(**env):
        return StdioServerParameters(command=sys.executable, args=["-m", "claimgraph.mcp_server"],
                                     env={**os.environ, **env})

    _, _, ok = mcp_call(params(CLAIMGRAPH_SESSION_TOKEN=token), owned["chunk"])
    assert ok.structured_content["text"] == SECRET
    _, _, denied = mcp_call(params(), owned["chunk"])
    assert denied.is_error


def test_job_with_a_mismatched_owner_is_not_processed(owned, other):
    v = other.upload(other.collection(), "b.txt", "Belongs to other.").json()
    with connect() as conn:
        conn.execute("UPDATE ingest_jobs SET session_id = %s WHERE version_id = %s",
                     (owned["session"], v["id"]))
        job = ingestion.claim_job(conn, "w")
    assert ingestion.process(job, "w") == "lost"
    with connect() as conn:
        conn.execute("DELETE FROM versions WHERE id = %s", (v["id"],))


def test_demo_is_readable_but_not_writable(browser, demo):
    docs = browser.docs(demo)
    d, v = docs[0]["id"], docs[0]["versions"][0]["id"]
    assert browser.http.get(f"versions/{v}/excerpt?start=0&end=10").status_code == 200
    for r in (browser.upload(demo, "x.txt", "no"), browser.revise(d, "x.txt", "no"),
              browser.http.delete(f"documents/{d}"), browser.http.delete(f"collections/{demo}"),
              browser.http.post(f"versions/{v}/retry")):
        assert r.status_code == 403 and r.json()["error"]["code"] == "read_only"


def test_requests_without_session_or_marker_are_refused(app, browser):
    from fastapi.testclient import TestClient

    anon = TestClient(app, base_url="http://testserver/claimgraph/api/")
    assert anon.get("collections").status_code == 401
    browser.http.headers.pop("X-ClaimGraph")
    assert browser.http.post("collections", json={"name": "forged"}).status_code == 403


def test_owner_still_has_everything_after_the_attempts(owned):
    b = owned["browser"]
    assert len(b.docs(owned["cid"])[0]["versions"]) == 2
    assert b.http.get(f"runs/{owned['run']}").json()["outcome"] == "supported"


def test_deleting_the_session_removes_everything(browser):
    owned = make_owned(browser)
    assert browser.http.delete("session").status_code == 204
    with connect() as conn:
        for table, col in (("collections", "id"), ("documents", "collection_id"),
                           ("versions", "collection_id"), ("ingest_jobs", "collection_id")):
            assert conn.execute(f"SELECT 1 FROM {table} WHERE {col} = %s",
                                (owned["cid"],)).fetchone() is None
        assert conn.execute("SELECT 1 FROM version_files WHERE version_id = %s",
                            (owned["v1"],)).fetchone() is None
        assert conn.execute("SELECT 1 FROM runs WHERE id = %s", (owned["run"],)).fetchone() is None
