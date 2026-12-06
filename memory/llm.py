"""Local Ollama: the extraction call (JSON constrained by a schema; every failure is an LLMError, which leaves the
conversation unprocessed for a later retry) and retrieval embeddings (round 7, ADR-29).

The reply path makes one call at most: the query embedding, with a short timeout. If the embedding model is slow
or absent, embed() returns None and retrieval falls back to BM25 + static vectors (the round-6 path).
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
import base64
from pathlib import Path
from typing import Any

import numpy as np

# Qwen3.5-9B (Apache 2.0, Ollama digest 56671c2ab938, 6.6 GB): round-7 RTX 4090 screen and end-to-end dev comparison
# (ADR-31). qwen3:4b-instruct (Qwen3-4B-Instruct-2507, 2.5 GB) is the low-memory option: MEMORY_MODEL=qwen3:4b-instruct.
DEFAULT_MODEL = os.environ.get("MEMORY_MODEL", "qwen3.5:9b")
# An IPv4 literal, not "localhost": on Windows "localhost" tries IPv6 ::1 first, Ollama listens on IPv4 only, and every
# call waited for the failed connect (measured on the RTX 4090 box: embedding 2,040 ms -> 7 ms; query 265 ms -> 8 ms).
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
# Opt-in replay cache for evaluation only (eval.score and tests set it). Off in the product path: cached
# model outputs hold memory text, which a user deletion cannot reach (review H1).
CACHE_DIR = Path(os.environ["MEMORY_LLM_CACHE"]) if os.environ.get("MEMORY_LLM_CACHE") else None


# Retrieval embeddings (round-7 bake-off, research/MODEL_AND_MEMORY_RESEARCH.md section 6). "" or "off" turns them off.
EMBED_MODEL = os.environ.get("MEMORY_EMBED_MODEL", "qwen3-embedding:0.6b")
EMBED_MODEL = "" if EMBED_MODEL.strip().lower() in ("", "off", "none", "0") else EMBED_MODEL   # PowerShell cannot set ""
QUERY_PREFIX = "Instruct: Given a chat message, retrieve facts about the user that would help answer it\nQuery: "
QUERY_TIMEOUT = 0.25   # seconds; past it the reply uses the fallback instead of waiting


def embed(texts: list[str], query: bool = False, timeout: float = 60) -> list[np.ndarray] | None:
    """Unit retrieval vectors for texts, or None if the embedding model is off, absent, slow or broken."""
    if not EMBED_MODEL or not texts:
        return None
    pre = QUERY_PREFIX if query else ""
    keys = [hashlib.sha256(f"{EMBED_MODEL}\n{pre}{t}".encode()).hexdigest()[:24] for t in texts]
    folder = CACHE_DIR / "emb" if CACHE_DIR else None
    out: dict[int, np.ndarray] = {}
    for i, k in enumerate(keys):
        if folder and (folder / k).exists():
            out[i] = np.frombuffer(base64.b64decode((folder / k).read_text()), dtype=np.float16).astype(np.float32)
    todo = [i for i in range(len(texts)) if i not in out]
    if todo:
        body = {"model": EMBED_MODEL, "input": [pre + texts[i] for i in todo], "keep_alive": "30m"}
        req = urllib.request.Request(f"{OLLAMA_URL}/api/embed", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                vecs = json.loads(r.read())["embeddings"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        for i, v in zip(todo, vecs):
            out[i] = np.asarray(v, dtype=np.float16).astype(np.float32)   # stored as float16: 2 KB a memory
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / keys[i]).write_text(base64.b64encode(np.asarray(v, dtype=np.float16).tobytes()).decode())
    return [out[i] / (np.linalg.norm(out[i]) or 1.0) for i in range(len(texts))]


class LLMError(RuntimeError):
    """Model unreachable, timed out, or returned something that is not a JSON object."""


def call(body: dict[str, Any], timeout: float) -> tuple[Any, dict[str, Any]]:
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read())
    return json.loads(resp["message"]["content"]), {"input_tokens": resp.get("prompt_eval_count", 0),
                                                    "output_tokens": resp.get("eval_count", 0)}


def llm_json(system: str, user: str, schema: dict[str, Any], model: str,
             timeout: float = 300) -> tuple[dict[str, Any], dict[str, Any]]:
    """One structured call. Returns (parsed JSON object, meta). Raises LLMError on any failure."""
    body = {"model": model, "stream": False, "think": False, "format": schema,
            "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:24]   # unchanged: old caches replay
    path = CACHE_DIR / model.replace(":", "_").replace("/", "_") / f"{key}.json" if CACHE_DIR else None
    if path and path.exists():
        hit = json.loads(path.read_text())
        return hit["parsed"], {**hit["meta"], "cached": True}
    t0 = time.perf_counter()
    try:
        parsed, usage = call(body, timeout)
    except LLMError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as e:   # URLError, timeout, bad JSON, missing fields
        raise LLMError(f"{model}: {type(e).__name__}: {e}"[:300]) from e
    if not isinstance(parsed, dict):
        raise LLMError(f"{model}: reply is not a JSON object")
    meta = {"latency_ms": (time.perf_counter() - t0) * 1000, "model": model, "cached": False, **usage}
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"parsed": parsed, "meta": meta}, indent=1))
    return parsed, meta
