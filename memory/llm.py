"""The model client: one structured-JSON call (extraction, risk check) and retrieval embeddings, for two providers.

  MEMORY_LLM_PROVIDER=ollama   (default) Ollama's native API at OLLAMA_URL
  MEMORY_LLM_PROVIDER=openai   any OpenAI-compatible endpoint at MEMORY_LLM_URL: a hosted API, or a local server
                               (vLLM, llama.cpp, LM Studio, Ollama's /v1). Key from MEMORY_LLM_API_KEY, never stored.

Every failure is an LLMError, which leaves the conversation unprocessed for a later retry. The provider only returns
JSON and vectors: what is stored, retrieved or deleted is decided elsewhere (policy.py, memory.py), whatever the model.

The reply path makes one call at most: the query embedding, with a short timeout. If the embedding model is slow
or absent, embed() returns None and retrieval falls back to BM25 + static vectors.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

PROVIDER = os.environ.get("MEMORY_LLM_PROVIDER", "ollama").strip().lower() or "ollama"
if PROVIDER not in ("ollama", "openai"):
    raise SystemExit(f"MEMORY_LLM_PROVIDER must be 'ollama' or 'openai', not {PROVIDER!r}")
# Qwen3.5-9B (Apache 2.0, Ollama digest 56671c2ab938, 6.6 GB): round-7 RTX 4090 screen and end-to-end dev comparison
# (ADR-31). qwen3:4b-instruct (Qwen3-4B-Instruct-2507, 2.5 GB) is the low-memory option: MEMORY_MODEL=qwen3:4b-instruct.
DEFAULT_MODEL = os.environ.get("MEMORY_MODEL", "qwen3.5:9b")
# An IPv4 literal, not "localhost": on Windows "localhost" tries IPv6 ::1 first, Ollama listens on IPv4 only, and every
# call waited for the failed connect (measured on the RTX 4090 box: embedding 2,040 ms -> 7 ms; query 265 ms -> 8 ms).
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
LLM_URL = os.environ.get("MEMORY_LLM_URL", "")   # openai provider: base URL ending in /v1
# json_schema (default) constrains the reply to the schema; json_object is for servers without schema support.
RESPONSE_FORMAT = os.environ.get("MEMORY_LLM_RESPONSE_FORMAT", "json_schema")
# Opt-in replay cache for evaluation only (eval.score and tests set it). Off in the product path: cached
# model outputs hold memory text, which a user deletion cannot reach (review H1).
CACHE_DIR = Path(os.environ["MEMORY_LLM_CACHE"]) if os.environ.get("MEMORY_LLM_CACHE") else None


# Retrieval embeddings (round-7 bake-off, research/background/models-and-memory-benchmarks.md section 6). "" or "off" turns them off.
EMBED_MODEL = os.environ.get("MEMORY_EMBED_MODEL", "qwen3-embedding:0.6b")
EMBED_MODEL = "" if EMBED_MODEL.strip().lower() in ("", "off", "none", "0") else EMBED_MODEL   # PowerShell cannot set ""
QUERY_PREFIX = "Instruct: Given a chat message, retrieve facts about the user that would help answer it\nQuery: "
QUERY_TIMEOUT = 0.25   # seconds; past it the reply uses the fallback instead of waiting


class LLMError(RuntimeError):
    """Model unreachable, timed out, or returned something that is not a JSON object."""


def describe() -> str:
    """Provider, endpoint and models, for logs and the CLI. Never includes the key."""
    url = OLLAMA_URL if PROVIDER == "ollama" else (LLM_URL or "(MEMORY_LLM_URL not set)")
    return f"provider {PROVIDER} at {url}; extraction {DEFAULT_MODEL}; embeddings {EMBED_MODEL or 'off (static fallback)'}"


def _post(path: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
    """POST JSON to the configured provider and return the decoded reply."""
    headers = {"Content-Type": "application/json"}
    if PROVIDER == "ollama":
        url = f"{OLLAMA_URL}{path}"
    else:
        if not LLM_URL:
            raise LLMError("MEMORY_LLM_PROVIDER=openai needs MEMORY_LLM_URL (for example https://api.openai.com/v1)")
        url = f"{LLM_URL.rstrip('/')}{path}"
        if key := os.environ.get("MEMORY_LLM_API_KEY", ""):   # read per call; never cached, logged or printed
            headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ---------------------------------------------------------------- embeddings
def _embed_request(inputs: list[str], timeout: float) -> list[list[float]]:
    if PROVIDER == "ollama":
        return _post("/api/embed", {"model": EMBED_MODEL, "input": inputs, "keep_alive": "30m"}, timeout)["embeddings"]
    data = _post("/embeddings", {"model": EMBED_MODEL, "input": inputs}, timeout)["data"]
    return [d["embedding"] for d in sorted(data, key=lambda d: d.get("index", 0))]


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
        try:
            vecs = _embed_request([pre + texts[i] for i in todo], timeout)
        except (OSError, ValueError, KeyError, TypeError, LLMError):
            return None
        for i, v in zip(todo, vecs):
            out[i] = np.asarray(v, dtype=np.float16).astype(np.float32)   # stored as float16: 2 KB a memory
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / keys[i]).write_text(base64.b64encode(np.asarray(v, dtype=np.float16).tobytes()).decode())
    return [out[i] / (np.linalg.norm(out[i]) or 1.0) for i in range(len(texts))]


# ---------------------------------------------------------------- structured calls
def _json_text(s: str) -> Any:
    """The JSON in a reply; tolerates a ```json fence, which some OpenAI-compatible servers add."""
    m = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", s, re.S)
    return json.loads(m.group(1) if m else s)


def call(body: dict[str, Any], timeout: float) -> tuple[Any, dict[str, Any]]:
    """Send one request (in Ollama's shape, which is also the cache key) to the configured provider."""
    if PROVIDER == "ollama":
        resp = _post("/api/chat", body, timeout)
        content = resp["message"]["content"]
        return (json.loads(content) if "format" in body else content), {
            "input_tokens": resp.get("prompt_eval_count", 0), "output_tokens": resp.get("eval_count", 0)}
    messages = body["messages"]
    if "format" in body and RESPONSE_FORMAT == "json_object":   # no schema support: state the schema in the prompt
        messages = [{"role": "system", "content": messages[0]["content"] + "\n\nReply with one JSON object matching "
                     "this JSON schema:\n" + json.dumps(body["format"])}, *messages[1:]]
    req: dict[str, Any] = {"model": body["model"], "messages": messages,
                           "temperature": body.get("options", {}).get("temperature", 0)}
    if "format" in body:
        req["response_format"] = ({"type": "json_object"} if RESPONSE_FORMAT == "json_object" else
                                  {"type": "json_schema", "json_schema": {"name": "reply", "schema": body["format"]}})
    resp = _post("/chat/completions", req, timeout)
    usage = resp.get("usage") or {}
    content = resp["choices"][0]["message"]["content"]
    return (_json_text(content) if "format" in body else content), {"input_tokens": usage.get("prompt_tokens", 0),
                                                                     "output_tokens": usage.get("completion_tokens", 0)}


def llm_json(system: str, user: str, schema: dict[str, Any], model: str,
             timeout: float = 300) -> tuple[dict[str, Any], dict[str, Any]]:
    """One structured call. Returns (parsed JSON object, meta). Raises LLMError on any failure."""
    body = {"model": model, "stream": False, "think": False, "format": schema,
            "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    # Ollama: the key is unchanged since round 4, so recorded outputs replay. Another provider gets its own keys.
    keyed = body if PROVIDER == "ollama" else {**body, "provider": PROVIDER}
    key = hashlib.sha256(json.dumps(keyed, sort_keys=True).encode()).hexdigest()[:24]
    path = CACHE_DIR / model.replace(":", "_").replace("/", "_") / f"{key}.json" if CACHE_DIR else None
    if path and path.exists():
        hit = json.loads(path.read_text())
        return hit["parsed"], {**hit["meta"], "cached": True}
    t0 = time.perf_counter()
    try:
        parsed, usage = call(body, timeout)
    except LLMError:
        raise
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:   # URLError, HTTP error, timeout, bad JSON
        raise LLMError(f"{model}: {type(e).__name__}: {e}"[:300]) from e
    if not isinstance(parsed, dict):
        raise LLMError(f"{model}: reply is not a JSON object")
    meta = {"latency_ms": (time.perf_counter() - t0) * 1000, "model": model, "cached": False, **usage}
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"parsed": parsed, "meta": meta}, indent=1))
    return parsed, meta


def chat_text(model: str, messages: list[dict[str, str]], timeout: float = 300) -> str:
    """A plain reply (the CLI's optional assistant turn; not part of the memory layer)."""
    body = {"model": model, "stream": False, "think": False, "options": {"temperature": 0.3}, "messages": messages}
    try:
        text, _ = call(body, timeout)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        raise LLMError(f"{model}: {type(e).__name__}: {e}"[:300]) from e
    return text if isinstance(text, str) else json.dumps(text)
