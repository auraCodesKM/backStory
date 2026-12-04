import os
import sys
from pathlib import Path

os.environ.setdefault("MEMORY_LLM_CACHE", str(Path(__file__).resolve().parents[1] / "llm_cache"))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
