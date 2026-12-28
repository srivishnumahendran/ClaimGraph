"""Text normalisation and chunking with exact source offsets.

Offsets always refer to the stored normalised text of one version, so a chunk
is a literal slice of it: chunk.text == text[char_start:char_end].
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

CHUNKER: dict[str, Any] = {"name": "block-v1", "target_chars": 700, "max_chars": 1100}
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_SENTENCE = re.compile(r"(?<=[.!?;])\s+")


@dataclass
class Chunk:
    ordinal: int
    text: str
    section: str | None
    char_start: int
    char_end: int
    page_index: int | None
    page_label: str | None
    line_start: int | None
    line_end: int | None


def normalise(raw: str) -> str:
    """Keeps the number of lines unchanged so line locations match the file."""
    s = unicodedata.normalize("NFC", raw).replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\x00", "").replace("\f", "\n").replace("\u00a0", " ")
    s = "".join(c for c in s if c in "\n\t" or unicodedata.category(c) != "Cc")
    return "\n".join(line.rstrip() for line in s.split("\n"))


def chunk_text(text: str, pages: list[dict[str, Any]] | None, markdown: bool) -> list[Chunk]:
    """Chunks never cross a page or (for Markdown) a heading."""
    chunks: list[Chunk] = []
    regions = pages or [{"index": None, "label": None, "start": 0, "end": len(text)}]
    for page in regions:
        for section, blocks in _sections(text, page["start"], page["end"], markdown):
            for start, end in _pack(text, blocks):
                chunks.append(
                    Chunk(
                        ordinal=len(chunks),
                        text=text[start:end],
                        section=section,
                        char_start=start,
                        char_end=end,
                        page_index=page["index"],
                        page_label=page["label"],
                        line_start=None if pages else text.count("\n", 0, start) + 1,
                        line_end=None if pages else text.count("\n", 0, end) + 1,
                    )
                )
    return chunks


Span = tuple[int, int]


def _sections(text: str, start: int, end: int, md: bool) -> list[tuple[str | None, list[Span]]]:
    """Split a region into (heading path, blank-line separated blocks)."""
    out: list[tuple[str | None, list[Span]]] = []
    path: list[tuple[int, str]] = []
    blocks: list[Span] = []
    block_start: int | None = None
    block_end = start

    def flush() -> None:
        nonlocal block_start
        if block_start is not None:
            blocks.append((block_start, block_end))
            block_start = None

    pos = start
    in_code = False
    while pos < end:
        nl = text.find("\n", pos, end)
        line_end = end if nl == -1 else nl
        line = text[pos:line_end]
        if md and line.startswith("```"):
            in_code = not in_code
        heading = _HEADING.match(line) if md and not in_code else None
        if heading:
            flush()
            if blocks:
                out.append((" > ".join(t for _, t in path) or None, blocks))
                blocks = []
            level = len(heading.group(1))
            path = [p for p in path if p[0] < level] + [(level, heading.group(2))]
        elif not line.strip():
            flush()
        else:
            if block_start is None:
                block_start = pos
            block_end = line_end
        pos = line_end + 1
    flush()
    if blocks:
        out.append((" > ".join(t for _, t in path) or None, blocks))
    return out


def _pack(text: str, blocks: list[Span]) -> list[Span]:
    """Merge small neighbouring blocks and split oversized ones."""
    target, limit = CHUNKER["target_chars"], CHUNKER["max_chars"]
    out: list[Span] = []
    for start, end in (piece for b in blocks for piece in _split(text, b, limit)):
        if out and end - out[-1][0] <= target:
            out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
    return out


def _split(text: str, span: Span, limit: int) -> list[Span]:
    start, end = span
    if end - start <= limit:
        return [span]
    body = text[start:end]
    cuts = [m.end() for m in _SENTENCE.finditer(body)] or []
    cuts += [i + 1 for i, c in enumerate(body) if c == "\n"]
    cuts = sorted(set(cuts))
    out, at = [], 0
    while len(body) - at > limit:
        options = [c for c in cuts if at < c <= at + limit]
        cut = options[-1] if options else (body.rfind(" ", at + 1, at + limit) + 1 or at + limit)
        out.append((at, cut))
        at = cut
    out.append((at, len(body)))
    trimmed = []
    for a, b in out:
        piece = body[a:b]
        a += len(piece) - len(piece.lstrip())
        b -= len(piece) - len(piece.rstrip())
        if b > a:
            trimmed.append((start + a, start + b))
    return trimmed


def location(row: dict[str, Any]) -> dict[str, Any]:
    """Human-readable source location. Never invents a page or line."""
    if row["page_index"] is not None:
        text = f"PDF page {row['page_index']}"
        if row["page_label"] and row["page_label"] != str(row["page_index"]):
            text += f" (printed label “{row['page_label']}”)"
    else:
        a, b = row["line_start"], row["line_end"]
        text = f"line {a}" if a == b else f"lines {a}–{b}"
    if row["section"]:
        text = f"{row['section']}, {text}"
    return {
        "text": text,
        "page_index": row["page_index"],
        "page_label": row["page_label"],
        "line_start": row["line_start"],
        "line_end": row["line_end"],
        "section": row["section"],
    }
