# Local validation report

## What was actually executed

The package was installed and executed in this session. Results are provided as
raw CSV/JSON, per-run graphs/traces, environment manifests and generated tables.
All default data are synthetic, shaped like the ASD feature-preparation example.
These measurements are local validation results, not claimed clinical or live-agent findings.

| Check | Observed outcome |
|---|---:|
| Unit/integration tests | 59 passed |
| Original supplied ASD example | Exit code 0; source files unchanged |
| Controlled configured/scripted trials | 40 completed |
| Non-ablation final C/U/R/A exact matches | 35/35 |
| Non-ablation per-output-cell lineage exact matches | 35/35 |
| Paired configured/scripted equivalence checks | 20/20 |
| Non-ablation audit checks | 315/315 correct |
| All audit checks, including E5 intentional ablations | 345/360 correct |
| Controlled cost measurements | 30 |
| Dataset sizes | 4, 50, 200 records per source |

Five E5 trials deliberately disabled minting. Their disagreement with full-policy
reference labels and role restrictions is expected. Those mismatches must not be
hidden or included as successful full-policy annotation. The separate
contributor ablations also deliberately test weaker annotation inputs.

## What was NOT executed

- No actual LLM/provider requests. OpenAI-compatible and Ollama request/response
  paths were checked with local HTTP protocol mocks, not language models.
- No running Neo4j database. Included audit correctness/latency is in-memory.
- No real clinical evaluation, re-identification attack, completed erasure, or
  external-disclosure audit.
- No claim of production Web-system deployment or authenticated access control.

Run the `live` and `neo4j` commands from README.md before reporting results for
those components. All failed live runs are preserved, with no scripted fallback.

## Scientific decisions to approve before manuscript reporting

1. The minting rule is scoped to the retained physiological–clinical association.
   Discarded branches do not automatically label unrelated final artifacts. This
   is not generic attenuation or removal of dataset-wide restrictions.
2. The synthetic behavioural target is labelled health, so base C already contains
   health; this is intentionally documented rather than mislabelling the target.
3. The conventional reference is a separately coded pandas replay, plus small
   literal gold sets. It shares the declared policy, not production lineage maps.
4. Supported joins are total and one-to-one; unsupported cases are rejected.
5. Source snapshots in the controlled outputs are synthetic. Do not publish real
   source snapshots or traces without an appropriate governance decision.

## Files to use

- `offline/exp1/correctness.csv`: facet errors, fine-grained lineage and replay checks.
- `offline/exp1/paired_equivalence.csv`: comparisons on matched inputs/policies.
- `offline/exp1/contributor_ablations.csv`: explicitly weaker contributor choices.
- `offline/exp2/audit_results.csv`: answers, references and measured query times.
- `offline/exp3/performance_raw.csv`: every recorded timing repetition.
- `offline/exp3/performance_summary.csv`: medians and empirical p95 values.
- `offline/exp3/memory_separate_pass.csv`: separately measured Python allocation peaks.
- `tables/`: generated Markdown/LaTeX tables; all numbers read from saved files.
- `unit_tests.log`: complete test log.
- `SOURCE_MANIFEST.json`: hashes of the user-supplied source copied unchanged.

Rerun on the intended experimental machine. Report its environment, policy hash,
code fingerprint, controller type and actual model/database settings. Five small
synthetic repetitions do not establish broad scalability or model generalization.
