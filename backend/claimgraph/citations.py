"""Deterministic checks on quotations and figures.

These prove that a quotation exists in the cited source. They cannot prove
that the quotation supports the statement; the interface says so.
"""

import re

_MAP = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
        "\u2011": "-", "\u00a0": " "}
_SKIP = set("*`")
_FIGURE = re.compile(r"\d+(?:[.,:]\d+)*")
MIN_QUOTE = 8


def _fold(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace, typographic marks and Markdown emphasis; keep an index map."""
    out: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        ch = _MAP.get(ch, ch)
        if ch in _SKIP:
            continue
        if ch.isspace():
            if out and out[-1] == " ":
                continue
            ch = " "
        out.append(ch)
        index.append(i)
    return "".join(out), index


def find_quote(quote: str, source: str) -> tuple[int, int] | None:
    """Locate a quotation in the source. Returns offsets of the exact source text."""
    needle = _fold(quote)[0].strip().strip('"').strip()
    needle = needle.removeprefix("...").removesuffix("...").strip().strip("\u2026").strip()
    if len(needle) < MIN_QUOTE:
        return None
    hay, index = _fold(source)
    at = hay.find(needle)
    if at == -1:
        return None
    return index[at], index[at + len(needle) - 1] + 1


def figures(text: str) -> set[str]:
    return {m.replace(",", "").rstrip(".:") for m in _FIGURE.findall(text)}


def unmatched_figures(statement: str, evidence: list[str]) -> list[str]:
    """Numbers in a statement that appear in none of its cited passages."""
    known = set().union(*(figures(e) for e in evidence)) if evidence else set()
    return sorted(f for f in figures(statement) if f not in known)
