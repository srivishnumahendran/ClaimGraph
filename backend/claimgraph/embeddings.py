"""Embedding model. Settings are hashed into an index configuration id.

Vectors made with different settings are never compared: retrieval filters on
the active configuration, and changing it requires `admin reindex`.
"""

import hashlib
import json
import re
from functools import lru_cache
from typing import Any, ClassVar, Protocol

import numpy as np

from .config import get_settings
from .text import CHUNKER

DIM = 384
MODEL = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
MAX_TOKENS = 512


class Embedder(Protocol):
    settings: ClassVar[dict[str, Any]]

    def documents(self, texts: list[str]) -> np.ndarray: ...
    def query(self, text: str) -> np.ndarray: ...


class OnnxEmbedder:
    """bge-small-en-v1.5 through ONNX Runtime: CLS pooling, L2 normalised."""

    settings: ClassVar[dict[str, Any]] = {
        "model": MODEL, "revision": REVISION, "file": "onnx/model.onnx", "dim": DIM,
        "pooling": "cls", "normalised": True, "max_tokens": MAX_TOKENS,
        "query_prefix": QUERY_PREFIX, "passage_input": "title | section, newline, text",
    }

    def __init__(self) -> None:
        import onnxruntime as ort
        from tokenizers import Padding, Tokenizer, Truncation

        s = get_settings()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = s.embed_threads
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        self._session = ort.InferenceSession(
            str(s.model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        # A compiled tokenizer is immutable, so request threads can share it.
        self._tokenizer = Tokenizer.from_file(str(s.model_dir / "tokenizer.json")).compile()
        self._options: Any = {"truncation": Truncation(max_length=MAX_TOKENS),
                              "padding": Padding(pad_id=0, pad_token="[PAD]")}  # noqa: S106

    def documents(self, texts: list[str]) -> np.ndarray:
        enc = self._tokenizer.encode_batch(texts, **self._options)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        hidden = self._session.run(None, {
            "input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        cls = np.asarray(hidden)[:, 0]
        return (cls / np.linalg.norm(cls, axis=1, keepdims=True)).astype(np.float32)

    def query(self, text: str) -> np.ndarray:
        return self.documents([QUERY_PREFIX + text])[0]


class HashEmbedder:
    """Deterministic bag-of-words vectors for automated tests. Not a real model."""

    settings: ClassVar[dict[str, Any]] = {"model": "test-only-hash", "dim": DIM}

    def documents(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        for i, text in enumerate(texts):
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                out[i, int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1
            out[i, 0] += 1e-3
            out[i] /= np.linalg.norm(out[i])
        return out

    def query(self, text: str) -> np.ndarray:
        return self.documents([text])[0]


@lru_cache
def get_embedder() -> Embedder:
    kind = get_settings().embedder
    if kind == "onnx":
        return OnnxEmbedder()
    if kind == "hash":
        return HashEmbedder()
    raise ValueError(f"unknown embedder {kind!r}")


def index_settings() -> dict[str, Any]:
    kinds: dict[str, type[Embedder]] = {"onnx": OnnxEmbedder, "hash": HashEmbedder}
    cls = kinds[get_settings().embedder]
    return {"embedding": cls.settings, "chunker": CHUNKER, "lexical": "postgres-fts-english"}


def index_config_id() -> str:
    return hashlib.sha256(json.dumps(index_settings(), sort_keys=True).encode()).hexdigest()[:16]


def passage_input(title: str, section: str | None, text: str) -> str:
    return f"{title} | {section}\n{text}" if section else f"{title}\n{text}"
