# PrivacyProv: bounded agentic experiments

A runnable experimental extension of your supplied **PrivacyProv.zip**. It supports:

1. Final-output C/U/R/A correctness and configured/agent-selected execution equivalence.
2. Provenance-based privacy audit queries, with an in-memory backend and an optional Neo4j backend.
3. Capture, reconstruction, query, and storage measurements across synthetic dataset sizes.

**Important:** offline E3/E4/E6/E7/E8 use a **scripted controller** for repeatable branch coverage. They are NOT live LLM results. A separate `live` command executes an actual multi-turn model through Ollama or an OpenAI-compatible endpoint. There is no scripted fallback if a live call fails.

## 1. Install

Python 3.10+ is required. From this directory:

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell, instead:
# .venv\Scripts\Activate.ps1
python -m pip install -e .
python -m unittest discover -s tests -v
```

The original `privacyprov/` source tree is included and left unchanged. This package also installs the original pandas/scikit-learn/PyYAML dependencies. The new implementation is in `privacyprov_agentic/`. A separate virtual environment avoids conflicting with your existing installation.

## 2. Run the three controlled experiments

```bash
python -m privacyprov_agentic all \
  --output results/offline \
  --n 4 --repeats 5 --sizes 4,50,200 --seed 7
```

PowerShell users can put the command on one line. The first run must use an empty/new output directory. `--overwrite` explicitly permits replacing existing result files; it never recursively deletes your files. Always analyze `run_index.json`, not arbitrary old directories.

The command writes:

| Directory | Main files |
|---|---|
| `exp1/` | `correctness.csv`, `paired_equivalence.csv`, `contributor_ablations.csv`, `run_index.json`, `summary.md` |
| `exp1/runs/<run>/` | `trace.json`, `annotation.json`, `reference.json`, `graph.json`, `nodes.csv`, `relationships.csv`, `final.csv`, synthetic `sources.json` |
| `exp2/` | `audit_results.csv`, `summary.md` |
| `exp3/` | `performance_raw.csv`, `performance_summary.csv`, `query_scaling.csv`, `summary.md` |

Each experiment has a `manifest.json` recording settings, versions, environment and source-code fingerprint. Raw repetitions are retained. The nonzero exit code `2` means an unexpected failure, mismatched non-ablation result, or unsuccessful live task; inspect the saved records rather than discarding failures.

Run separately when iterating:

```bash
python -m privacyprov_agentic experiment1 --output results/correctness --n 4 --repeats 5
python -m privacyprov_agentic experiment2 --input results/correctness --output results/audits --repeats 10
python -m privacyprov_agentic experiment3 --output results/performance --sizes 4,50,200 --repeats 10 --memory
```

`--memory` performs a **separate** tracemalloc pass. It measures Python allocations, not full process RSS, and is never included in latency measurements.

## 3. What the scenarios mean

| ID | Execution | Full-policy reference |
|---|---|---|
| E1 | Configured projection | Inherited D annotation |
| E2 | Configured QI join followed by projection | D/N inheritance + linkage-risk minting + DPO restriction |
| E3 | Scripted no-enrichment path | Same as E1 |
| E4 | Scripted enrichment path | Same as E2 |
| E5 | E4, with minting deliberately disabled in the auditor | **Intentionally disagrees** with the full-policy reference |
| E6 | Read N, but project only D | Same as E1; N is accessed, not a contributor |
| E7 | Enrich using registered surrogate `sid`, rather than the QI key `k` | D/N inheritance, without this QI-specific policy trigger |
| E8 | Execute an enriched branch but return a separate projection of D | Same as E1; discarded-branch risk does not contaminate the final artifact |

E7 does NOT prove that surrogate-key joins are safe. It only tests the specified policy predicate. A policy-defined `reidentification_risk` label is not an observed successful attack.

E5's `annotation_exact=False` is expected against the FULL policy. `mechanism_check_pass=True` means the ablation behaves as specified. Do not mix E5 with production configurations when reporting correctness. `contributor_ablations.csv` separately tests intentionally weaker all-candidate and original-source-only propagation.

The fixture's behavioural target is marked `health`, consistently with the original code's sensitivity treatment. Therefore the base result already includes `health`, unlike the simplified alpha table in the manuscript. Enrichment still adds `r_N`, narrows U, and may mint linkage risk/restrict A. See `docs/SEMANTICS.md` before updating the manuscript tables. These are synthetic data and illustrative policies, not real clinical observations.

## 4. Run actual live-agent trials

### Local model through Ollama

Start your existing Ollama service and select a model that supports JSON output. No particular model is downloaded or assumed by this package.

```bash
python -m privacyprov_agentic live \
  --protocol ollama --base-url http://localhost:11434 \
  --model YOUR_INSTALLED_MODEL \
  --output results/live --n 4 --repeats 10 --seed 7
```

This runs ten sensor-only and ten enriched-output tasks. The model chooses individual Read/Project/Join/Save actions over multiple turns. It sees only approved task/schema metadata and tool handles, never protected row values. Final output generation is delegated to the deterministic tools.

### OpenAI-compatible chat endpoint

```bash
export PRIVACYPROV_API_KEY='YOUR_KEY'
python -m privacyprov_agentic live \
  --protocol openai --base-url https://api.openai.com/v1 \
  --model YOUR_MODEL_IDENTIFIER \
  --output results/live_remote --n 4 --repeats 10
```

PowerShell: `$env:PRIVACYPROV_API_KEY = 'YOUR_KEY'`.

The client uses `/chat/completions`, JSON response format and `max_completion_tokens`. Some compatible providers differ; use a model/endpoint supporting these fields, or adapt `live_agent.py`. Temperature is omitted unless you explicitly pass `--temperature`. HTTPS is required for non-loopback hosts. Model calls may incur provider costs. No credentials are embedded in this package or stored in experiment files.

Live results include model configuration, action transcripts, latency, failures, task success, and comparison with an **independent configured pandas replay of the actual executed actions**. Unsupported actions and failed trials remain visible. A model choosing an unexpected valid path is not a propagation error: the reference follows the observed execution. Task success is a separate field.

Audit the successful live traces:

```bash
python -m privacyprov_agentic experiment2 --input results/live --output results/live_audits --repeats 10
```

A directory with no successful traces is not accepted as a successful audit experiment.

## 5. Optional actual Neo4j evaluation

Offline audit timings are **not Neo4j timings**. To run the Cypher equivalent against your own database:

```bash
python -m pip install -e '.[neo4j]'
export NEO4J_PASSWORD='YOUR_DATABASE_PASSWORD'
python -m privacyprov_agentic neo4j \
  --input results/offline/exp1 --output results/neo4j \
  --uri bolt://localhost:7687 --user neo4j --database neo4j --repeats 10
```

The importer uses an additional `PPXNode` label and run-scoped IDs. It does not delete your existing provenance. Reimporting the SAME experiment run requires `--replace`, which deletes only that run's `PPXNode` nodes. No APOC plugin or server-side CSV access is required. The queries are in `privacyprov_agentic/neo4j_support.py` and exported in `docs/audit_queries.cypher`.

Results are written to `neo4j_audit_results.csv`; the manifest records whether Neo4j was actually executed. These measurements include client round trips and role-view checks. Database authentication is configured separately. The role parameter in these queries is not a production identity-management system.

## 6. Insert the step into an existing pandas workflow

The insertion API is `privacyprov_agentic.api.prepare_dataframe`. It takes an already-curated D and supplementary N plus their explicit policy. With the default schema:

- D: `k, sid, HR_norm, EDA_norm, ACC_norm, chall_behav`.
- N: `k, sid, h`.
- Final result: `k, HR_norm, EDA_norm, ACC_norm, chall_behav`, optionally `h`.

Example:

```python
from privacyprov_agentic.api import prepare_dataframe

result = prepare_dataframe(
    curated_D, supplementary_N,
    run_id="asd_agentic_001",
    scenario="E4",                 # scripted fixture; use live_client for a live agent
    output_dir="results/my_step",
)
modelling_dataframe = result.dataframe
final_privacy_annotation = result.annotation["final"]
provenance_graph = result.runtime.graph
```

To use a live planner, pass `live_client=ChatClient(ChatConfig(...))` and `goal_kind="base"` or `"enriched"`. No source snapshots are exported by this API unless separately and explicitly requested. It still saves the intended final artifact and governance trace, which require protected storage.

Run the complete synthetic pipeline insertion smoke example:

```bash
python examples/asd_pipeline_bounded.py --output results/pipeline_demo --scenario E4
```

It runs ordinary data preparation, the bounded step, then ordinary split/train/evaluate. The reported synthetic accuracy is a pipeline smoke check only. Downstream model privacy propagation is not evaluated by the new experiments.

**Do not replace your original input with an unlabelled copy of the already-enriched dataset.** The original four-record ASD example already seeds `reidentification_risk`. These experiments intentionally use fresh synthetic, separately annotated D/N sources to distinguish newly minted from inherited risk.

## 7. Build tables and figures

```bash
python scripts/build_tables.py --results results/offline --output results/tables
python -m pip install -e '.[plots]'
python scripts/plot_results.py --results results/offline --output results/figures
```

Tables are Markdown and LaTeX; figures are PNG and SVG. Every number comes from saved experiment files. The scripts explicitly label controlled/scripted results and in-memory query measurements. They do not generate claims of live-agent effectiveness.

## 8. Source reuse and limitations

- Reused unchanged: your graph classes, WorkflowContext artifact registration, PrivacyFacets, ontology closure and PrivacyAnnotation materialization.
- Added: bounded tool runtime, explicit cell-copy mappings, strict effective-facet combination adapter, final-association minting evidence, independent replay, live controller, audit runners, metrics and tests.
- The original `_propagate_fus`, placeholder mint-condition evaluator and permissive empty-set handling are **not** used as the new reconstruction algorithm. See `docs/SOURCE_REVIEW.md`.
- Supported data transformations: non-empty projection and total one-to-one inner join that appends one registered clinical feature. No aggregation, attenuation, arbitrary value rewriting, memory, delegation or disclosure/attack auditing.
- Minting is explicitly scoped to a retained physiological–clinical association. This is an experimental policy instantiation that needs author/supervisor approval; it is not a generic licence to remove dataset-wide restrictions after projection.
- A trace validates structural completeness within trusted tool instrumentation. This is not a cryptographic proof that external, uninstrumented actions never happened.
- Code, hashes, graphs and source labels do not establish legal compliance or completed erasure.
- The provided evaluation is a **research harness**. Review the semantics and run the live/model and actual database components before reporting those components as experimentally validated.

See `docs/EXPERIMENT_PROTOCOL.md`, `docs/SEMANTICS.md`, `docs/SOURCE_REVIEW.md`, and the separately supplied validation results.
