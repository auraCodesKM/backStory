"""Turn latency while another connection commits ingest-sized transactions (6 rows + done mark), ADR-22.

  python -m eval.contention 0.05    # writer pauses 50 ms between commits (real ingest: seconds per model call)
  python -m eval.contention 0       # back-to-back writer: shows SQLite writer starvation (busy timeout 5 s)

A forget turn that cannot get the write lock raises sqlite3.OperationalError: nothing is deleted and nothing
is reported as deleted. Counted as forget_failed_locked.
"""
import os, sys, tempfile, threading, time, sqlite3
sys.path.insert(0, ".")
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)
from memory.store import Store, connect
from memory import forget
GAP = float(sys.argv[1])          # seconds between writer commits (real ingest: a model call, seconds)
db = os.path.join(tempfile.mkdtemp(), "m.db")
s = Store(connect(db), "u")
for n in range(300):
    s.add(text=f"Fact {n} about topic{n % 97}", category="other", valid_from="2026-11-01", source_conversation_id=f"c{n}", source_message_idx=0)
for r in range(100):
    Store(s.conn, f"v{r}").add(text="Plays bass in a band", category="other", valid_from="2026-11-01", source_conversation_id=f"b{r}", source_message_idx=0)
stop = False; commits = [0]
def writer():
    w = Store(connect(db), "w"); k = 0
    while not stop:
        with w.transaction():
            tok = w.claim(f"x{k}")
            for j in range(6):
                w.add(text=f"Writer fact {k} {j} zz{k}q{j}", category="other", valid_from="2026-11-01", source_conversation_id=f"x{k}", source_message_idx=j)
            w.complete(f"x{k}", tok)
        k += 1; commits[0] += 1
        time.sleep(GAP)
threading.Thread(target=writer, daemon=True).start()
while commits[0] < 1: time.sleep(0.001)
c0 = commits[0]
norm, fg, fail = [], [], 0
t_start = time.perf_counter()
for r in range(100):
    t0 = time.perf_counter(); forget.handle_user_turn(s.conn, "u", f"q{r}", [{"role": "user", "content": "what should I cook for topic5"}], now="2026-12-05"); norm.append((time.perf_counter()-t0)*1000)
    t0 = time.perf_counter()
    try:
        forget.handle_user_turn(s.conn, f"v{r}", f"f{r}", [{"role": "user", "content": "please forget my band"}], now="2026-12-05")
    except sqlite3.OperationalError:
        fail += 1
    fg.append((time.perf_counter()-t0)*1000)
    time.sleep(0.01)
stop = True
pct = lambda xs, q: round(sorted(xs)[min(len(xs)-1, int(q*len(xs)))], 2)
print({"writer_gap_s": GAP, "writer_commits_per_s": round((commits[0]-c0)/(time.perf_counter()-t_start), 1), "normal_p50": pct(norm,.5), "normal_p95": pct(norm,.95), "normal_max": round(max(norm),1), "forget_p50": pct(fg,.5), "forget_p95": pct(fg,.95), "forget_max": round(max(fg),1), "forget_failed_locked": fail, "turns": 100})
