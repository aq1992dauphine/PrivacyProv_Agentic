# Relationship to the supplied PrivacyProv.zip

The original Python implementation was read directly from the uploaded archive.
Files under `privacyprov/` in this distribution are copies of that source, not a
rewritten replacement. Hashes are recorded in `upstream/SOURCE_MANIFEST.json`.
The archive's virtual environment, historical generated outputs and papers are
not redistributed here.

## Findings addressed by the bounded adapter

1. `privacyprov/instrumentation/context.py`, `WorkflowContext.step` accepts
   declared input/output identifiers in the decorator. It does not establish
   precise copy mappings for an arbitrary dynamically chosen join. The new runtime
   binds actual handles per call and records per-output-cell derivations.
2. `privacyprov/privacy/propagation_engine.py`, `_propagate_fus` combines input
   artifact annotations and annotates the output at artifact level. The new
   runtime records explicit matched-row and copied-column lineage.
3. `_evaluate_minting_condition` returns True for
   `join_on_identifier_or_quasi_identifier` without checking actual key labels.
   The experimental reconstructor instead checks recorded keys against registered
   key semantics, and tests whether the matched association is in the final result.
4. `_combine_facets` skips empty U/A sets. `_merge_facets` can similarly treat
   an empty set as absent, and `_merge_privacy_props` unions materialized roles.
   The experimental subclass accepts complete effective facets, preserves explicit
   empty intersections and replaces recomputed effective fields.
5. `_propagate_red` summarizes retained cell annotations. A dataset-level minted
   restriction has no automatic fine-grained witness path in that routine.
   The new method keeps explicit association-scoped minting evidence separate from
   value contributors and applies it to the final artifact when supported.
6. The original ASD example starts from a four-row already-enriched dataset;
   its privacy configuration already seeds `reidentification_risk`. The new
   fixtures deliberately avoid that preseeded risk to distinguish inheritance from
   newly triggered minting.

These are scoped adapter changes, not claims that all original operators or old
policy interpretations have been repaired. Your original examples can still run
unchanged. The legacy ASD example was run separately during validation; it is not
the new experiment's ground truth.

## Reused components

- `ProvenanceGraph`, `Node`, relationship storage and Neo4j-friendly export.
- `WorkflowContext.register_dataframe` for artifact/record/cell registration.
- `PrivacyFacets`, `PrivacyConfig`, `PrivacyOntology` and category closure.
- `PrivacyPropagationEngine._annotate_node` to materialize the final
  PrivacyAnnotation and ontology links, through a bounded subclass.

The new controller uses these components but does not invoke the original engine's
whole-workflow `apply()` as the final-output reconstruction algorithm. Reporting
should distinguish the reused model/representation from the newly implemented
bounded reconstruction adapter.

## Source/API references

Project basis: the authoritative agentic extension `(2).pdf`, the original privacy
proposal and the supplied implementation archive. No claims of completed source
paper validation are inferred from manuscript prose.

Optional endpoint/database adapters were implemented against official documentation:
- OpenAI function calling / Chat Completions documentation:
  https://developers.openai.com/api/docs/guides/function-calling
- Ollama chat API: https://docs.ollama.com/api/chat
- Neo4j Python driver: https://neo4j.com/docs/python-manual/current/

Protocol mocks validate request/response plumbing, not real model behavior or a
running Neo4j database. No original-source licence is changed or asserted here.
