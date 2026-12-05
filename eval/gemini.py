"""Experiment-only cloud extractor (EXP-10): Google Gemini API, structured JSON. Used by eval/extract_bench.py
for --model gemini-*; not part of the product (ADR-18, ADR-20).

Guards, all enforced before a request leaves the machine:
- privacy: refuses text that trips the local health / money / religion / child detectors (ADR-17);
- budget: hard caps on requests and tokens, persisted in a ledger shared by every process;
- no tools, no grounding, single turn, thinking disabled, small maxOutputTokens.
The key is read from the environment or .env, sent only in the x-goog-api-key header, never logged.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
API = "https://generativelanguage.googleapis.com/v1beta"
LEDGER = Path(os.environ.get("GEMINI_LEDGER", ROOT / "research" / "gemini" / "ledger.json"))
MAX_REQUESTS = int(os.environ.get("GEMINI_MAX_REQUESTS", "40"))
MAX_IN = int(os.environ.get("GEMINI_MAX_INPUT_TOKENS", "30000"))
MAX_OUT = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "8000"))
OUT_PER_CALL = int(os.environ.get("GEMINI_MAX_OUTPUT_PER_CALL", "700"))


class BudgetExceeded(RuntimeError):
    pass


class PrivacyRefused(RuntimeError):
    pass


def _key() -> str:
    if not os.environ.get("GEMINI_API_KEY") and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text().splitlines():
            if line.startswith("GEMINI_API_KEY="):
                os.environ["GEMINI_API_KEY"] = line.split("=", 1)[1].strip().strip("\"'")
    return os.environ["GEMINI_API_KEY"]


def ledger() -> dict[str, Any]:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text())
    return {"requests": 0, "input_tokens": 0, "output_tokens": 0, "estimated_input_tokens": 0, "calls": []}


def _save(led: dict[str, Any]) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(led, indent=1))


def estimate_tokens(text: str) -> int:
    """o200k count + 25% margin (Gemini's tokenizer differs; usage metadata replaces this after the call)."""
    import tiktoken
    return int(len(tiktoken.get_encoding("o200k_base").encode(text)) * 1.25) + 10


def _gemini_schema(s: dict[str, Any]) -> dict[str, Any]:
    """JSON Schema subset -> Gemini responseSchema (OpenAPI-style, uppercase types)."""
    out: dict[str, Any] = {"type": s["type"].upper()}
    for k in ("enum", "required"):
        if k in s:
            out[k] = s[k]
    if "properties" in s:
        out["properties"] = {k: _gemini_schema(v) for k, v in s["properties"].items()}
        out["propertyOrdering"] = list(s["properties"])
    if "items" in s:
        out["items"] = _gemini_schema(s["items"])
    return out


def _thinking(model: str) -> dict[str, Any]:
    """Least thinking each model allows (thought tokens are billed as output and count against the budget)."""
    if model.startswith("gemini-2.5"):
        return {"thinkingBudget": 0}
    return {"thinkingLevel": "low" if model.startswith("gemini-3.8-flash") else "minimal"}   # 3.8 Flash: no minimal


def _check_privacy(user: str) -> None:
    from memory.extract import CHILD_RE, HEALTH_RE, MONEY_RE, RELIGION_RE
    for name, rx in (("health", HEALTH_RE), ("money", MONEY_RE), ("religion", RELIGION_RE), ("child", CHILD_RE)):
        if rx.search(user):
            raise PrivacyRefused(f"not sent to cloud: {name} content detected")


def _post(url: str, body: bytes | None, timeout: int = 60) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, data=body, method="POST" if body else "GET",
                                 headers={"x-goog-api-key": _key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", {})
        except Exception:
            msg = {}
        return e.code, {"error": {"status": msg.get("status"), "message": str(msg.get("message", ""))[:200]}}
    except Exception as e:   # never echo the request (it carries the key header)
        return 0, {"error": {"status": type(e).__name__, "message": ""}}


def _spend(led: dict[str, Any], est_in: int, label: str) -> None:
    if led["requests"] + 1 > MAX_REQUESTS:
        raise BudgetExceeded(f"request budget {MAX_REQUESTS} reached")
    if led["input_tokens"] + est_in > MAX_IN:
        raise BudgetExceeded(f"input budget: {led['input_tokens']} used + {est_in} estimated > {MAX_IN}")
    if led["output_tokens"] + OUT_PER_CALL > MAX_OUT:
        raise BudgetExceeded(f"output budget: {led['output_tokens']} used + {OUT_PER_CALL} cap > {MAX_OUT}")
    led["requests"] += 1
    led["estimated_input_tokens"] += est_in
    _save(led)


def list_models() -> list[dict[str, Any]]:
    """One request (counted). Returns models that support generateContent."""
    led = ledger()
    _spend(led, 0, "list_models")
    t0 = time.perf_counter()
    status, body = _post(f"{API}/models?pageSize=200", None)
    led["calls"].append({"what": "list_models", "status": status, "ms": round((time.perf_counter() - t0) * 1000)})
    _save(led)
    if status != 200:
        raise RuntimeError(f"list models failed: {status} {body.get('error')}")
    return [m for m in body.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]


def generate_json(system: str, user: str, schema: dict[str, Any], model: str,
                  retries: int = 2) -> tuple[dict[str, Any], dict[str, Any]]:
    _check_privacy(user)
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": OUT_PER_CALL,
                             "responseMimeType": "application/json", "responseSchema": _gemini_schema(schema),
                             "thinkingConfig": _thinking(model)},
    }).encode()
    est = estimate_tokens(system + user)
    for attempt in range(retries + 1):
        led = ledger()
        _spend(led, est, model)    # every attempt counts, including retries and failures
        t0 = time.perf_counter()
        status, resp = _post(f"{API}/models/{model}:generateContent", body)
        ms = (time.perf_counter() - t0) * 1000
        usage = resp.get("usageMetadata", {})
        tin = usage.get("promptTokenCount", 0)
        tout = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
        led = ledger()
        led["input_tokens"] += tin
        led["output_tokens"] += tout
        led["calls"].append({"model": model, "status": status, "ms": round(ms), "in": tin, "out": tout,
                             "estimated_in": est, "error": resp.get("error")})
        _save(led)
        if status == 200:
            try:
                text = resp["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(text)
            except (KeyError, IndexError, json.JSONDecodeError):
                parsed = {"conversation_opt_out": False, "forget": [], "memories": [], "_invalid": True,
                          "_finish": (resp.get("candidates") or [{}])[0].get("finishReason")}
            return parsed, {"latency_ms": ms, "input_tokens": tin, "output_tokens": tout, "model": model,
                            "cached": False}
        no_quota = status == 429 and "limit: 0" in str((resp.get("error") or {}).get("message"))
        if status in (429, 500, 502, 503, 504) and attempt < retries and not no_quota:
            time.sleep(min(30, 4 * 2 ** attempt))
            continue
        raise RuntimeError(f"gemini {status}: {(resp.get('error') or {}).get('status')}")
    raise RuntimeError("unreachable")
