import os
import sys
import tempfile
import time
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).parent))
import fake_llm

ADMIN_URL = os.environ.get("TEST_DATABASE_URL",
                           "postgresql://claimgraph:claimgraph@127.0.0.1:55439/claimgraph")
# Test groups may run at the same time, each with its own database.
DB = f"claimgraph_test_{os.environ.get('TEST_GROUP', 'all')}"
LLM = fake_llm.serve()

os.environ.update({
    "CLAIMGRAPH_DATABASE_URL": ADMIN_URL.rsplit("/", 1)[0] + "/" + DB,
    "CLAIMGRAPH_EMBEDDER": "hash",
    "CLAIMGRAPH_AI_ENABLED": "true",
    "CLAIMGRAPH_GLOBAL_RUNS_PER_DAY": "200",
    "CLAIMGRAPH_RUN_WORKERS": "2",
    "CLAIMGRAPH_RUN_QUEUE_MAX": "6",
    "CLAIMGRAPH_LLM_BASE_URL": f"http://127.0.0.1:{LLM.server_port}",
    "CLAIMGRAPH_MODEL": "scripted-test-double",
    "CLAIMGRAPH_LLM_MAX_RETRIES": "0",
    "CLAIMGRAPH_SESSION_RUNS_PER_DAY": "50",
    "PREFECT_HOME": tempfile.mkdtemp(prefix="claimgraph-prefect-"),
    "PREFECT_SERVER_ANALYTICS_ENABLED": "false",
    "PREFECT_LOGGING_LEVEL": "ERROR",
})
os.environ.pop("ANTHROPIC_API_KEY", None)

from fastapi.testclient import TestClient

from claimgraph import admin, api, ingestion
from claimgraph.config import get_settings
from claimgraph.db import connect


@pytest.fixture(scope="session", autouse=True)
def database():
    from alembic import command
    from alembic.config import Config

    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {DB}")
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    yield


@pytest.fixture(scope="session")
def app(database):
    with TestClient(api.create_app()) as client:
        yield client.app


def work():
    """Run queued ingestion jobs through the real Prefect flow."""
    while True:
        with connect() as conn:
            job = ingestion.claim_job(conn, "test-worker")
        if job is None:
            return
        ingestion.process(job, "test-worker")


class Browser:
    """One isolated browser session."""

    def __init__(self, app):
        self.http = TestClient(app, base_url="http://testserver/claimgraph/api/",
                               headers={"X-ClaimGraph": "1"})
        assert self.http.get("session").status_code == 200

    def collection(self, name="Mine"):
        return self.http.post("collections", json={"name": name}).json()["id"]

    def upload(self, cid, name, data, **form):
        if isinstance(data, str):
            data = data.encode()
        return self.http.post(f"collections/{cid}/documents", files={"file": (name, data)}, data=form)

    def revise(self, did, name, data, **form):
        if isinstance(data, str):
            data = data.encode()
        return self.http.post(f"documents/{did}/versions", files={"file": (name, data)}, data=form)

    def docs(self, cid):
        return self.http.get(f"collections/{cid}/documents").json()

    def run(self, cid, question, kind="ask", **scope):
        r = self.http.post("runs", json={"collection_id": cid, "kind": kind, "question": question,
                                         "scope": scope or {"mode": "latest"}})
        assert r.status_code == 202, r.text
        for _ in range(400):
            run = self.http.get(f"runs/{r.json()['id']}").json()
            if run["status"] in ("done", "failed"):
                return run
            time.sleep(0.05)
        raise AssertionError("run did not finish")


@pytest.fixture
def browser(app):
    return Browser(app)


@pytest.fixture
def other(app):
    return Browser(app)


@pytest.fixture(scope="session")
def demo(app):
    admin.seed_demo()
    work()
    return str(admin.DEMO_ID)


@pytest.fixture
def settings():
    s = get_settings()
    saved = s.model_dump()
    yield s
    for k, v in saved.items():
        setattr(s, k, v)
