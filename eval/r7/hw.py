"""Run a command while sampling the GPU (nvidia-smi) and Ollama's model placement; print peak VRAM and utilisation.

  python -m eval.r7.hw --label qwen3.5-9b -- python -m eval.r7.screen --users p26,p27 --model qwen3.5:9b ...

Used for the round-7 RTX 4090 screen. VRAM is the whole GPU's (the desktop uses ~0.6 GB); the model's share is the
peak minus the idle reading taken before the command starts. Writes <label>.hw.json next to --out-dir.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from memory.llm import OLLAMA_URL


def gpu() -> tuple[int, int]:
    out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout.strip().split(",")
    return int(out[0]), int(out[1])


def loaded() -> list[dict]:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/ps", timeout=2) as r:
            return [{"name": m["name"], "size_mb": m["size"] // 2 ** 20, "vram_mb": m.get("size_vram", 0) // 2 ** 20,
                     "ctx": m.get("context_length")} for m in json.loads(r.read())["models"]]
    except OSError:
        return []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--out-dir", default="eval/results/r7win/screen")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    idle_util, idle_mem = gpu()
    samples: list[tuple[int, int]] = []
    seen: dict[str, dict] = {}
    stop = threading.Event()

    def sample() -> None:
        while not stop.is_set():
            samples.append(gpu())
            for m in loaded():
                seen[m["name"]] = m
            time.sleep(0.5)

    t = threading.Thread(target=sample, daemon=True)
    t0 = time.time()
    t.start()
    rc = subprocess.run(cmd).returncode
    stop.set()
    t.join()
    util = [u for u, _ in samples]
    rec = {"label": a.label, "cmd": cmd, "returncode": rc, "seconds": round(time.time() - t0, 1),
           "idle_vram_mb": idle_mem, "peak_vram_mb": max((m for _, m in samples), default=idle_mem),
           "model_vram_mb": max((m for _, m in samples), default=idle_mem) - idle_mem,
           "gpu_util_mean": round(sum(util) / max(len(util), 1), 1),
           "gpu_util_busy_mean": round(sum(x for x in util if x > 5) / max(1, sum(x > 5 for x in util)), 1),
           "ollama_models": list(seen.values()), "samples": len(samples)}
    Path(a.out_dir).mkdir(parents=True, exist_ok=True)
    (Path(a.out_dir) / f"{a.label}.hw.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps({k: v for k, v in rec.items() if k != "cmd"}))


if __name__ == "__main__":
    main()
