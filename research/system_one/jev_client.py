"""Minimal TypeSafe /v1/systemone client. Loads key from .env without printing it."""
import json, os, time, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
URL = "https://api.typesafe.ai/v1/systemone"
MODEL = "jev-1.14.0"


def _load_env():
    if os.environ.get("TYPE_SAFE_API_KEY"):
        return
    for line in (ROOT / ".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def ask(state, questions, retries=4):
    """Returns (response_json, latency_ms). Raises RuntimeError with status + type only."""
    _load_env()
    body = json.dumps({"model": MODEL, "state": state, "questions": questions}).encode()
    for attempt in range(retries + 1):
        req = urllib.request.Request(URL, data=body, method="POST", headers={
            "Authorization": "Bearer " + os.environ["TYPE_SAFE_API_KEY"],
            "Content-Type": "application/json"})
        t = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r), (time.perf_counter() - t) * 1000
        except urllib.error.HTTPError as e:
            if e.code in (429, 529) and attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"HTTP {e.code}") from None
        except Exception as e:  # never echo request/headers
            raise RuntimeError(type(e).__name__) from None


if __name__ == "__main__":
    r, ms = ask("I was charged twice.", {"billing": {"type": "noul", "instructions": "Is this message about billing?"}})
    print("auth ok", r["model"], "noul=", r["answers"]["billing"]["noul"], f"{ms:.0f}ms", r.get("usage"))
