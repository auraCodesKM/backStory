# Coding-agent session transcripts

The assignment requires every coding-agent session, complete and unedited. This folder holds them: 28 Claude Code transcripts (`.jsonl`), with the `.meta.json` and `tool-results/` files Claude Code stored alongside them (53 files in all, not counting this README).

**They are evidence, not documentation.** To understand the project, read the [README](../README.md) and [research/](../research/README.md) instead.

## Rules applied

- **Copied unedited:** byte-identical to the source at copy time, checked by SHA-256.
- **Redaction:** only API keys and passwords would be redacted. A scan before every commit found none:
  - provider token formats, private keys, bearer headers and password assignments;
  - the values of the local `.env` and HMAC key files.
- **They include the author's machine details:** local file paths and the account email, as Claude Code recorded them. The assignment forbids editing transcripts beyond removing credentials, so these are left as they are.
- **An orchestrator transcript ends at the moment of its last copy.** Messages written after that (such as a final report) are not in it. The exception is `92b23f5b-…`, copied again after the session closed (see below).
- **⚠ Some files contain held-out evaluation text.** The implementation agent never opened them, and you should not open them if you want to evaluate the system on unseen data yourself.

## Index

| transcript | round | role |
|---|---|---|
| `31817174-….jsonl` | 1–3 | orchestrator: research, first build, engineering audit |
| `31817174-…/subagents/agent-a3e0abf13358354c4` | 1 | evaluation, benchmarks, serialization research |
| `31817174-…/subagents/agent-af65f5624cf75e8eb` | 2 | web fetch: Gemini API documentation |
| `000c112b-….jsonl` | 1 | teammate: "laya" classifier experiment |
| `151a8542-….jsonl` | 1 | teammate: local model benchmarks |
| `2cada196-….jsonl` | 1 | teammate: architecture research |
| `2f3e1201-….jsonl` and its 3 `subagents/` | 1 | teammate: academic research, with paper readers |
| `2f57320c-….jsonl` | 1 | teammate: "jev" classifier experiment |
| `8a94a584-….jsonl` | 1 | teammate: competitor analysis |
| `ca96341c-….jsonl` | 1 | teammate: evaluation engineering |
| `dc6bb136-….jsonl` | 1 | teammate: code reviewer |
| `d70e6d34-….jsonl` | 4–7 | orchestrator: hardening, labelled corpus, rebuild, model screening |
| `d70e6d34-…/subagents/agent-aauthor-{a,b,c,d}-*` | 5–7 | corpus authors. **⚠ Contain held-out text** (heldout2 p25–p32, heldout3 p33–p40). |
| `d70e6d34-…/subagents/agent-aresearcher-*` | 5 | researcher (stopped at a usage limit; produced no files) |
| `d70e6d34-…/subagents/agent-a6fbcbcb5c79ade7b` | 6 | held-out validator (reported counts only) |
| `a245bddd-….jsonl` | 7 | continuation of round 7 after a context compaction |
| `92b23f5b-….jsonl` | 7–8 | orchestrator on the Windows GPU machine: Qwen3.5-9B, Round 8, release |
| `92b23f5b-…/subagents/agent-a5555217844203ba0`, `agent-aa8cd28f7f8d15ffb`, `agent-a334712bc8df09f2a`, `agent-a9513ac020c7c8282` | 8 | heldout4 authors e, f, g and h. **⚠ Contain held-out text** (p41–p48). |
| `b88bf617-….jsonl` | after 8 | recovery: copying and checking the Round 8 transcript. Quotes GitHub sign-in codes and the account name. Copied after the session closed. |

## The Round 8 orchestrator session (`92b23f5b-d140-4f96-9fd9-44ac19f19063`)

- **Complete copy**, taken after the session closed: 20,088,774 bytes, 7,573 records, 2026-12-06 16:26:54 to 2026-12-07 07:12:06 UTC.
- **SHA-256:** `be01633eb49c62e8ab28986fe16b636024f8a9d0602c2d3ee95f4350a2bfba20`
- **Stored with it:** 4 subagent transcripts, their 4 `.meta.json` files and 3 `tool-results/` files (11 files).
- **Where to find the reports:** the Round 8 closing report is at line 5321 and the push of `main` is confirmed at line 6363.
- **It ends after the closing report:** later turns cover GitHub sign-in and a transcript recovery that the session declined to run on itself while still open.

## Completed export of `a245bddd-87d8-4d5e-9cec-7edeaf005301`

On 2026-12-07 the final 148 lines were appended from the original session file on the Mac; the earlier 1,061 lines are unchanged. The file now has 1,209 lines (4,684,813 bytes), ends at 2026-12-06 16:23:28 UTC and is byte-identical to the original.

- **SHA-256:** `38272713563c4ff0498fec47fb550511fbbeb5a12ee5fa4a6e860d3a97a3c13e`

Round-by-round context is in [research/experiment-log.md](../research/experiment-log.md) and the [round reports](../research/README.md#round-reports).
