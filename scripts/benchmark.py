#!/usr/bin/env python3
"""Measure a running ClaimGraph stack. Uses only the standard library.

  python3 scripts/benchmark.py [--docs 20] [--url http://127.0.0.1:58280/claimgraph]

Uploads a defined synthetic corpus in a temporary session, times ingestion and
retrieval, reads memory and CPU from each container's cgroup, then deletes the
session. It makes no model calls. Honours COMPOSE_PROJECT_NAME.
"""

import argparse
import http.cookiejar
import json
import os
import random
import statistics
import subprocess
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

SERVICES = ("db", "app", "worker")
WORDS = ("invoice shipment contract delivery payment schedule approval region customer storage "
         "transfer folder policy renewal discount support response maintenance security audit "
         "workspace owner request refund archive upload limit account report review").split()


def compose(*args: str) -> str:
    return subprocess.run(["docker", "compose", *args], check=True, capture_output=True, text=True).stdout


def cgroup(service: str) -> dict[str, float]:
    out = compose("exec", "-T", service, "sh", "-c",
                  "cd /sys/fs/cgroup; cat memory.current memory.peak; "
                  "grep -E '^(usage_usec)' cpu.stat; grep -E '^(anon|file) ' memory.stat")
    lines = out.split("\n")
    stats = dict(ln.split() for ln in lines[2:] if ln)
    mb = 1024 * 1024
    return {"current_mib": round(int(lines[0]) / mb, 1), "peak_mib": round(int(lines[1]) / mb, 1),
            "anon_mib": round(int(stats["anon"]) / mb, 1), "file_mib": round(int(stats["file"]) / mb, 1),
            "cpu_s": int(stats["usage_usec"]) / 1e6}


def db_bytes() -> dict[str, int]:
    out = compose("exec", "-T", "db", "psql", "-U", "claimgraph", "-Atc",
                  "SELECT pg_database_size('claimgraph'), pg_total_relation_size('chunks'),"
                  " (SELECT count(*) FROM chunks)")
    a, b, c = map(int, out.strip().split("|"))
    return {"database": a, "chunks_with_indexes": b, "chunk_rows": c}


class Api:
    def __init__(self, url: str):
        self.url = url + "/api/"
        self.jar = http.cookiejar.CookieJar()
        self.open = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar)).open
        self.call("GET", "session")

    def call(self, method: str, path: str, body: bytes | None = None, kind: str = "application/json"):
        r = urllib.request.Request(self.url + path, data=body, method=method,
                                   headers={"X-ClaimGraph": "1", "Content-Type": kind})
        with self.open(r, timeout=60) as res:
            raw = res.read()
        return json.loads(raw) if raw else None

    def upload(self, cid: str, name: str, text: str):
        b = uuid.uuid4().hex
        body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n'
                f"{text}\r\n--{b}--\r\n").encode()
        return self.call("POST", f"collections/{cid}/documents", body,
                         f"multipart/form-data; boundary={b}")


def document(rng: random.Random, paragraphs: int) -> str:
    def sentence() -> str:
        return " ".join(rng.choices(WORDS, k=14)).capitalize() + f" {rng.randint(1, 999)}."

    return "\n\n".join(" ".join(sentence() for _ in range(6)) for _ in range(paragraphs))


def percentile(values: list[float], q: float) -> float:
    return round(sorted(values)[min(len(values) - 1, int(q * len(values)))], 1)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--url", default=f"http://127.0.0.1:{os.environ.get('CLAIMGRAPH_PORT', '58280')}/claimgraph")
    p.add_argument("--docs", type=int, default=20)
    p.add_argument("--paragraphs", type=int, default=20)
    a = p.parse_args()
    out: dict = {"load_average_before": os.getloadavg(), "idle": {s: cgroup(s) for s in SERVICES},
                 "database_before": db_bytes()}
    api = Api(a.url)
    try:
        cid = api.call("POST", "collections", b'{"name":"Benchmark"}')["id"]
        rng = random.Random(7)
        texts = [document(rng, a.paragraphs) for _ in range(a.docs)]
        started = time.time()
        for i, t in enumerate(texts):
            api.upload(cid, f"doc-{i}.txt", t)
        while True:
            docs = api.call("GET", f"collections/{cid}/documents")
            states = [d["versions"][0]["status"] for d in docs]
            if all(s in ("ready", "failed") for s in states):
                break
            time.sleep(0.5)
        seconds = time.time() - started
        after = db_bytes()
        chunks = after["chunk_rows"] - out["database_before"]["chunk_rows"]
        out["ingestion"] = {
            "documents": a.docs, "characters": sum(map(len, texts)), "chunks": chunks,
            "failed": states.count("failed"), "seconds": round(seconds, 1),
            "documents_per_minute": round(a.docs / seconds * 60, 1),
            "chunks_per_second": round(chunks / seconds, 1)}
        out["database_after"] = after

        def one(i: int) -> float:
            t = time.perf_counter()
            api.call("POST", f"collections/{cid}/search", json.dumps(
                {"query": f"{WORDS[i % len(WORDS)]} policy for customer {i}"}).encode())
            return (time.perf_counter() - t) * 1000

        out["hybrid_search_ms"] = {}
        for n in (1, 4, 8):
            cpu, t0 = cgroup("app")["cpu_s"], time.time()
            with ThreadPoolExecutor(n) as pool:
                ms = list(pool.map(one, range(40)))
            took = time.time() - t0
            out["hybrid_search_ms"][f"concurrency_{n}"] = {
                "p50": round(statistics.median(ms), 1), "p95": percentile(ms, 0.95),
                "requests_per_second": round(40 / took, 1),
                "app_cpu_cores": round((cgroup("app")["cpu_s"] - cpu) / took, 2)}
        out["after_load"] = {s: cgroup(s) for s in SERVICES}
    finally:
        api.call("DELETE", "session")
    out["load_average_after"] = os.getloadavg()
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
