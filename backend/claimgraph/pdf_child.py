"""Child process: read a PDF on stdin, write JSON on stdout."""

import io
import json
import logging
import resource
import sys


def _limit(kind: int, value: int) -> None:
    try:
        resource.setrlimit(kind, (value, value))
    except (ValueError, OSError):
        pass  # macOS does not support every limit; Linux enforces them


def read(data: bytes, max_pages: int, max_chars: int) -> dict:
    from pypdf import PdfReader

    logging.disable(logging.CRITICAL)
    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted and not reader.decrypt(""):
        return {"error": "encrypted"}
    if len(reader.pages) > max_pages:
        return {"error": "pages"}
    has_labels = "/PageLabels" in reader.trailer["/Root"]  # type: ignore[operator]
    labels = reader.page_labels if has_labels else [None] * len(reader.pages)
    pages, total = [], 0
    for page, label in zip(reader.pages, labels, strict=True):
        text = page.extract_text() or ""
        total += len(text)
        if total > max_chars:
            return {"error": "chars"}
        pages.append({"text": text, "label": label})
    return {"pages": pages} if pages else {"error": "malformed"}


def main() -> None:
    max_pages, max_chars, memory_mb, cpu_s = map(int, sys.argv[1:5])
    _limit(resource.RLIMIT_AS, memory_mb * 1024 * 1024)
    _limit(resource.RLIMIT_CPU, cpu_s)
    _limit(resource.RLIMIT_FSIZE, 0)
    try:
        out = read(sys.stdin.buffer.read(), max_pages, max_chars)
    except MemoryError:
        out = {"error": "memory"}
    except Exception:
        out = {"error": "malformed"}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
