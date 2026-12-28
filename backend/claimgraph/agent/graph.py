"""The bounded investigation workflow.

    investigate --> act ------> investigate
        |  \\------> check ----> investigate (repair) or conclude
        \\---------> conclude

The model decides which tools to call. The code decides what is allowed, when
to stop, and whether an answer's citations are acceptable.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from operator import add
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..config import Settings
from ..errors import AppError
from . import prompts, provider
from .evidence import Ledger, ToolProblem

MAX_REPAIRS = 2


class State(TypedDict):
    messages: Annotated[list[Any], add]
    calls: list[provider.ToolCall]
    next: str
    repairs: int
    nudges: int


@dataclass
class Result:
    outcome: str = "insufficient"
    statements: list[dict[str, Any]] = field(default_factory=list)
    interpretation: str = ""
    unresolved: str = ""
    notices: list[str] = field(default_factory=list)


@dataclass
class Investigation:
    ledger: Ledger
    question: str
    settings: Settings
    on_trace: Callable[[list[dict[str, Any]], dict[str, Any]], None] = lambda t, u: None
    trace: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=lambda: {
        "model_calls": 0, "tool_calls": 0, "input_tokens": 0, "output_tokens": 0,
        "cache_read_tokens": 0, "cache_write_tokens": 0, "model_ms": 0, "models": [],
        "prompt_version": prompts.VERSION})
    result: Result | None = None
    finishing: bool = False

    def run(self) -> Result:
        self.started = time.monotonic()
        self.last_input = 0
        g = StateGraph(State)
        g.add_node("investigate", self._investigate)
        g.add_node("act", self._act)
        g.add_node("check", self._check)
        g.add_node("conclude", self._conclude)
        g.add_edge(START, "investigate")
        for node in ("investigate", "act", "check"):
            g.add_conditional_edges(node, lambda s: s["next"],
                                    ["investigate", "act", "check", "conclude"])
        g.add_edge("conclude", END)
        first = prompts.first_message(self.ledger.kind, self.question, self.ledger.sources())
        # Expected size of the next request: the last one plus what was added since.
        self.unsent = _estimate(prompts.SYSTEM, prompts.TOOLS, first)
        g.compile().invoke(
            {"messages": [{"role": "user", "content": first}], "calls": [], "next": "",
             "repairs": 0, "nudges": 0},
            {"recursion_limit": 4 * self.settings.run_max_model_calls + 10})
        assert self.result is not None
        return self.result

    # --- limits ------------------------------------------------------------

    def _elapsed(self) -> float:
        return time.monotonic() - self.started

    def _input_used(self) -> int:
        return sum(self.usage[k] for k in ("input_tokens", "cache_read_tokens",
                                           "cache_write_tokens"))

    def _next_input(self) -> int:
        return self.last_input + self.unsent

    def _exhausted(self) -> bool:
        s = self.settings
        return (self.usage["model_calls"] >= s.run_max_model_calls
                or self._elapsed() >= s.run_max_seconds - 5
                or self._input_used() + self._next_input() > s.run_max_input_tokens
                or self.usage["output_tokens"] >= s.run_max_output_tokens)

    def _should_finish(self) -> bool:
        s = self.settings
        return (self.usage["model_calls"] >= s.run_max_model_calls - 1
                or self.usage["tool_calls"] >= s.run_max_tool_calls
                or self._elapsed() >= s.run_max_seconds * 0.7
                or self._input_used() + 2.5 * self._next_input() > s.run_max_input_tokens
                or self.usage["output_tokens"] >= s.run_max_output_tokens * 0.7)

    def _log(self, kind: str, name: str, outcome: str, started: float, *,
             args: dict[str, Any] | None = None, evidence: list[str] | None = None,
             detail: str = "", **extra: Any) -> None:
        refs = []
        for alias in evidence or []:
            r = self.ledger.by_alias[alias].row
            refs.append({"alias": alias, "chunk_id": str(r["id"]),
                         "version_id": str(r["version_id"]), "start": r["char_start"],
                         "end": r["char_end"], "source": f"{r['document_title']}, version"
                         f" {r['version_number']}, {r['location']['text']}"})
        self.trace.append({
            "step": len(self.trace) + 1, "kind": kind, "name": name, "outcome": outcome,
            "args": args or {}, "evidence": refs, "detail": detail,
            "ms": round((time.monotonic() - started) * 1000), **extra})
        self.usage["seconds"] = round(self._elapsed(), 2)
        self.on_trace(self.trace, self.usage)

    # --- nodes -------------------------------------------------------------

    def _investigate(self, state: State) -> dict[str, Any]:
        if self._exhausted():
            self._log("limit", "limits", "stopped", time.monotonic(),
                      detail="An investigation limit was reached before an answer was ready.")
            return {"next": "conclude"}
        t = time.monotonic()
        remaining_out = self.settings.run_max_output_tokens - self.usage["output_tokens"]
        reply = provider.complete(
            prompts.SYSTEM, state["messages"], prompts.TOOLS,
            timeout=self.settings.run_max_seconds - self._elapsed(),
            max_tokens=max(512, min(self.settings.call_max_output_tokens, remaining_out)))
        self.usage["model_calls"] += 1
        self.usage["model_ms"] += reply.ms
        for k, v in reply.usage.items():
            self.usage[k] += v
        self.last_input = sum(v for k, v in reply.usage.items() if k != "output_tokens")
        self.unsent = reply.usage["output_tokens"]
        if reply.model not in self.usage["models"]:
            self.usage["models"].append(reply.model)
        chosen = [c.name for c in reply.tool_calls]
        self._log("model", "choose next action", "ok" if reply.complete else "cut off", t,
                  detail=f"Chose: {', '.join(chosen)}" if chosen else "No tool chosen",
                  tokens={"input": self.last_input, "output": reply.usage["output_tokens"]})
        if not reply.complete:
            return self._nudge(state, [], prompts.CUT_OFF)
        turn = [{"role": "assistant", "content": reply.content}] if reply.content else []
        if not reply.tool_calls:
            return self._nudge(state, turn, prompts.USE_TOOL)
        only_submit = len(chosen) == 1 and chosen[0] == "submit_answer"
        return {"messages": turn, "calls": reply.tool_calls,
                "next": "check" if only_submit else "act"}

    def _nudge(self, state: State, turn: list[Any], text: str) -> dict[str, Any]:
        if state["nudges"] >= 2:
            return {"messages": turn, "next": "conclude"}
        return {"messages": [*turn, {"role": "user", "content": text}],
                "nudges": state["nudges"] + 1, "next": "investigate"}

    def _act(self, state: State) -> dict[str, Any]:
        results = []
        for call in state["calls"]:
            t = time.monotonic()
            args = _permitted_args(call)
            if call.name == "submit_answer":
                results.append(_tool_result(call, "Not accepted yet: review the other tool results"
                                            " first, then call submit_answer alone.", error=True))
                continue
            if self.usage["tool_calls"] >= self.settings.run_max_tool_calls or self.finishing:
                results.append(_tool_result(call, prompts.FINISH_NOW, error=True))
                self._log("tool", call.name, "refused", t, args=args, detail="Limit reached")
                continue
            self.usage["tool_calls"] += 1
            try:
                output, evidence = self.ledger.run(call.name, call.input)
                results.append(_tool_result(call, json.dumps(output, ensure_ascii=False)))
                self._log("tool", call.name, "ok", t, args=args, evidence=evidence,
                          detail=f"{len(evidence)} passage(s)")
            except (ToolProblem, AppError) as e:
                results.append(_tool_result(call, str(e), error=True))
                self._log("tool", call.name, "error", t, args=args, detail=str(e))
        self.unsent += _estimate(results)
        if self._should_finish():
            self.finishing = True
            results.append({"type": "text", "text": prompts.FINISH_NOW})
        return {"messages": [{"role": "user", "content": results}], "next": "investigate"}

    def _check(self, state: State) -> dict[str, Any]:
        t, call = time.monotonic(), state["calls"][0]
        kept: list[dict[str, Any]] = []
        sub = None
        try:
            sub = self.ledger.parse(call.input)
            kept, problems = self.ledger.verify(sub)
        except ToolProblem as e:
            problems = [str(e)]
        used = list(dict.fromkeys(c["evidence"].alias for s in kept for c in s["citations"]))
        if sub and not problems:
            self.result = Result(sub.status, kept, sub.interpretation.strip(),
                                 sub.unresolved.strip())
            self._log("check", "verify citations", "ok", t, evidence=used,
                      detail=f"{sum(len(s['citations']) for s in kept)} citation(s) match the"
                      " stored text")
            return {"next": "conclude"}
        self._log("check", "verify citations", "rejected", t, evidence=used,
                  detail=" ".join(problems)[:600])
        if state["repairs"] < MAX_REPAIRS and not self._exhausted():
            text = "Not accepted. " + " ".join(problems) + " Fix this and call submit_answer again."
            return {"messages": [{"role": "user", "content": [
                _tool_result(call, text, error=True)]}],
                "repairs": state["repairs"] + 1, "next": "investigate"}
        if sub:
            self._salvage(sub, kept)
        return {"next": "conclude"}

    def _salvage(self, sub: Any, kept: list[dict[str, Any]]) -> None:
        """Keep an answer only if what survives the checks still justifies its status."""
        if sub.status != "insufficient" and kept and not self.ledger._status_problems(sub, kept):
            self.result = Result(sub.status, kept, "", sub.unresolved.strip(), [
                "Some statements were removed because their citations could not be verified."])
        elif sub.status == "insufficient":
            self.result = Result("insufficient", kept, "", sub.unresolved.strip())

    def _conclude(self, state: State) -> dict[str, Any]:
        if self.result is None:
            self.result = Result(notices=[
                "No answer with verified citations was produced within the limits. The passages"
                " found are listed in the investigation steps."])
        return {"next": ""}


def _estimate(*parts: Any) -> int:
    """Cautious token estimate: about three characters per token."""
    return len(json.dumps(parts, ensure_ascii=False)) // 3


def _tool_result(call: provider.ToolCall, text: str, error: bool = False) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": call.id, "content": text,
            **({"is_error": True} if error else {})}


def _permitted_args(call: provider.ToolCall) -> dict[str, Any]:
    """Only declared, short arguments are recorded."""
    spec = next((t for t in prompts.TOOLS if t["name"] == call.name), None)
    if spec is None or not isinstance(call.input, dict) or call.name == "submit_answer":
        return {}
    allowed = spec["input_schema"]["properties"]
    return {k: v if isinstance(v, int) else str(v)[:300] for k, v in call.input.items()
            if k in allowed}
