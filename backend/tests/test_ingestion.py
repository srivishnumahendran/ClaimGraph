"""The real Prefect flow against a real database."""

from pathlib import Path

import pytest
from conftest import work

from claimgraph import admin, embeddings, ingestion
from claimgraph.db import connect

DEMO = Path(__file__).parents[2] / "demo_corpus"
PDF = (DEMO / "refund-policy-2025-01.pdf").read_bytes()


def one(sql, *args):
    with connect() as conn:
        return conn.execute(sql, args).fetchone()


def chunks(vid):
    with connect() as conn:
        return conn.execute("SELECT id, ordinal, text, index_config_id FROM chunks"
                            " WHERE version_id = %s ORDER BY ordinal", (vid,)).fetchall()


def test_pdf_and_text_are_ingested(browser):
    cid = browser.collection()
    browser.upload(cid, "refund.pdf", PDF, title="Refunds", document_date="2025-01-20")
    browser.upload(cid, "notes.txt", "Alpha line.\n\nBeta line.")
    work()
    by_title = {d["title"]: d["versions"][0] for d in browser.docs(cid)}
    pdf, txt = by_title["Refunds"], by_title["notes"]
    assert (pdf["status"], pdf["page_count"], pdf["document_date"]) == ("ready", 2, "2025-01-20")
    assert (txt["status"], txt["page_count"], txt["document_date"]) == ("ready", None, None)
    job = one("SELECT * FROM ingest_jobs WHERE version_id = %s", pdf["id"])
    assert job["status"] == "done" and job["flow_run_id"]


def test_duplicate_upload_returns_the_existing_version(browser):
    cid = browser.collection()
    first = browser.upload(cid, "a.txt", "Same content here.").json()
    again = browser.upload(cid, "renamed.txt", "Same content here.").json()
    as_version = browser.revise(first["document_id"], "a.txt", "Same content here.").json()
    assert not first["duplicate"] and again["duplicate"] and as_version["duplicate"]
    assert {first["id"]} == {again["id"], as_version["id"]}
    assert len(browser.docs(cid)) == 1


def test_new_version_preserves_the_old_one(browser):
    cid = browser.collection()
    v1 = browser.upload(cid, "a.txt", "The limit is five.").json()
    work()
    before = chunks(v1["id"])
    v2 = browser.revise(v1["document_id"], "a.txt", "The limit is nine.").json()
    versions = browser.docs(cid)[0]["versions"]
    assert [(v["number"], v["is_latest"]) for v in versions] == [(2, False), (1, True)]
    work()  # only a ready version becomes the latest
    versions = browser.docs(cid)[0]["versions"]
    assert [(v["number"], v["is_latest"]) for v in versions] == [(2, True), (1, False)]
    assert chunks(v1["id"]) == before and v2["number"] == 2


def test_interrupted_job_is_recovered_without_duplicates(browser):
    cid = browser.collection()
    v = browser.upload(cid, "a.txt", "\n\n".join(f"Paragraph {i}. " + "word " * 120
                                                for i in range(8))).json()
    with connect() as conn:  # a worker takes the job, then disappears
        dead = ingestion.claim_job(conn, "dead-worker")
    assert str(dead["version_id"]) == v["id"]
    with connect() as conn:
        assert ingestion.claim_job(conn, "second") is None  # the lease still protects it
        conn.execute("UPDATE ingest_jobs SET lease_until = now() - interval '1 second'"
                     " WHERE id = %s", (dead["id"],))
    work()
    done = chunks(v["id"])
    assert len(done) == 8 and one("SELECT attempts FROM ingest_jobs WHERE id = %s",
                                  dead["id"])["attempts"] == 2
    # The first worker comes back late: it no longer holds the job and writes nothing.
    assert ingestion.process(dead, "dead-worker") == "lost"
    assert chunks(v["id"]) == done


def test_repeated_interruption_ends_in_a_retryable_failure(browser):
    cid = browser.collection()
    v = browser.upload(cid, "a.txt", "Crash me repeatedly.").json()
    for _ in range(3):
        with connect() as conn:
            assert ingestion.claim_job(conn, "crashy")
            conn.execute("UPDATE ingest_jobs SET lease_until = now() - interval '1 second'"
                         " WHERE version_id = %s", (v["id"],))
    with connect() as conn:
        assert ingestion.claim_job(conn, "crashy") is None
    shown = browser.docs(cid)[0]["versions"][0]
    assert (shown["status"], shown["error_code"]) == ("failed", "interrupted")
    assert browser.http.post(f"versions/{v['id']}/retry").status_code == 202
    work()
    assert browser.docs(cid)[0]["versions"][0]["status"] == "ready"
    assert browser.http.post(f"versions/{v['id']}/retry").status_code == 409


def test_transient_embedding_failure_is_retried_by_prefect(browser, monkeypatch):
    cid = browser.collection()
    v = browser.upload(cid, "a.txt", "Flaky embedding.").json()
    real, calls = embeddings.get_embedder(), []

    class Flaky:
        def documents(self, texts):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("temporary")
            return real.documents(texts)

    monkeypatch.setattr(ingestion, "get_embedder", lambda: Flaky())
    work()
    assert len(calls) == 2 and len(chunks(v["id"])) == 1
    assert one("SELECT attempts FROM ingest_jobs WHERE version_id = %s", v["id"])["attempts"] == 1


def test_permanent_problem_fails_once_with_a_clear_message(browser):
    from test_units import _pdf

    cid = browser.collection()
    browser.upload(cid, "scan.pdf", _pdf())
    work()
    v = browser.docs(cid)[0]["versions"][0]
    assert v["error_code"] == "ocr_required" and "OCR required" in v["error_message"]
    assert v["attempts"] == 1


def test_document_deleted_while_processing(browser):
    cid = browser.collection()
    v = browser.upload(cid, "a.txt", "Going away.").json()
    with connect() as conn:
        job = ingestion.claim_job(conn, "w")
    browser.http.delete(f"documents/{v['document_id']}")
    assert ingestion.process(job, "w") == "lost"
    assert chunks(v["id"]) == []


def test_changed_settings_never_mix_and_reindex_keeps_citations(browser, monkeypatch):
    cid = browser.collection()
    v = browser.upload(cid, "a.txt", "The deposit is forty dollars per booking.").json()
    work()
    run = browser.run(cid, "What is the deposit?")
    cited = run["statements"][0]["citations"][0]
    monkeypatch.setitem(embeddings.HashEmbedder.settings, "model", "test-only-hash-v2")
    r = browser.http.post(f"collections/{cid}/search", json={"query": "deposit"})
    assert r.json()["error"]["code"] == "empty_scope"  # old vectors are not searched
    admin.reindex()
    work()
    configs = {c["index_config_id"] for c in chunks(v["id"])}
    assert configs == {embeddings.index_config_id()} and len(chunks(v["id"])) == 1
    after = browser.http.get(f"runs/{run['id']}").json()["statements"][0]["citations"][0]
    assert after["available"] and after["quote"] == cited["quote"]
    monkeypatch.undo()
    admin.reindex()
    work()


@pytest.mark.parametrize("limit,value", [("max_versions_per_session", 1), ("max_session_bytes", 30)])
def test_storage_quota(browser, settings, limit, value):
    setattr(settings, limit, value)
    cid = browser.collection()
    assert browser.upload(cid, "a.txt", "First file fits here.").status_code == 201
    r = browser.upload(cid, "b.txt", "Second file does not.")
    assert r.status_code == 409 and r.json()["error"]["code"] == "quota"


def test_oversized_upload_is_refused(browser, settings):
    cid = browser.collection()
    r = browser.upload(cid, "a.txt", b"x" * (settings.max_upload_bytes + 1))
    assert r.status_code == 413
    r = browser.upload(cid, "a.txt", b"x" * (settings.max_upload_bytes + 100_000))
    assert r.status_code == 413
