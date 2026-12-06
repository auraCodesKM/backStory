# Research and evaluation records

Everything behind the decisions in [DECISIONS.md](../DECISIONS.md): what was measured, how, and what it showed. The system itself is described in the [README](../README.md) and [ARCHITECTURE.md](../ARCHITECTURE.md).

## Where to start

1. **[rounds/round-8-privacy-and-release.md](rounds/round-8-privacy-and-release.md):** the final report. Requirements, stakeholder conflicts, development and held-out results, latency, cost, targets and limitations.
2. **[experiment-log.md](experiment-log.md):** every experiment, EXP-00 to EXP-40. Each entry gives the hypothesis, data, result and decision, including the experiments that failed.
3. **[evaluation/evaluation-methodology.md](evaluation/evaluation-methodology.md):** how the labelled corpus is scored, and what each metric means.

## Layout

| folder | contents |
|---|---|
| [`rounds/`](rounds/) | One report per development round, in order |
| [`evaluation/`](evaluation/) | How the system is evaluated: the original plan and the corpus methodology |
| [`studies/`](studies/) | Focused experiments: deletion resolution, extraction prompts, a hosted-model benchmark, context serialization, small decision models |
| [`reviews/`](reviews/) | An adversarial code review and an engineering audit, with the findings that were fixed |
| [`background/`](background/) | Research before and during implementation: the assignment, the dataset, papers, competitors, models and cost, production architecture, sources |
| [`history/`](history/) | Superseded plans and reports, kept as written |
| `bench/`, `gemini/`, `system_one/` | Code and raw data for the studies. The scripts find their files by these paths, so the folders keep their original names. |

### Round reports

| report | round | in one line |
|---|---|---|
| [round-5-results.md](rounds/round-5-results.md) | 4–5 | Requirement traceability and the first held-out users. A deletion change did not generalise. |
| [round-6-simplify-and-measure.md](rounds/round-6-simplify-and-measure.md) | 6 | The pipeline rebuilt for simplicity, then measured on users nobody had tuned on |
| [round-7-failure-attribution.md](rounds/round-7-failure-attribution.md) | 7 | Why the round-6 system failed, attributed to model or policy (development data only) |
| [round-7-models-and-retrieval.md](rounds/round-7-models-and-retrieval.md) | 7 | Model screening (Qwen3.5-9B chosen), evidence-grounded extraction, retrieval embeddings |
| [round-8-privacy-and-release.md](rounds/round-8-privacy-and-release.md) | 8 | Independent risk check, scoped consent, attribution, final results, release |

## Rules the records follow

- **Development and held-out results are reported separately.** A held-out set is written after the code freeze, by separate authors, and run once. heldout4 (`p41`–`p48`) is the final one.
- **Every number points to a file** in [`eval/results/`](../eval/results/), or to a command that reproduces it.
- **Records are not rewritten.** A later entry supersedes an earlier one. Files moved in the final reorganisation kept their content.

## Former paths

The coding-agent transcripts, the frozen commits and `eval/gold.json` refer to the original names. They map as follows:

| former path | current path |
|---|---|
| `research/EXPERIMENT_LOG.md` | [`research/experiment-log.md`](experiment-log.md) |
| `research/RESULTS.md` | [`research/rounds/round-5-results.md`](rounds/round-5-results.md) |
| `research/ROUND6.md` | [`research/rounds/round-6-simplify-and-measure.md`](rounds/round-6-simplify-and-measure.md) |
| `research/R7_FAILURES.md` | [`research/rounds/round-7-failure-attribution.md`](rounds/round-7-failure-attribution.md) |
| `research/ROUND7.md` | [`research/rounds/round-7-models-and-retrieval.md`](rounds/round-7-models-and-retrieval.md) |
| `research/ROUND8.md` | [`research/rounds/round-8-privacy-and-release.md`](rounds/round-8-privacy-and-release.md) |
| `research/EVALUATION_PLAN.md` | [`research/evaluation/evaluation-plan.md`](evaluation/evaluation-plan.md) |
| `research/EVALUATION_METHODOLOGY.md` | [`research/evaluation/evaluation-methodology.md`](evaluation/evaluation-methodology.md) |
| `research/REVIEW.md` | [`research/reviews/adversarial-review.md`](reviews/adversarial-review.md) |
| `research/ENGINEERING_AUDIT.md` | [`research/reviews/engineering-audit.md`](reviews/engineering-audit.md) |
| `research/ASSIGNMENT_ANALYSIS.md` | [`research/background/assignment-analysis.md`](background/assignment-analysis.md) |
| `research/DATASET_ANALYSIS.md` | [`research/background/dataset-analysis.md`](background/dataset-analysis.md) |
| `research/ACADEMIC_RESEARCH.md` | [`research/background/academic-research.md`](background/academic-research.md) |
| `research/COMPETITOR_ANALYSIS.md` | [`research/background/competitor-analysis.md`](background/competitor-analysis.md) |
| `research/PRODUCTION_ARCHITECTURE.md` | [`research/background/production-architecture.md`](background/production-architecture.md) |
| `research/LOCAL_MODELS.md` | [`research/background/local-models-and-cost.md`](background/local-models-and-cost.md) |
| `research/MODEL_AND_MEMORY_RESEARCH.md` | [`research/background/models-and-memory-benchmarks.md`](background/models-and-memory-benchmarks.md) |
| `research/FINAL_REPORT.md` | [`research/background/pre-implementation-report.md`](background/pre-implementation-report.md) |
| `research/SOURCES.md` | [`research/background/sources.md`](background/sources.md) |
| `research/DELETION_RESOLUTION.md` | [`research/studies/deletion-resolution.md`](studies/deletion-resolution.md) |
| `research/EXTRACTION_PROMPT_ANALYSIS.md` | [`research/studies/extraction-prompt-analysis.md`](studies/extraction-prompt-analysis.md) |
| `research/GEMINI_EXTRACTION_BENCHMARK.md` | [`research/studies/gemini-extraction-benchmark.md`](studies/gemini-extraction-benchmark.md) |
| `research/SERIALIZATION_BENCHMARKS.md` | [`research/studies/serialization-benchmarks.md`](studies/serialization-benchmarks.md) |
| `research/SYSTEM_ONE_BENCHMARKS.md` | [`research/studies/system-one-benchmarks.md`](studies/system-one-benchmarks.md) |
| `research/SYSTEM_ONE_MODELS.md` | [`research/studies/system-one-models.md`](studies/system-one-models.md) |
| `research/history/EVALUATION_REPORT.md` | [`research/history/evaluation-report.md`](history/evaluation-report.md) |
| `research/history/FAILURE_ANALYSIS.md` | [`research/history/failure-analysis.md`](history/failure-analysis.md) |
| `research/history/IMPLEMENTATION_PLAN.md` | [`research/history/implementation-plan.md`](history/implementation-plan.md) |
| `research/history/WINDOWS_HANDOFF.md` (earlier at the repository root) | [`research/history/windows-handoff.md`](history/windows-handoff.md) |
