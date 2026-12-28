"""Validate an upload and extract its text.

PDF parsing runs in a separate process with CPU, memory and wall-clock limits,
because a malformed PDF must not take the worker down.
"""

import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any

from .config import get_settings
from .errors import IngestError
from .text import normalise

TYPES = {".pdf": "application/pdf", ".md": "text/markdown", ".markdown": "text/markdown",
         ".txt": "text/plain"}


@dataclass
class Extracted:
    text: str
    pages: list[dict[str, Any]] | None = None
    notes: list[str] = field(default_factory=list)


def sniff(filename: str, data: bytes) -> str:
    """Return the media type, checking that the content matches the name."""
    suffix = PurePath(filename).suffix.lower()
    media = TYPES.get(suffix)
    if media is None:
        raise IngestError("unsupported_type", "Only PDF, Markdown (.md) and text (.txt) files are"
                          " supported.", 415)
    if not data.strip():
        raise IngestError("empty_file", "The file is empty.")
    is_pdf = data[:1024].lstrip().startswith(b"%PDF-")
    if (media == "application/pdf") != is_pdf:
        raise IngestError("type_mismatch", f"The file content does not match its {suffix} name.")
    if media != "application/pdf":
        _decode(data)
    return media


def _decode(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise IngestError("not_utf8", "The text file is not valid UTF-8. Save it as UTF-8 and"
                          " upload it again.") from None
    if "\x00" in text:
        raise IngestError("binary_file", "The file contains binary data, not text.")
    return text


def extract(media_type: str, data: bytes) -> Extracted:
    s = get_settings()
    result = _extract_pdf(data) if media_type == "application/pdf" else Extracted(
        normalise(_decode(data)))
    if len(result.text) > s.max_chars:
        raise IngestError("too_long", f"The document has more than {s.max_chars:,} characters.")
    if not result.text.strip():
        raise IngestError("no_text", "No text was found in this file.")
    return result


def _extract_pdf(data: bytes) -> Extracted:
    s = get_settings()
    limits = [str(s.max_pages), str(s.max_chars), str(s.extract_memory_mb),
              str(s.extract_timeout_s)]
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "claimgraph.pdf_child", *limits],
            input=data, capture_output=True, timeout=s.extract_timeout_s + 5,
            env={"PATH": "/usr/bin:/bin", "PYTHONPATH": ":".join(p for p in sys.path if p)},
        )
    except subprocess.TimeoutExpired:
        raise IngestError("parse_timeout", "Reading this PDF took too long.") from None
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        raise IngestError("parse_failed", "This PDF could not be read. It may be damaged or too"
                          " complex.") from None
    if "error" in out:
        raise IngestError(*_PDF_ERRORS[out["error"]])
    parts: list[str] = []
    pages: list[dict[str, Any]] = []
    pos, empty = 0, []
    for i, page in enumerate(out["pages"], start=1):
        text = normalise(page["text"]).strip("\n")
        pages.append({"index": i, "label": page["label"], "start": pos, "end": pos + len(text)})
        parts.append(text)
        pos += len(text) + 2
        if len(text.strip()) < 10:
            empty.append(i)
    if len(empty) == len(pages):
        raise IngestError(*_PDF_ERRORS["scanned"])
    notes = []
    if empty:
        listed = ", ".join(map(str, empty[:20]))
        notes.append(f"No text could be extracted from PDF page(s) {listed}. They may be scanned"
                     " images and are not searchable.")
    return Extracted("\n\n".join(parts), pages, notes)


_PDF_ERRORS = {
    "scanned": ("ocr_required", "OCR required; unsupported in this release. This PDF appears to"
                " contain scanned images without a text layer."),
    "encrypted": ("encrypted", "This PDF is password-protected. Upload an unprotected copy."),
    "pages": ("too_many_pages", "This PDF has too many pages."),
    "chars": ("too_long", "This PDF contains too much text."),
    "malformed": ("parse_failed", "This PDF could not be read. It may be damaged."),
    "memory": ("parse_failed", "This PDF needs too much memory to read."),
}
