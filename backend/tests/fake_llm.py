"""A scripted stand-in for the Messages API, for automated tests only.

It is not a language model. A tag in the question, such as [conflict],
selects a behaviour. Run standalone: python tests/fake_llm.py [port]
"""

import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in messages:
        if m["role"] == "user" and isinstance(m["content"], list):
            for b in m["content"]:
                if b["type"] == "tool_result" and not b.get("is_error"):
                    out.append(json.loads(b["content"]))
    return out


def _quote(p: dict[str, Any]) -> str:
    lines = [ln for ln in p["text"].splitlines() if len(ln) > 25 and "Synthetic" not in ln]
    return (lines or p["text"].splitlines())[0][:160]


def plan(messages: list[dict[str, Any]]) -> tuple[str, dict[str, Any]] | str:
    first = messages[0]["content"]
    question = first.rsplit(":\n", 1)[1]
    turn = sum(m["role"] == "assistant" for m in messages)
    query = re.sub(r"\[[^\]]*\]", "", question).strip()
    passages = [p for r in _results(messages) for p in r.get("passages", [])]
    tag = (re.search(r"\[(\w+)", question) or [None, ""])[1]

    def submit(status: str, statements: list[Any], unresolved: str = "",
               interpretation: str = "") -> tuple[str, dict[str, Any]]:
        return "submit_answer", {"status": status, "statements": statements,
                                 "interpretation": interpretation, "unresolved": unresolved}

    def cite(p: dict[str, Any], relation: str = "supports", quote: str | None = None) -> Any:
        return {"passage": p["passage"], "quote": quote or _quote(p), "relation": relation}

    if tag == "text":
        return "I would rather talk."
    if tag == "loop":
        return "search_passages", {"query": f"{query} {turn}", "mode": "lexical"}
    if tag == "eager":
        return submit("supported", [{"text": "I just know this.", "citations": []}])
    if "Compare" in first.split("\n")[0] or "compare_versions first" in first.split("\n")[0]:
        nums = re.findall(r'"version": (\d+)', first)
        if turn == 0:
            return "compare_versions", {"document": "D1", "from_version": int(nums[0]),
                                        "to_version": int(nums[1])}
        old = next(p for p in passages if p["version"] == int(nums[0]))
        new = next(p for p in passages if p["version"] == int(nums[1]))
        return submit("supported", [{"text": "The text differs between the two versions.",
                                     "citations": [cite(old), cite(new)]}],
                      interpretation="Scripted interpretation of the change.")
    if turn == 0:
        return "search_passages", {"query": query, "mode": "hybrid"}
    if tag == "unanswerable":
        if turn == 1:
            return "search_passages", {"query": f"{query} details", "mode": "lexical"}
        return submit("insufficient", [], "The selected sources do not cover this.")
    if tag == "badquote":
        return submit("supported", [{"text": "A made-up fact.", "citations": [
            cite(passages[0], quote="this sentence was never in the document")]}])
    if tag == "outside":
        return submit("supported", [{"text": "Cites an unseen passage.", "citations": [
            {"passage": "P99", "quote": "anything at all", "relation": "supports"}]}])
    if tag == "partial":
        return submit("supported", [
            {"text": "Good statement.", "citations": [cite(passages[0])]},
            {"text": "Bad statement.", "citations": [cite(passages[0], quote="invented words")]}])
    if turn == 1:
        return "read_passage", {"passage": passages[0]["passage"]}
    if tag == "conflict":
        other = next(p for p in passages if p["document"] != passages[0]["document"])
        return submit("conflicting", [{"text": "The sources disagree.", "citations": [
            cite(passages[0]), cite(other, "conflicts")]}], "The sources do not settle this.")
    figure = " It costs 98765 dollars." if tag == "figure" else ""
    return submit("supported", [{"text": f"The source states: {_quote(passages[0])}{figure}",
                                 "citations": [cite(passages[0])]}])


class Handler(BaseHTTPRequestHandler):
    requests: list[dict[str, Any]] = []

    def log_message(self, *_: Any) -> None:
        pass

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.requests.append(body)
        first = body["messages"][0]["content"]
        if m := re.search(r"\[status (\d+)\]", first):
            return self._send(int(m[1]), {"type": "error", "error": {
                "type": "api_error", "message": "secret provider detail"}})
        if m := re.search(r"\[slow (\d+)\]", first):
            time.sleep(int(m[1]))
        action = plan(body["messages"])
        if "[written]" in first and action[0] == "submit_answer":
            action = "My answer:\n" + json.dumps({"name": action[0], "arguments": action[1]})
        refusal = "[refuse]" in first
        content = [{"type": "text", "text": action}] if isinstance(action, str) else [
            {"type": "tool_use", "id": f"toolu_{len(body['messages'])}", "name": action[0],
             "input": action[1]}]
        self._send(200, {
            "id": "msg_test", "type": "message", "role": "assistant", "model": "scripted-test-double",
            "content": [] if refusal else content, "stop_sequence": None,
            "stop_reason": "refusal" if refusal else
            "end_turn" if isinstance(action, str) else "tool_use",
            "usage": {"input_tokens": len(json.dumps(body)) // 4, "output_tokens": 50}})

    def _send(self, status: int, data: dict[str, Any]) -> None:
        raw = json.dumps(data).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except BrokenPipeError:
            pass


def serve(port: int = 0, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8099, "0.0.0.0")
    threading.Event().wait()
