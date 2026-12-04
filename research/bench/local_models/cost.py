"""Cost per user per month for memory extraction + retrieval embeddings. Budget: $0.02/user/month.
Prices are USD per 1M tokens (in, out); see LOCAL_MODELS.md Sources. Run: python3 cost.py"""
BUDGET = 0.02
IN_TOK, OUT_TOK = 1500, 200   # per extraction call (prompt+transcript+existing memories, JSON out)
EMB_TOK = 300                 # per conversation: embed new memories + query embeddings
PRICES = {
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gpt-5-nano": (0.05, 0.40),
    "claude-haiku-5-5 (UNVERIFIED, secondary)": (0.10, 0.50),
    "gpt-5-mini": (0.25, 2.00),
}
EMB = 0.02  # text-embedding-3-small
GPU_HR = 1.29          # Lambda A10 on-demand, third-party tracker
GPU_CALLS_PER_S = 5    # ASSUMED batched throughput of a 1.7-4B model on one A10 (not measured)

def per_call(p): return (IN_TOK * p[0] + OUT_TOK * p[1]) / 1e6

if __name__ == "__main__":
    for convs in (10, 30, 100):
        print(f"\n== {convs} extraction calls (conversations)/user/month ==")
        emb = convs * EMB_TOK * EMB / 1e6
        for name, p in PRICES.items():
            c = convs * per_call(p) + emb
            print(f"{name:42s} ${c:.5f}  {'OK' if c <= BUDGET else 'OVER'}  breaks at {int(BUDGET / (per_call(p) + EMB_TOK*EMB/1e6))} calls")
        gpu = convs * GPU_HR / 3600 / GPU_CALLS_PER_S + emb
        print(f"{'self-hosted SLM on A10 (assumed 5 calls/s)':42s} ${gpu:.5f}  {'OK' if gpu <= BUDGET else 'OVER'}")
    assert abs(per_call((1, 1)) - 0.0017) < 1e-9
