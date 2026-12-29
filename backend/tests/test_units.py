"""Pure logic: text, citations, diffs, extraction."""

import io
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from claimgraph.agent.provider import written_call
from claimgraph.citations import find_quote, unmatched_figures
from claimgraph.config import Settings
from claimgraph.diffing import compare
from claimgraph.embeddings import OnnxEmbedder
from claimgraph.errors import IngestError
from claimgraph.extract import extract, sniff
from claimgraph.retrieval import fuse
from claimgraph.text import CHUNKER, chunk_text, normalise

DEMO = Path(__file__).parents[2] / "demo_corpus"
MODEL = Path(__file__).parents[2] / "models/bge-small-en-v1.5/model.onnx"


def load(name):
    data = (DEMO / name).read_bytes()
    return extract(sniff(name, data), data)


@pytest.mark.parametrize("name", [p.name for p in DEMO.glob("*-20*")])
def test_chunks_are_exact_slices_and_cover_the_text(name):
    doc = load(name)
    chunks = chunk_text(doc.text, doc.pages, name.endswith(".md"))
    assert all(c.text == doc.text[c.char_start:c.char_end] for c in chunks)
    assert all(a.char_end <= b.char_start for a, b in zip(chunks, chunks[1:], strict=False))
    covered = "".join(c.text for c in chunks)
    body = "\n".join(ln for ln in doc.text.split("\n")
                     if not (name.endswith(".md") and ln.startswith("#")))
    assert sorted("".join(covered.split())) == sorted("".join(body.split()))


def test_long_paragraph_is_split_within_the_limit():
    text = "Word " * 1000 + "\n\n" + "x" * 5000
    chunks = chunk_text(text, None, False)
    assert max(len(c.text) for c in chunks) <= CHUNKER["max_chars"]


def test_normalise_keeps_line_numbers():
    raw = "a\r\nb\u00a0c  \r\n\r\nd\x07"
    assert normalise(raw) == "a\nb c\n\nd"


def test_pdf_page_index_is_separate_from_printed_label():
    doc = load("sla-2025-06.pdf")
    assert [(p["index"], p["label"]) for p in doc.pages] == [(1, "i"), (2, "1"), (3, "2")]
    assert [p["label"] for p in load("refund-policy-2025-01.pdf").pages] == [None, None]


@pytest.mark.parametrize("name,data,code", [
    ("a.docx", b"PK\x03\x04", "unsupported_type"),
    ("a.pdf", b"plain text", "type_mismatch"),
    ("a.txt", b"%PDF-1.7 ...", "type_mismatch"),
    ("a.txt", b"  \n", "empty_file"),
    ("a.txt", b"\xff\xfe\x00bad", "not_utf8"),
    ("a.txt", b"abc\x00def", "binary_file"),
])
def test_rejected_uploads(name, data, code):
    with pytest.raises(IngestError) as e:
        sniff(name, data)
    assert e.value.code == code


def _pdf(pages=1, password=None):
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(200, 200)
    if password:
        w.encrypt(password)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


@pytest.mark.parametrize("data,code", [
    (_pdf(), "ocr_required"),
    (_pdf(password="x"), "encrypted"),
    (_pdf(pages=201), "too_many_pages"),
    (b"%PDF-1.7\n garbage", "parse_failed"),
])
def test_unreadable_pdfs(data, code):
    with pytest.raises(IngestError) as e:
        extract("application/pdf", data)
    assert e.value.code == code


def test_partly_scanned_pdf_reports_the_empty_pages():
    w = PdfWriter()
    w.append(PdfReader(DEMO / "refund-policy-2025-01.pdf"))
    w.add_blank_page(200, 200)
    out = io.BytesIO()
    w.write(out)
    doc = extract("application/pdf", out.getvalue())
    assert "page(s) 3" in doc.notes[0]


def test_find_quote_returns_the_stored_text():
    src = "The **annual** plan\ncosts  “$21” – per user."
    span = find_quote('annual plan costs "$21" - per', src)
    assert src[slice(*span)] == "annual** plan\ncosts  “$21” – per"
    assert find_quote("annual plan costs $22", src) is None
    assert find_quote("plan", src) is None  # too short to be evidence


def test_unmatched_figures():
    assert unmatched_figures("It is $21 for 1,000 users in 2026", ["$21 and 1000"]) == ["2026"]


def test_fusion_rewards_agreement():
    a, b, c = {"id": "a"}, {"id": "b"}, {"id": "c"}
    assert [r["id"] for r in fuse([a, b], [b, c])] == ["b", "a", "c"]


def test_compare_reports_exact_changes():
    old = {"text": load("pricing-2025-02.md").text, "media_type": "text/markdown"}
    new = {"text": load("pricing-2025-09.md").text, "media_type": "text/markdown"}
    hunks = compare(old, new)
    for h in hunks:
        for side, v in (("before", old), ("after", new)):
            if h[side]:
                assert v["text"][h[side]["start"]:h[side]["end"]] == h[side]["text"]
    changed = " ".join(h["before"]["text"] for h in hunks if h["before"])
    assert "$18" in changed and "10% discount" in changed and "Free trial" not in changed
    assert compare(old, old) == []


def test_pdf_reflow_is_not_a_change():
    a = {"text": "One sentence\nhere. Two.", "media_type": "application/pdf"}
    b = {"text": "One\nsentence here. Two.", "media_type": "application/pdf"}
    assert compare(a, b) == []


@pytest.mark.skipif(not MODEL.exists(), reason="run scripts/fetch_model.sh to test the real model")
def test_real_embedding_model():
    e = OnnxEmbedder()
    texts = ["Removed files are purged from the recycle bin after two weeks.",
             "The desktop app is available for macOS.", "word " * 2000]
    vecs = e.documents(texts)
    assert vecs.shape == (3, 384)
    assert abs((vecs ** 2).sum(axis=1) - 1).max() < 1e-4
    # Padding must not change a result, and meaning must beat unrelated text.
    assert abs(e.documents(texts[:1])[0] - vecs[0]).max() < 1e-4
    q = e.query("How long are deleted items kept?")
    assert q @ vecs[0] > q @ vecs[1] + 0.1


@pytest.mark.parametrize("text, name", [
    ('{"name": "read_passage", "arguments": {"passage": "P1"}}', "read_passage"),
    ('```json\n{"status": "supported", "statements": []}\n```', "submit_answer"),
    ('{"name": "delete_everything", "arguments": {}}', None),
    ('{"name": "read_passage", "arguments": "P1"}', None),
    ("Status: insufficient {not json}", None), ("plain prose", None), ("[1, 2]", None)])
def test_written_call_accepts_only_known_tools(text, name):
    call = written_call(text, {"read_passage", "submit_answer"})
    assert (call.name if call else None) == name


def test_a_key_alone_does_not_switch_ai_on(monkeypatch):
    for name in ("AI_ENABLED", "LLM_BASE_URL", "SESSION_RUNS_PER_DAY", "GLOBAL_RUNS_PER_DAY",
                 "RUN_WORKERS", "RUN_QUEUE_MAX"):
        monkeypatch.delenv(f"CLAIMGRAPH_{name}", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder")
    s = Settings()
    assert s.llm_configured and not s.ai_enabled
    assert (s.session_runs_per_day, s.global_runs_per_day, s.run_workers, s.run_queue_max) == (
        5, 10, 1, 3)
