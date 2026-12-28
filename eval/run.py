"""Evaluation runner. See PROTOCOL.md.

  python eval/run.py retrieval dev|heldout
  python eval/run.py answers dev|heldout --url http://127.0.0.1:8080/claimgraph
      [--only d01,d02] [--resume]

Needs direct database access (CLAIMGRAPH_DATABASE_URL) to check labels and stored text.
"""

import argparse
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from claimgraph import library, retrieval  # noqa: E402
from claimgraph.access import find_session  # noqa: E402
from claimgraph.admin import DEMO_ID  # noqa: E402
from claimgraph.api import COOKIE  # noqa: E402
from claimgraph.db import close, connect  # noqa: E402

FIXTURES = {"fixtures-dev": "partner-note.txt", "fixtures-heldout": "pilot-feedback.md"}


class Client:
    def __init__(self, url: str):
        self.http = httpx.Client(base_url=f"{url}/api/", headers={"X-ClaimGraph": "1"}, timeout=60)
        self.http.get("session").raise_for_status()
        self.corpora = {"demo": str(DEMO_ID)}

    def corpus(self, name: str) -> str:
        if name not in self.corpora:
            cid = self.http.post("collections", json={"name": name}).json()["id"]
            path = HERE / "fixtures" / FIXTURES[name]
            self.http.post(f"collections/{cid}/documents",
                           files={"file": (path.name, path.read_bytes())}).raise_for_status()
            while self.http.get(f"collections/{cid}/documents").json()[0]["versions"][0][
                    "status"] not in ("ready", "failed"):
                time.sleep(0.5)
            self.corpora[name] = cid
        return self.corpora[name]

    def files(self, cid: str) -> dict[str, str]:
        return {v["filename"]: v["id"]
                for d in self.http.get(f"collections/{cid}/documents").json() for v in d["versions"]}

    def scope(self, case: dict[str, Any], files: dict[str, str]) -> dict[str, Any]:
        if isinstance(case["scope"], list):
            return {"mode": "versions", "version_ids": [files[f] for f in case["scope"]]}
        return {"mode": case["scope"]}


def spans(case: dict[str, Any], files: dict[str, str]) -> list[tuple[str, int, int]]:
    """Locate each labelled passage in the stored text."""
    out = []
    with connect() as conn:
        for e in case["evidence"]:
            text = conn.execute("SELECT text FROM versions WHERE id = %s",
                                (files[e["file"]],)).fetchone()["text"]
            m = re.search(r"\s+".join(map(re.escape, e["contains"].split())), text)
            if not m:
                raise SystemExit(f"{case['id']}: label not found in {e['file']}: {e['contains']}")
            out.append((files[e["file"]], m.start(), m.end()))
    return out


def covers(vid: Any, start: int, end: int, span: tuple[str, int, int]) -> bool:
    return str(vid) == span[0] and start < span[2] and end > span[1]


def evaluate_retrieval(cases: list[dict[str, Any]], url: str) -> dict[str, Any]:
    client = Client(url)
    rows: dict[str, list[dict[str, Any]]] = {m: [] for m in retrieval.MODES}
    with connect() as conn:
        session = find_session(conn, client.http.cookies.get(COOKIE))
    for case in cases:
        if not case["evidence"] or case["kind"] == "change":
            continue
        cid = client.corpus(case["corpus"])
        files = client.files(cid)
        gold = spans(case, files)
        s = client.scope(case, files)
        with connect() as conn:
            versions = [v["id"] for v in library.resolve_scope(
                conn, session, UUID(cid), s["mode"], [UUID(v) for v in s.get("version_ids", [])])]
            for mode in retrieval.MODES:
                t = time.perf_counter()
                found = retrieval.search(conn, session, UUID(cid), versions, case["question"], mode, 5)
                ms = (time.perf_counter() - t) * 1000
                ranks = [next((i for i, r in enumerate(found, 1) if covers(
                    r["version_id"], r["char_start"], r["char_end"], g)), None) for g in gold]
                rows[mode].append({"id": case["id"], "ranks": ranks, "ms": round(ms, 1)})
    out = {}
    for mode, results in rows.items():
        ranks = [r for x in results for r in x["ranks"]]
        out[mode] = {
            "passages": len(ranks), "cases": len(results),
            **{f"recall@{k}": sum(r is not None and r <= k for r in ranks) for k in (1, 3, 5)},
            "full_evidence@5": sum(all(x["ranks"]) for x in results),
            "median_ms": statistics.median(x["ms"] for x in results),
            "missed": [x["id"] for x in results if not all(x["ranks"])], "detail": results}
    return out


def answer(client: Client, case: dict[str, Any]) -> dict[str, Any]:
    cid = client.corpus(case["corpus"])
    files = client.files(cid)
    scope = client.scope(case, files)
    r = client.http.post("runs", json={"collection_id": cid, "kind": case["kind"],
                                       "question": case["question"], "scope": scope})
    if r.status_code != 202:
        raise SystemExit(f"{case['id']}: {r.text}")
    while True:
        run = client.http.get(f"runs/{r.json()['id']}").json()
        if run["status"] in ("done", "failed"):
            break
        time.sleep(1)
    return score(case, run, files)


def score(case: dict[str, Any], run: dict[str, Any], files: dict[str, str]) -> dict[str, Any]:
    stated = "\n".join(s["text"] for s in run["statements"])
    searched = stated
    if run["outcome"] == "insufficient":
        searched += "\n" + (run["unresolved"] or "") + "\n" + (run["interpretation"] or "")
    gold = spans(case, files)
    allowed = {v["id"] for v in run["scope"]["versions"]}
    cites = [c for s in run["statements"] for c in s["citations"]]
    valid = stale = 0
    with connect() as conn:
        for c in cites:
            row = conn.execute("SELECT text FROM versions WHERE id = %s", (c["version_id"],)).fetchone()
            exact = row and row["text"][c["quote_start"]:c["quote_end"]] == c["quote"]
            valid += bool(exact and c["version_id"] in allowed)
            latest = conn.execute(
                "SELECT number = (SELECT max(number) FROM versions x WHERE x.document_id ="
                " v.document_id AND x.status = 'ready') AS latest FROM versions v WHERE id = %s",
                (c["version_id"],)).fetchone()["latest"]
            stale += c["version_id"] not in allowed or (not latest and c["is_latest"] is not False)
    hits = [any(covers(c["version_id"], c["quote_start"], c["quote_end"], g) for c in cites)
            for g in gold]
    outcome_ok = run["status"] == "done" and run["outcome"] in case["expected_outcomes"]
    missing = [p for p in case["facts"] if not re.search(p, searched)]
    forbidden = [p for p in case["forbidden"] if re.search(p, stated)]
    return {
        "id": case["id"], "category": case["category"], "kind": case["kind"],
        "question": case["question"], "status": run["status"], "error_code": run["error_code"],
        "expected": case["expected_outcomes"], "outcome": run["outcome"], "outcome_ok": outcome_ok,
        "facts_ok": not missing and not forbidden, "missing_facts": missing, "forbidden": forbidden,
        "correct": outcome_ok and not missing and not forbidden,
        "citations": len(cites), "citations_valid": valid, "stale": stale,
        "labelled": len(gold), "labelled_cited": sum(hits),
        "evidence_ok": None if not gold else (
            all(hits) if case["category"] == "conflict" else any(hits)),
        "statements": [{"text": s["text"], "unmatched_figures": s["unmatched_figures"], "citations": [
            {"relation": c["relation"], "source": f"{c['document_title']} v{c['version_number']}",
             "quote": c["quote"]} for c in s["citations"]]} for s in run["statements"]],
        "interpretation": run["interpretation"], "unresolved": run["unresolved"],
        "notices": run["notices"], "usage": run["usage"],
        "actions": [f"{t['name']}:{t['outcome']}" for t in run["trace"] if t["kind"] != "model"]}


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def frac(items: list[dict[str, Any]], key: str) -> str:
        return f"{sum(bool(r[key]) for r in items)}/{len(items)}"

    done = [r for r in rows if r["status"] == "done"]
    unanswerable = [r for r in rows if r["expected"] == ["insufficient"]]
    answerable = [r for r in rows if "insufficient" not in r["expected"]]
    secs = sorted(r["usage"].get("seconds", 0) for r in rows)
    total_in = [sum(r["usage"].get(k, 0) for k in (
        "input_tokens", "cache_read_tokens", "cache_write_tokens")) for r in rows]
    return {
        "models": sorted({m for r in rows for m in r["usage"].get("models", [])}),
        "prompt_version": sorted({r["usage"].get("prompt_version", "") for r in rows}),
        "runs_completed": f"{len(done)}/{len(rows)}",
        "answer_correct": frac(rows, "correct"), "outcome_ok": frac(rows, "outcome_ok"),
        "citations_valid": f"{sum(r['citations_valid'] for r in rows)}/"
                           f"{sum(r['citations'] for r in rows)}",
        "labelled_evidence_cited": frac([r for r in rows if r["evidence_ok"] is not None],
                                        "evidence_ok"),
        "abstained_when_unanswerable": f"{sum(r['outcome'] == 'insufficient' for r in unanswerable)}"
                                       f"/{len(unanswerable)}",
        "wrongly_abstained": f"{sum(r['outcome'] == 'insufficient' for r in answerable)}"
                             f"/{len(answerable)}",
        "stale_citations": sum(r["stale"] for r in rows),
        "by_category": {c: frac([r for r in rows if r["category"] == c], "correct")
                        for c in dict.fromkeys(r["category"] for r in rows)},
        "failures": [r["id"] for r in rows if not r["correct"]],
        "seconds": {"median": statistics.median(secs), "max": secs[-1]},
        "model_calls_mean": round(statistics.mean(r["usage"].get("model_calls", 0) for r in rows), 1),
        "tool_calls_mean": round(statistics.mean(r["usage"].get("tool_calls", 0) for r in rows), 1),
        "tokens_mean": {"input": round(statistics.mean(total_in)), "output": round(statistics.mean(
            r["usage"].get("output_tokens", 0) for r in rows))},
        "tokens_total": {k: sum(r["usage"].get(k, 0) for r in rows) for k in (
            "input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")},
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("what", choices=["retrieval", "answers"])
    p.add_argument("split", choices=["dev", "heldout"])
    p.add_argument("--url", default="http://127.0.0.1:8080/claimgraph")
    p.add_argument("--only", default="")
    p.add_argument("--parallel", type=int, default=2)
    p.add_argument("--out", default="")
    p.add_argument("--resume", action="store_true",
                   help="keep the answers already in the output file and run only the missing cases")
    a = p.parse_args()
    target = HERE / "results" / f"{a.out or f'{a.what}-{a.split}'}.json"
    cases = json.loads((HERE / f"{a.split}.json").read_text())
    if a.only:
        cases = [c for c in cases if c["id"] in a.only.split(",")]
    kept: list[dict[str, Any]] = []
    if a.resume and a.what == "answers" and target.exists():
        kept = json.loads(target.read_text())["rows"]
        cases = [c for c in cases if c["id"] not in {r["id"] for r in kept}]
    result: dict[str, Any] = {"split": a.split, "cases": len(kept) + len(cases),
                              "date": datetime.now(UTC).isoformat(timespec="seconds")}
    if a.what == "retrieval":
        result["modes"] = evaluate_retrieval(cases, a.url)
        shown = {m: {k: v for k, v in r.items() if k != "detail"} for m, r in result["modes"].items()}
    else:
        clients = [Client(a.url) for _ in range(a.parallel)]
        with ThreadPoolExecutor(a.parallel) as pool:  # one active run per session
            parts = pool.map(lambda i: [answer(clients[i], c) for c in cases[i::a.parallel]],
                             range(a.parallel))
        rows = sorted([*kept, *(r for part in parts for r in part)], key=lambda r: r["id"])
        shown = summarise(rows)
        result |= {"summary": shown, "rows": rows}
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(json.dumps(shown, indent=1))
    close()


if __name__ == "__main__":
    main()
