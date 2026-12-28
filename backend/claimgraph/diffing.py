"""Text comparison between two versions. Purely mechanical; no model involved."""

import re
from difflib import SequenceMatcher
from typing import Any

_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")
MAX_EXACT_UNITS = 4000


def units(text: str, pdf: bool) -> list[tuple[int, int]]:
    """Lines for text files; sentences for PDFs, whose line breaks are layout."""
    spans = []
    if pdf:
        pos = 0
        for m in _SENTENCE_END.finditer(text):
            spans.append((pos, m.start()))
            pos = m.end()
        spans.append((pos, len(text)))
    else:
        pos = 0
        for line in text.split("\n"):
            spans.append((pos, pos + len(line)))
            pos += len(line) + 1
    return [(a, b) for a, b in spans if text[a:b].strip()]


def compare(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Return changed regions with exact offsets into each version's text."""
    ot, nt = old["text"], new["text"]
    ou = units(ot, old["media_type"] == "application/pdf")
    nu = units(nt, new["media_type"] == "application/pdf")

    def key(text: str, span: tuple[int, int]) -> str:
        return " ".join(text[span[0]:span[1]].split())

    big = max(len(ou), len(nu)) > MAX_EXACT_UNITS
    matcher = SequenceMatcher(None, [key(ot, u) for u in ou], [key(nt, u) for u in nu],
                              autojunk=big)
    hunks = []
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            continue
        before = (ou[a1][0], ou[a2 - 1][1]) if a2 > a1 else None
        after = (nu[b1][0], nu[b2 - 1][1]) if b2 > b1 else None
        hunks.append({
            "kind": {"replace": "changed", "delete": "removed", "insert": "added"}[op],
            "before": _side(ot, before), "after": _side(nt, after),
            "words": _words(ot[slice(*before)], nt[slice(*after)]) if before and after else None,
        })
    return hunks


def _side(text: str, span: tuple[int, int] | None) -> dict[str, Any] | None:
    return {"start": span[0], "end": span[1], "text": text[slice(*span)]} if span else None


def _words(a: str, b: str) -> list[dict[str, str]] | None:
    if len(a) + len(b) > 8000:
        return None
    wa, wb = re.findall(r"\s+|[^\s]+", a), re.findall(r"\s+|[^\s]+", b)
    out = []
    for op, a1, a2, b1, b2 in SequenceMatcher(None, wa, wb, autojunk=False).get_opcodes():
        if op in ("equal",):
            out.append({"op": "same", "text": "".join(wa[a1:a2])})
            continue
        if a2 > a1:
            out.append({"op": "removed", "text": "".join(wa[a1:a2])})
        if b2 > b1:
            out.append({"op": "added", "text": "".join(wb[b1:b2])})
    return out
