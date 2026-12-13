# Experimental protocol

## Experiment 1: correctness, evidence and paired execution

**Question:** Can the final annotation be reconstructed from the actual executed
operations and contributor bindings under the fixed policy?

Run E1-E8 with identical D/N snapshots and policies within each seed. The default
five repetitions use five independently generated synthetic snapshots; they are
not statistical evidence about clinical populations. Compare production output
values, source contributors, per-output-cell lineage, inherited/final C/U/R/A and
minting origin with the independent configured reference. Manual gold applies to
the shipped policy only.

Primary checks:
- E1 = E3 = E6 = E8 for equivalent retained data.
- E2 = E4 for equivalent enrichment.
- E5 deliberately misses minted risk and the extra role restriction.
- E7 demonstrates policy-sensitive key semantics, not an absence of real risk.

Every row reports controller type. Offline `scripted_agent` is a deterministic
fixture, not an LLM. Run `live` separately to test actual multi-turn choices. For
live runs, the configured reference replays the observed actions, not a presupposed
branch. Report attempted/completed/task-success counts as well as annotation
correctness on completed traces. Retain all failures and invalid proposals. Do not
cherry-pick only successful enrichment paths.

`contributor_ablations.csv` compares the same completed traces with deliberately
weaker all-candidate and original-only annotation inputs. These are mechanism
ablations, not state-of-the-art systems.

**Metrics:** exact agreement by facet, joint exact agreement, root-set and
cell-to-root-pair precision/recall, extra permitted roles/purposes, missing
obligations/categories, paired annotation equality, task success/failure, actual
model rounds and latency (live runs only). Empty predicted/reference sets use
precision=1 or recall=1 respectively for that empty denominator; exact-match and
missing/extra sets remain the primary interpretable metrics.

## Experiment 2: audit support

Run queries over the exported graph, not the stored expected answers:

Q1: Actual contributing sources.
Q2: Sensitivity categories, including minted risk.
Q3: Executed join and policy responsible for minting.
Q4: Whether final-output use for QA/research is permitted.
Q5: Retention obligations and whether N's removal affects the final output.
Q6: DPO versus DataScientist visibility.

Each answer is compared with the independent reference, with query repetitions for
latency. In-memory indexing time is separate. The optional Neo4j runner imports
identical graphs and executes the Cypher equivalents, producing separately
labelled measurements. Actual database execution must precede any Neo4j results
claim. Client-observed Neo4j timings include the authorization-view check and
network round trips. Role parameters are not user authentication.

Erasure-impact queries identify dependencies/obligations; they do not execute or
verify deletion. Purpose queries assess the supplied purpose against final U;
they do not infer the agent's semantic purpose or certify the entire execution.

## Experiment 3: costs

Use the two fixed operation paths E1/E2 at 4, 50 and 200 records per source.
Optional larger sizes can be added after correctness succeeds. Repeat at least
five times and retain raw measurements; one warm-up per size/path is excluded.

The baseline uses the SAME bounded data tools with graph/cell-lineage capture
disabled, not a different optimized data algorithm. Minimal contract checks and
an action skeleton remain in both paths. Run order is randomized. Source setup
is timed separately for baseline and instrumented execution.

Report separately:
- Source fixture registration/setup.
- Tool execution with and without fine-grained capture.
- Evidence-bundle construction.
- Final-annotation reconstruction.
- Graph annotation materialization and serialization.
- Query index build/query latency.
- Node/edge counts and serialized graph/trace bytes.

File I/O for final datasets is excluded from timed tool paths. Model/provider
latency is excluded from scaling and reported separately for live trials. Optional
tracemalloc uses a separate pass and measures Python allocations, not total RSS.
These small synthetic sizes are feasibility measurements, not broad scalability
or deployment guarantees. Do not publish only the ratio: show absolute times.

## Minimal submission evidence

A defensible report needs: the controlled tests; genuine live traces from at least
one named/versioned model; independent references; an ablation table; audit
correctness; measured overhead with environment/configuration; and a clear scope
statement. A stronger multi-model or Web-service deployment remains additional
work, not something established by this package's local fixture validation.

## Reproducibility and sensitive data

Default experiment exports include SYNTHETIC source snapshots for replay. The
pandas insertion API does not export source snapshots by default. Graphs still
reveal schemas, source identities, governance labels and relationships and may be
sensitive. Protect real-data traces and outputs. No API keys should be committed.
The source-code fingerprint and policy hash are recorded in each manifest; retain
those files with all tables. If code or policy changes, create a new output folder
and rerun. The table-generation script does not silently combine different runs.
