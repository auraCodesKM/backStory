# Contributing

## Setup

```bash
git config --global core.autocrlf false   # the evaluation data is hash-checked; line endings must not change
uv sync                                   # Python 3.12 + numpy, model2vec; dev: pytest, tiktoken
export PYTHONUTF8=1                       # PowerShell: $env:PYTHONUTF8 = "1"
```

## Checks

Run all three before every commit. None of them needs a model or a GPU.

```bash
uv run pytest -q                          # unit and integration tests; models are stubbed or replayed from llm_cache/
uvx ruff check .                          # configuration in pyproject.toml
uv run --with pyright pyright memory cli.py demo.py
```

`tests/test_traps.py` replays recorded model outputs for the provided conversations and the synthetic trap set. After a change to the extraction or risk-check prompt, the recordings no longer match and those tests skip. Record them again with live models, then check that they pass:

```bash
MEMORY_LLM_CACHE=$PWD/llm_cache uv run python -m eval.score --set both
```

## Changing behaviour

- **Privacy and policy rules** live in `memory/policy.py`.
  - Add a test for both directions: what must now be rejected, and what must still be kept (see `tests/test_round8.py`).
  - Check a new rule against the gold storable facts of the development split. Rules are measured; they are not added on intuition.
- **Prompts** (`memory/extract.py`, `memory/verify.py`) change the replay cache keys.
  - Rerun the development evaluation live: `uv run python cli.py eval --split dev8 --out run.json`.
  - Compare it with the previous run: `python -m eval.r8.compare --a old.json --b run.json`.
- **Held-out data is not for development.** `heldout4` (`p41`–`p48`) was run once on frozen code. Do not open those users or tune against their results. A new held-out set needs new authors, a manifest written before the files exist, and a single run.
- **Decisions:** add an ADR to `DECISIONS.md` (problem, decision, evidence, cost, rejected options) and an entry to `research/EXPERIMENT_LOG.md`. Earlier records are superseded, not edited.

## Never commit

`.env`, API keys, the HMAC key file, databases (`*.db`), model weights other than the vendored `models/potion-base-8M`, or virtual environments. `.gitignore` covers these.

## Git

Make normal commits on a branch and merge by fast-forward or merge commit. History is part of the evidence: do not squash, amend pushed commits or force-push. The tags `r6-frozen`, `r7-frozen`, `r8-frozen` and `heldout4-frozen` mark the evaluated states and must not move.
