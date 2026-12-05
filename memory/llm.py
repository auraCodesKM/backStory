"""The one model call: local Ollama, JSON constrained by a schema. Every failure is an LLMError.

Callers decide what a failure means: ingest leaves the conversation unprocessed (retried later); the
hot path skips its optional suggestion. Nothing in the policy layer depends on a model answer.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_MODEL = os.environ.get("MEMORY_MODEL", "qwen3:4b")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
# Opt-in replay cache for evaluation only (eval.score and tests set it). Off in the product path: cached
# model outputs hold memory text, which a user deletion cannot reach (review H1).
CACHE_DIR = Path(os.environ["MEMORY_LLM_CACHE"]) if os.environ.get("MEMORY_LLM_CACHE") else None


class LLMError(RuntimeError):
    """Model unreachable, timed out, or returned something that is not a JSON object."""


def _ollama(body: dict[str, Any], timeout: float) -> tuple[Any, dict[str, Any]]:
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read())
    return json.loads(resp["message"]["content"]), {"input_tokens": resp.get("prompt_eval_count", 0),
                                                    "output_tokens": resp.get("eval_count", 0)}


call = _ollama   # eval/extract_bench.py swaps in the Gemini adapter for experiments; nothing else does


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
