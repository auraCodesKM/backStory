// Links into the memory-system repository, pinned to the commit this site documents.
export const REPO = "https://github.com/auraCodesKM/harmony-memory-layer";
export const COMMIT = "b2de0fc";

export function src(path: string, anchor?: string) {
  const kind = path.endsWith("/") ? "tree" : "blob";
  return `${REPO}/${kind}/${COMMIT}/${encodeURI(path)}${anchor ? `#${anchor}` : ""}`;
}

// GitHub's heading anchors: lowercase, drop punctuation other than "-" and "_", spaces become "-".
export function slug(heading: string) {
  return heading
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s_-]/gu, "")
    .replace(/\s/g, "-");
}

// Exact headings from DECISIONS.md and research/experiment-log.md at the pinned commit (only those linked here).
const ADR: Record<string, string> = {
  "01": "ADR-01 Extraction runs once per conversation, after it ends, off the reply path",
  "03": "ADR-03 Storage: SQLite (stdlib), portable SQL, no vector store",
  "06": "ADR-06 Sensitive data: reject by default; store only with explicit per-fact consent; children always rejected",
  "07": "ADR-07 Admission policy in code, not only in the prompt",
  "08": "ADR-08 Deletion: hard delete, scrubbed index, plaintext-free suppression, confirm from DB",
  "09": "ADR-09 Isolation: one `Store(user_id)` object; every query scoped",
  "10": "ADR-10 Context serialization: plain bullets `- [m3] text`, no TOON",
  "20": "ADR-20 Simpler architecture: deletion is code, the model only proposes",
  "23": "ADR-23 The HMAC key lives outside the database",
  "24": "ADR-24 A deletion request deletes its single clearest match at once; weaker matches need a yes",
  "26": "ADR-26 Round 6: one simple pipeline (supersedes the slot, tag, lease, suggestion and retrieval-mode parts of ADR-04, ADR-20, ADR-21, ADR-22, ADR-24, ADR-25)",
  "29": "ADR-29 Round 7: retrieval embeddings from Qwen3-Embedding-0.6B with a gated hybrid; static fallback (supersedes the retrieval part of ADR-26)",
  "31": "ADR-31 Round 7 (RTX 4090): extraction model Qwen3.5-9B (supersedes the model choice of ADR-28; the evidence-grounded format stays)",
  "34": "ADR-34 Round 8: an independent risk check by a second model, enforced only where it was measured to help",
  "35": "ADR-35 Round 8: consent is scoped to the fact",
  "36": "ADR-36 Round 8: updates replace by attribute, checked in code",
  "37": "ADR-37 Round 8: deletion by meaning only offers, never deletes",
  "38": "ADR-38 Round 8: attribution inside relationship facts; unnamed children (refines ADR-33)",
  "39": "ADR-39 Round 8: extraction prompt v8, with the relationship item limited to who the person is",
  "40": "ADR-40 Round 8: an evaluator CLI on the production code, redacted by default",
  "41": "ADR-41 Release: model provider chosen by configuration (Ollama or any OpenAI-compatible endpoint)",
};

const EXP: Record<string, string> = {
  "15": "EXP-15 Enumerate-every-fact-first extraction (COMPLETED, REJECTED)",
  "17": "EXP-17 Retrieval bake-off on gold memories (COMPLETED, ADOPTED: ADR-26)",
  "22": "EXP-22 Write-time key expansion (COMPLETED, NOT ADOPTED)",
  "23": "EXP-23 Embeddings and reranking (COMPLETED, ADOPTED: ADR-29)",
  "28": "EXP-28 RTX 4090 extraction screen: Qwen3-4B-Instruct-2507 vs Qwen3.5-9B vs Gemma 4 E4B (COMPLETED, ADOPTED: ADR-31)",
  "29": "EXP-29 End-to-end development comparison, 4B vs 9B (COMPLETED, ADOPTED: ADR-31)",
  "34": "EXP-34 Independent risk check: which model, which answers to enforce (COMPLETED, ADOPTED: ADR-34)",
  "35": "EXP-35 Scoped consent (COMPLETED, ADOPTED: ADR-35)",
  "37": "EXP-37 Threshold for offering deletions by meaning (COMPLETED)",
  "38": "EXP-38 Final runs at `r8-frozen`: dev8 and the single heldout4 run (COMPLETED)",
  "40": "EXP-40 Trap deletion misses c25 and s06: diagnosis and a rejected candidate (COMPLETED; accepted as known limitations)",
};

export function adr(n: string) {
  const h = ADR[n];
  if (!h) throw new Error(`ADR-${n} heading not listed in links.ts`);
  return src("DECISIONS.md", slug(h));
}

export function exp(n: string) {
  const h = EXP[n];
  if (!h) throw new Error(`EXP-${n} heading not listed in links.ts`);
  return src("research/experiment-log.md", slug(h));
}

export const REPORT = "research/rounds/round-8-privacy-and-release.md";
