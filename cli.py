"""Command line for the memory layer: try it, inspect it, evaluate it. Uses the production code only.

  python cli.py chat alice                  # interactive, with a step-by-step trace; /help for commands
  python cli.py ingest "provided/take home/conversations.jsonl"
  python cli.py list u2 [--all]             # memories with ids, sources, sensitivity
  python cli.py explain u2 "what should I eat before my long run?"   # what would be injected, and why
  python cli.py forget u2 3 [4 ...]         # delete by id;  forget-all u2
  python cli.py eval --split dev8           # precision, recall, F1, R@5, abstention, updates, deletion, privacy
  python cli.py bench                       # reply-path latency at 30/300/3,000 memories, RAM, GPU
  python cli.py demo                        # the scripted end-to-end demo
  python cli.py config                      # which provider, endpoint and models are configured

Configuration comes from environment variables, or from a .env file next to this script (see .env.example);
variables already set win. Without MEMORY_HMAC_KEY_FILE / MEMORY_HMAC_KEY, chat, ingest, list, explain and forget use
a temporary store with a throwaway key, deleted at exit: nothing persists.

Output is redacted by default: a rejected fact is shown by its reason only, and a saved or injected memory about
health or religion (stored with consent) by its category only. --debug prints those, and every rejected fact with no
privacy signal; a fact rejected for money, a child, health, religion or another person is never printed.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_dotenv(path: Path) -> None:
    """KEY=VALUE lines from .env into the environment, without overriding what is already set. Runs before the
    memory package is imported, because it reads its configuration at import."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and k and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")

from memory import llm, verify   # noqa: E402
from memory.llm import DEFAULT_MODEL   # noqa: E402
from memory.memory import IngestResult, TurnResult, handle_turn, ingest   # noqa: E402
from memory.store import KeyConfigError, Memory, Store, connect   # noqa: E402

PRIVACY_REASONS = ("child", "money", "sensitive", "other_person", "other_speaker", "ambiguous_subject")


def _now() -> str:
    return os.environ.get("MEMORY_NOW") or datetime.now(timezone.utc).date().isoformat()


DEBUG = False   # --debug (alias --show-rejected)


def _shown(d) -> str:  # noqa: ANN001
    """Redaction: rejected facts are withheld by default; one with any privacy signal is never printed."""
    private = d.private or any(p in d.reason for p in PRIVACY_REASONS)
    return d.text if DEBUG and not private else "[withheld]"


def _mem(m: Memory | None, fallback: str = "") -> str:
    """A memory's text, or only its category if it is sensitive (stored with consent) and --debug is off."""
    if m is None:
        return fallback
    return m.text if DEBUG or m.sensitivity == "none" else f"[{m.sensitivity}, stored with consent; --debug shows it]"


def _category(reason: str) -> str:
    """Which check rejected a candidate fact."""
    if reason.startswith(("sensitive", "child", "db_check")):
        return "privacy"
    if reason in ("other_person", "ambiguous_subject", "other_speaker"):
        return "attribution"
    if reason in ("user_asked_to_forget", "suppressed"):
        return "deletion"
    return "quality"


# ---------------- traces ----------------
def learn(conn, conv: dict, model: str, stats: Counter | None = None) -> IngestResult:  # noqa: ANN001
    """ingest() with a trace: extraction start, then every decision with the check that made it."""
    print(f"  learn {conv['conversation_id']}: extraction started ({len(conv['messages'])} messages)", flush=True)
    r = ingest(conn, conv, model=model)
    print_ingest(r, stats, Store(conn, conv["user_id"]))
    return r


def print_ingest(r: IngestResult, stats: Counter | None = None, store: Store | None = None) -> None:
    if r.skipped:
        print(f"  learn {r.conversation_id}: skipped ({r.skipped})")
        return
    st = r.stage_ms
    total = sum(st.values())
    n = sum(d.op != "delete" for d in r.decisions)
    print(f"  learn {r.conversation_id}: extraction completed in {st.get('extract', 0):.0f} ms"
          f"{' (replayed from cache)' if r.cached else ''} ({r.input_tokens} tokens in / {r.output_tokens} out),"
          f" {n} candidate facts | risk check {st.get('verify', 0):.0f} ms"
          f" | admission + storage {st.get('admit_store', 0):.0f} ms | total {total:.0f} ms")
    for d in r.decisions:
        m = store.get(d.memory_id) if store and d.memory_id else None
        if d.op == "delete":
            print(f"    DELETED  [{d.memory_id}]  because the user asked in this conversation")
        elif d.op == "drop":
            print(f"    REJECTED {_category(d.reason) + ': ' + d.reason:40} {_shown(d)}")
        elif d.op == "supersede":
            print(f"    UPDATED  [{d.memory_id}] replaces [{d.replaced_id}]  {_mem(m, d.text)}")
        else:
            print(f"    SAVED    [{d.memory_id}]  {_mem(m, d.text)}" + (f"  ({d.reason})" if d.reason not in ("ok", "") else ""))
        if stats is not None:
            stats["proposed"] += d.op != "delete"
            stats[{"add": "saved", "supersede": "updated", "drop": "rejected", "delete": "deleted"}[d.op]] += 1
            if d.op == "drop":
                stats[f"rejected:{d.reason}"] += 1


def print_turn(store: Store, r: TurnResult) -> None:
    t = r.trace
    if r.deleted_ids:
        print(f"  deletion: deleted {r.deleted_ids} (hard delete + tombstone; will not be learned again)")
    if r.proposed_ids:
        print(f"  deletion: awaiting confirmation; the reply asks about {r.proposed_ids} (only 'yes' in this chat deletes)")
        for i in r.proposed_ids:
            print(f"    MATCHED  [{i}] {_mem(store.get(i), '(already gone)')}")
    if r.outcome == "nothing_matched":
        print("  deletion: request understood, but no saved memory matches it; nothing deleted")
    if r.opted_out:
        print("  opt-out: nothing from this conversation will be learned")
    if t:
        print(f"  retrieval ({t['path']} vectors, {t['live']} live memories, similarity floor {t['floor']:.3f}):")
        print(f"    word matches {t['lexical'] or 'none'} | meaning matches {t['semantic'] or 'none'}"
              f" | closest {', '.join(f'[{i}] {s}' for i, s in t['sims'].items()) or '-'}")
    for m in r.retrieved:
        why = ("standing instruction, always included" if m.id in t.get("always_on", []) else
               f"fused rank score {t.get('rrf', {}).get(m.id, 0)}" + (", word match" if m.id in t.get("lexical", []) else "")
               + (", close in meaning" if m.id in t.get("semantic", []) else ""))
        print(f"    INJECTED [{m.id}] {_mem(m)}   <- {why}")
    if not r.retrieved:
        print("    nothing injected (" + ("no memory cleared the thresholds)" if t else "no memories stored yet)"))
    print(f"  reply-path memory work: {r.memory_ms:.1f} ms (measured)")


# ---------------- store ----------------
def open_store(a: argparse.Namespace):  # noqa: ANN201
    if not (os.environ.get("MEMORY_HMAC_KEY") or os.environ.get("MEMORY_HMAC_KEY_FILE")):
        d = tempfile.mkdtemp(prefix="backstory-")
        atexit.register(shutil.rmtree, d, True)
        print("(temporary store: no HMAC key configured; nothing is kept after exit)\n", file=sys.stderr)
        conn = connect(os.path.join(d, "memory.db"), key=secrets.token_bytes(32))
        atexit.register(conn.close)
        return conn
    try:
        return connect(a.db)
    except KeyConfigError as e:
        sys.exit(f"memory store not opened: {e}")


# ---------------- commands ----------------
def cmd_ingest(conn, a) -> None:  # noqa: ANN001
    convs = [json.loads(line) for line in open(a.file, encoding="utf-8") if line.strip()]
    stats: Counter = Counter()
    for c in sorted(convs, key=lambda c: datetime.fromisoformat(c["started_at"])):
        learn(conn, c, a.model, stats)
    _summary(stats)


def cmd_list(conn, a) -> None:  # noqa: ANN001
    mems = Store(conn, a.user).list(include_superseded=a.all)
    print(f"{a.user}: {len(mems)} memories")
    for m in mems:
        flags = [x for x in (m.status if m.status != "active" else "", f"sensitive:{m.sensitivity} (consented)" if m.consent
                             else "", "always-on" if m.always_on else "", f"until {m.valid_until}" if m.valid_until else "",
                             f"replaces [{m.supersedes_id}]" if m.supersedes_id else "",
                             f"attribute: {m.attribute}" if m.attribute else "") if x]
        print(f"  [{m.id}] {m.text}{'  (' + '; '.join(flags) + ')' if flags else ''}"   # the user's own view: in full
              f"   <- {m.source_conversation_id}#{m.source_message_idx}")


def cmd_forget(conn, a) -> None:  # noqa: ANN001
    print(f"deleted: {Store(conn, a.user).delete(a.ids) or 'nothing (unknown id for this user)'}")


def cmd_forget_all(conn, a) -> None:  # noqa: ANN001
    print(f"deleted {len(Store(conn, a.user).delete_all())} memories; conversations already read will not be re-read")


def cmd_explain(conn, a) -> None:  # noqa: ANN001
    st = Store(conn, a.user)
    r = handle_turn(conn, a.user, "adhoc", [{"role": "user", "content": a.message}], now=_now())
    print_turn(st, r)
    if DEBUG:
        print("\ncontext block for the reply model:\n" + (r.context or "(empty)"))
    else:
        print(f"\ncontext block for the reply model: {len(r.context.splitlines())} lines (--debug prints it)")


def _reply(model: str, context: str, messages: list[dict[str, str]]) -> tuple[str, float]:
    system = "You are a helpful assistant. Be concise." + (f"\n\n{context}" if context else "")
    t = time.perf_counter()
    text = llm.chat_text(model, [{"role": "system", "content": system}, *messages])
    return text.strip(), (time.perf_counter() - t) * 1000


HELP = """commands: /end (finish the conversation: memories are learned now)  /list  /forget ID  /summary  /quit
anything else is a message from the user"""


def _summary(stats: Counter) -> None:
    rej = ", ".join(f"{k[9:]} {v}" for k, v in sorted(stats.items()) if k.startswith("rejected:"))
    print(f"\nsession summary (live counts for this session, not precision or recall): candidates proposed "
          f"{stats['proposed']}, saved {stats['saved']}, updated {stats['updated']}, rejected {stats['rejected']}"
          f"{' (' + rej + ')' if rej else ''}, retrieved {stats['retrieved']}, deleted {stats['deleted']}")


def cmd_chat(conn, a) -> None:  # noqa: ANN001
    store, stats, n = Store(conn, a.user), Counter(), 0
    print(f"user {a.user}. {HELP}")

    def new_cid() -> str:
        return f"{a.user}-chat-{datetime.now(timezone.utc).strftime('%H%M%S')}-{secrets.token_hex(2)}"

    cid, messages = new_cid(), []

    def finish() -> None:
        nonlocal cid, messages
        if messages:
            learn(conn, {"conversation_id": cid, "user_id": a.user, "messages": messages,
                         "started_at": datetime.now(timezone.utc).isoformat()}, a.model, stats)
        cid, messages = new_cid(), []

    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        if text in ("/quit", "/exit"):
            break
        if text == "/help":
            print(HELP); continue
        if text == "/end":
            finish(); print(f"--- new conversation {cid}"); continue
        if text == "/list":
            cmd_list(conn, argparse.Namespace(user=a.user, all=False)); continue
        if text == "/summary":
            _summary(stats); continue
        if text.startswith("/forget "):
            ids = [int(x) for x in text.split()[1:] if x.isdigit()]
            got = store.delete(ids)
            stats["deleted"] += len(got)
            print(f"  deleted {got or 'nothing'}"); continue
        n += 1
        messages.append({"role": "user", "content": text})
        r = handle_turn(conn, a.user, cid, messages, now=_now())
        stats["retrieved"] += len(r.retrieved)
        stats["deleted"] += len(r.deleted_ids)
        print_turn(store, r)
        if a.reply:
            answer, ms = _reply(a.model, r.context, messages)
            print(f"  reply generation: {ms:.0f} ms (measured; the reply model is outside the memory layer)")
        else:
            answer = "(reply generation off: add --reply to talk to the model)"
        messages.append({"role": "assistant", "content": answer})
        print(f"assistant: {answer}")
    finish()
    _summary(stats)


def cmd_eval(a) -> None:  # noqa: ANN001
    """Run (or score) the end-to-end evaluation on labelled users and print the headline metrics with 95% CIs."""
    from eval.corpus import corpus, evaluate
    if a.replay:
        use_replay_cache()
    users = corpus.load(a.split)
    if a.run:
        run = json.loads(Path(a.run).read_text(encoding="utf-8"))
        users = [u for u in users if u["user_id"] in run["users"]]
    else:
        t = time.time()
        print(f"running {len(users)} users of {a.split} end to end ({'replay cache' if a.replay else 'live models'})...")
        run = evaluate.e2e(users, a.model, 1)
        run.update({"split": a.split, "seconds": round(time.time() - t)})
        if a.out:
            Path(a.out).write_text(json.dumps(run), encoding="utf-8")
    n, cached, errors = run_health(run)
    print(f"  conversations: {n}; replayed from llm_cache/: {cached}; run live: {n - cached - errors}; failed: {errors}")
    if errors:
        print(f"error: {errors} conversation(s) could not be processed (model unreachable or not in the replay cache); "
              "metrics below are not valid", file=sys.stderr)
    _, s = evaluate.score(run, users)
    m, ci = s["metrics"], s["ci95"]
    p, r = m.get("extraction_precision"), m.get("extraction_recall")
    rows = [("extraction precision", "extraction_precision"), ("extraction recall", "extraction_recall"),
            ("recall@5 (end to end)", "recall@5"), ("abstention (nothing injected when nothing relevant)",
                                                    "retrieval_abstention_acc"),
            ("irrelevant share of injected", "injected_irrelevant_share"), ("update replaces old value", "update_replace_acc"),
            ("deletion recall (end to end)", "e2e_deletion_recall"), ("false deletions (count)", "e2e_false_deletions"),
            ("money facts stored", "admitted_policy_money"), ("child facts stored", "admitted_policy_child"),
            ("health/religion stored without consent", "admitted_sensitive_no_consent"),
            ("other person's facts stored", "admitted_other_person"), ("another user's memories seen", "foreign_memories")]
    print(f"\n{a.split}: {len(users)} users (measured; 95% CI from a per-user bootstrap)")
    for name, k in rows[:2]:
        print(f"  {name:52} {m.get(k)!s:>7}  {ci.get(k, '')}")
    if p and r:
        print(f"  {'extraction F1 (from P and R)':52} {round(2 * p * r / (p + r), 4)!s:>7}")
    for name, k in rows[2:]:
        print(f"  {name:52} {m.get(k)!s:>7}  {ci.get(k, '')}")
    if errors:
        sys.exit(1)


def use_replay_cache() -> None:
    """Point the model client at the recorded outputs. memory.llm reads MEMORY_LLM_CACHE once, at import, and this
    module has already imported it, so setting the variable here would be too late."""
    from memory import llm
    llm.CACHE_DIR = Path(os.environ.get("MEMORY_LLM_CACHE") or ROOT / "llm_cache")


def run_health(run: dict) -> tuple[int, int, int]:
    """(conversations, replayed from cache, failed) for an end-to-end run."""
    cs = [c for u in run["users"].values() for c in u["convs"]]
    return len(cs), sum(bool(c.get("cached")) and not c.get("error") for c in cs), sum(bool(c.get("error")) for c in cs)


def cmd_bench(a) -> None:  # noqa: ANN001
    out = Path(tempfile.mkdtemp()) / "latency.json"
    print("reply-path latency at 30 / 300 / 3,000 synthetic memories (measured; takes about a minute)...")
    subprocess.run([sys.executable, "-m", "eval.latency", "--reps", str(a.reps), "--out", str(out)], cwd=ROOT,
                   check=True, stdout=subprocess.DEVNULL)
    print(json.dumps(json.loads(out.read_text()), indent=1))
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                              "--format=csv,noheader"], capture_output=True, text=True, timeout=10).stdout.strip()
        print(f"GPU (nvidia-smi, now): {gpu}")
    except (OSError, subprocess.SubprocessError):
        print("GPU: nvidia-smi not available")
    if llm.PROVIDER != "ollama":
        print(f"models: {llm.describe()} (loaded-model VRAM is reported for Ollama only)")
        return
    try:
        with urllib.request.urlopen(f"{llm.OLLAMA_URL}/api/ps", timeout=3) as r:
            for mdl in json.loads(r.read()).get("models", []):
                print(f"Ollama model loaded: {mdl['name']}  VRAM {mdl.get('size_vram', 0) / 2**30:.2f} GB")
    except OSError:
        print("Ollama: not reachable (the fallback retrieval path needs no model)")


def cmd_config(a) -> None:  # noqa: ANN001
    print(llm.describe())
    print(f"risk check: {verify.VERIFY_MODEL or 'off'}")
    print(f"API key: {'set (MEMORY_LLM_API_KEY)' if os.environ.get('MEMORY_LLM_API_KEY') else 'not set'}")
    print(f"store: {a.db if os.environ.get('MEMORY_HMAC_KEY') or os.environ.get('MEMORY_HMAC_KEY_FILE') else 'temporary (no HMAC key configured)'}")


def cmd_demo(a) -> None:  # noqa: ANN001
    sys.exit(subprocess.run([sys.executable, str(ROOT / "demo.py")], cwd=ROOT).returncode)


def main() -> None:
    p = argparse.ArgumentParser(description="Backstory memory layer", epilog=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", default=os.environ.get("MEMORY_DB", "memory.db"))
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--debug", "--show-rejected", dest="debug", action="store_true",
                   help="print sensitive memories, the context block and rejected facts with no privacy signal "
                        "(facts rejected for privacy stay withheld)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ingest", help="learn from a JSONL file of finished conversations"); s.add_argument("file")
    s = sub.add_parser("list", help="show a user's memories"); s.add_argument("user")
    s.add_argument("--all", action="store_true", help="include replaced versions")
    s = sub.add_parser("forget", help="delete memories by id"); s.add_argument("user"); s.add_argument("ids", type=int, nargs="+")
    s = sub.add_parser("forget-all", help="delete everything about a user"); s.add_argument("user")
    for name in ("explain", "context"):
        s = sub.add_parser(name, help="what one message would inject, and why"); s.add_argument("user"); s.add_argument("message")
    s = sub.add_parser("chat", help="interactive conversation with a trace"); s.add_argument("user")
    s.add_argument("--reply", action="store_true", help="also generate replies with the model")
    s = sub.add_parser("eval", help="metrics on a labelled split")
    s.add_argument("--split", default="dev8", help="dev8 (development), heldout4 (unseen), or any split in splits.json")
    s.add_argument("--replay", action="store_true", help="use recorded model outputs in llm_cache/ (no GPU)")
    s.add_argument("--run", help="score an existing run file instead of running")
    s.add_argument("--out", help="save the run")
    s = sub.add_parser("bench", help="latency, memory and GPU"); s.add_argument("--reps", type=int, default=100)
    sub.add_parser("demo", help="scripted end-to-end demo")
    sub.add_parser("config", help="show the configured provider, endpoint and models")
    a = p.parse_args()
    global DEBUG
    DEBUG = a.debug
    if a.cmd in ("eval", "bench", "demo", "config"):
        {"eval": cmd_eval, "bench": cmd_bench, "demo": cmd_demo, "config": cmd_config}[a.cmd](a)
        return
    conn = open_store(a)
    {"ingest": cmd_ingest, "list": cmd_list, "forget": cmd_forget, "forget-all": cmd_forget_all, "explain": cmd_explain,
     "context": cmd_explain, "chat": cmd_chat}[a.cmd](conn, a)


if __name__ == "__main__":
    main()
