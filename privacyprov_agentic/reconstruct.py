"""Post-execution final-output annotation from a complete, bounded trace.

The operation contract is trusted; structural checks are not a tamper-proof
logging mechanism. Unknown/missing evidence raises EvidenceError, rather than
silently broadening a permission set or declaring compliance.
"""
from __future__ import annotations

from typing import Any
from .algebra import EffectiveAnnotationAlgebra
from .common import EvidenceError, digest
from .runtime import cell_id


def reconstruct(bundle: dict[str, Any], *, minting: bool = True,
                contributor_mode: str = "actual") -> dict[str, Any]:
    if contributor_mode not in ("actual", "all_candidates", "original_only"):
        raise ValueError("Unknown reconstruction mode")
    p = bundle["policy"]
    if bundle.get("schema_version") != "1.0.0" or bundle.get("policy_sha256") != digest(p):
        raise EvidenceError("Unsupported trace schema or inconsistent policy identity")
    if not bundle.get("capture_complete_assumption"):
        raise EvidenceError("The complete-capture assumption is not asserted")
    alg = EffectiveAnnotationAlgebra(p)
    cells = bundle["source_cells"]
    tables, source_of = {}, {}
    ancestors: dict[str, set[str]] = {}
    roots: dict[str, set[str]] = {}
    for name, s in bundle["sources"].items():
        tables[s["uid"]] = {"version": s["version"], "columns": s["columns"],
                            "rows": s["row_ids"], "semantics": s["categories"]}
        source_of[s["uid"]] = name
        for rid in s["row_ids"]:
            for col in s["columns"]:
                c = cell_id(s["uid"], rid, col)
                if c not in cells or cells[c]["source_version"] != s["version"]:
                    raise EvidenceError("Missing or inconsistent source-cell policy evidence")
                alg.parse(cells[c]["annotation"])
                roots[c], ancestors[c] = {c}, {c}
    read, join_events, saves, available = set(), [], [], set()
    for i, e in enumerate(bundle["events"], 1):
        if e.get("sequence") != i or e.get("status") != "SUCCESS":
            raise EvidenceError("Missing or non-successful operation in executed trace")
        if e.get("policy_sha256") != digest(p) or e.get("policy_version") != p["version"]:
            raise EvidenceError("Operation policy version is missing or inconsistent")
        if e.get("event_id") != f"{bundle['run_id']}::event::{i:03d}":
            raise EvidenceError("Inconsistent operation identity")
        op, ins = e["op"], e["input_ids"]
        if saves:
            raise EvidenceError("An operation follows the declared final save")
        for uid in ins:
            if uid not in tables or e["input_versions"].get(uid) != tables[uid]["version"]:
                raise EvidenceError("Unresolved artifact/version binding")
        if op == "Read":
            if len(ins) != 1 or ins[0] not in source_of:
                raise EvidenceError("Invalid source read")
            read.add(source_of[ins[0]]); available.add(ins[0]); continue
        if not set(ins) <= available:
            raise EvidenceError("An operation uses an unread or ungenerated artifact")
        if op == "Save":
            if len(ins) != 1 or e["parameters"].get("final_artifact") != ins[0]:
                raise EvidenceError("Invalid final-output binding")
            saves.append(ins[0]); continue
        if op not in ("Project", "Join"):
            raise EvidenceError(f"Unsupported captured operator: {op}")
        out = e.get("output_id")
        if not out or out in tables or not e.get("output_version"):
            raise EvidenceError("Output version is missing or reuses an existing identity")
        cols, rowids = e["output_columns"], e["output_row_ids"]
        if len(set(cols)) != len(cols) or len(set(rowids)) != len(rowids) or not rowids:
            raise EvidenceError("Invalid output schema/record identities")
        expected = {}
        if op == "Project":
            if len(ins) != 1:
                raise EvidenceError("Projection must have one input")
            t = tables[ins[0]]
            if cols != e["parameters"].get("columns") or rowids != t["rows"] or not set(cols) <= set(t["columns"]):
                raise EvidenceError("Projection evidence does not preserve the specified rows/columns")
            sem = {c: t["semantics"][c] for c in cols}
            expected = {cell_id(out, r, c): [cell_id(ins[0], r, c)] for r in rowids for c in cols}
        else:
            if len(ins) != 2:
                raise EvidenceError("Join must have two inputs")
            l, rr = tables[ins[0]], tables[ins[1]]
            on = e["parameters"].get("on")
            h = p["clinical_column"]
            if on not in p["contract"]["allowed_join_keys"] or not set(on) <= set(l["columns"]) & set(rr["columns"]):
                raise EvidenceError("Invalid or missing join-key evidence")
            expected_sem = {"left": {k: l["semantics"][k] for k in on},
                            "right": {k: rr["semantics"][k] for k in on}}
            if e.get("key_semantics") != expected_sem:
                raise EvidenceError("Join-key semantics are missing or disagree with the source registry")
            if cols != l["columns"] + [h] or rowids != l["rows"]:
                raise EvidenceError("Unsupported join output schema or membership")
            if e["parameters"].get("cardinality") != "total_one_to_one" or e["parameters"].get("join_type") != "inner":
                raise EvidenceError("Unsupported join cardinality/type")
            matches = e.get("matches", [])
            if len(matches) != len(rowids) or {m['output_row'] for m in matches} != set(rowids):
                raise EvidenceError("Join matches are incomplete")
            if {m['right_row'] for m in matches} != set(rr["rows"]):
                raise EvidenceError("The recorded join does not meet total one-to-one matching")
            for m in matches:
                if m["left_row"] != m["output_row"] or m["left_row"] not in l["rows"]:
                    raise EvidenceError("Invalid join row binding")
                for c in l["columns"]:
                    expected[cell_id(out, m["output_row"], c)] = [cell_id(ins[0], m["left_row"], c)]
                expected[cell_id(out, m["output_row"], h)] = [cell_id(ins[1], m["right_row"], h)]
            sem = {**l["semantics"], h: rr["semantics"][h]}
            join_events.append(e)
        if e.get("cell_map") != expected or e.get("output_semantics") != sem:
            raise EvidenceError("Output-specific contributor mapping is missing or inconsistent")
        for c, preds in e["cell_map"].items():
            if not preds or any(x not in roots for x in preds):
                raise EvidenceError("Incomplete contributor path")
            roots[c] = set().union(*(roots[x] for x in preds))
            ancestors[c] = {c} | set().union(*(ancestors[x] for x in preds))
        tables[out] = {"version": e["output_version"], "columns": cols, "rows": rowids, "semantics": sem}
        available.add(out)
    final = bundle["final_artifact"]
    if saves != [final] or final not in tables or tables[final]["version"] != bundle["final_version"]:
        raise EvidenceError("Final saved artifact/version is not established by the trace")
    ft = tables[final]
    if ft["columns"] != bundle["output_schema"] or ft["rows"] != bundle["final_row_ids"]:
        raise EvidenceError("Final metadata mismatch")
    outcells = [cell_id(final, r, c) for r in ft["rows"] for c in ft["columns"]]
    actual_roots = set().union(*(roots[c] for c in outcells))
    selected_roots = actual_roots
    if contributor_mode == "all_candidates":
        selected_roots = set(cells)
    elif contributor_mode == "original_only":
        selected_roots = {c for c in actual_roots if cells[c]["source_id"] == "D"}
    if not selected_roots:
        raise EvidenceError("Empty final contributors are outside the current propagation definition")
    inherited = alg.combine(cells[c]["annotation"] for c in sorted(selected_roots))
    witnesses = []
    rule = p["join_policy"]
    for e in join_events:
        category_matches = any(rule["key_category"] in alg.ontology.closure(cats)
                               for side in e["key_semantics"].values() for cats in side.values())
        if not category_matches:
            continue
        surviving = []
        byrow = {m["output_row"]: m for m in e["matches"]}
        # Supported tools preserve left row identity; avoid a quadratic match scan.
        for rid in ft["rows"]:
            if rid not in byrow:
                continue
            final_ancestors = set().union(*(ancestors[cell_id(final, rid, c)] for c in ft["columns"]))
            clinical = cell_id(e["output_id"], rid, p["clinical_column"])
            left = [cell_id(e["output_id"], rid, c) for c in p["left_link_columns"] if c in e["output_columns"]]
            retained_left = [c for c in left if c in final_ancestors]
            if clinical in final_ancestors and retained_left:
                surviving.append({"final_row": rid, "join_row": rid,
                                  "clinical_cell": clinical, "physiological_cells": retained_left})
        if surviving:
            witnesses.append({"event_id": e["event_id"], "rule_id": rule["id"],
                              "policy_id": p["id"], "policy_version": p["version"],
                              "join_keys": e["parameters"]["on"], "scope": rule["scope"],
                              "applicable_to": final, "retained_associations": surviving,
                              "mint_categories": rule["mint_categories"],
                              "restrict_roles_to": rule["restrict_roles_to"]})
    minted_categories = set().union(*(set(w["mint_categories"]) for w in witnesses)) if minting else set()
    minted_roles = set(p["roles"])
    if minting:
        for w in witnesses:
            minted_roles.intersection_update(w["restrict_roles_to"])
    complete = alg.mint(inherited, minted_categories, minted_roles if minting else None)
    source_names = sorted({cells[c]["source_id"] for c in selected_roots})
    return {"status": "SUPPORTED", "run_id": bundle["run_id"], "controller": bundle["controller"],
            "final_artifact": final, "final_version": bundle["final_version"],
            "policy_version": p["version"], "policy_sha256": digest(p),
            "inherited": inherited, "final": complete,
            "minted_categories": sorted(minted_categories), "minted_allowed_roles": sorted(minted_roles),
            "minting_enabled": minting, "contributor_mode": contributor_mode,
            "contributors": sorted(selected_roots), "actual_contributors": sorted(actual_roots),
            "contributing_sources": source_names, "accessed_sources": sorted(read),
            "read_but_not_contributing": sorted(read - set(source_names)),
            "minting_witnesses": witnesses if minting else [],
            "suppressed_minting_witnesses": witnesses if not minting else [],
            "final_cells": outcells, "final_cell_roots": {c: sorted(roots[c]) for c in outcells},
            "evidence_scope": "complete controlled execution; no disclosure/attack/erasure-completion claim"}


def materialize(runtime, result: dict[str, Any]) -> None:
    """Use PrivacyProv's graph and PrivacyAnnotation schema for final audit data."""
    graph = runtime.graph
    final = graph.nodes[("DatasetArtifact", result["final_artifact"])]
    audit_id = f"{runtime.run_id}::annotation_reconstruction"
    run = graph.get_or_create_node("StepRun", audit_id, operatorType="AUDIT", status="SUCCESS",
                                   policy_version=runtime.policy["version"])
    graph.add_rel("used", "StepRun", audit_id, "DatasetArtifact", final.key)
    runtime.algebra.annotate(final, result["final"], origin="propagated:bounded_reconstruction", run=run)
    final.props.update(contributing_sources=result["contributing_sources"],
                       contributor_count=len(result["contributors"]), policy_version=runtime.policy["version"],
                       minting_enabled=result["minting_enabled"], controller=runtime.controller)
    # Inherited cell labels remain distinct from the final association-scoped label.
    for cid, source_ids in result["final_cell_roots"].items():
        facets = runtime.algebra.combine(runtime.source_cells[s]["annotation"] for s in source_ids)
        runtime.algebra._merge_privacy_props(graph.nodes[("DataCellArtifact", cid)],
                                             runtime.algebra.parse(facets), "propagated:cell")
    for i, w in enumerate(result["minting_witnesses"]):
        wid = f"{runtime.run_id}::minting::{i:03d}"
        graph.get_or_create_node("MintingEvidence", wid, rule_id=w["rule_id"],
                                  policy_version=w["policy_version"], categories=w["mint_categories"],
                                  restricted_roles=w["restrict_roles_to"], retained_rows=len(w["retained_associations"]),
                                  target=final.key, scope=w["scope"])
        graph.add_rel("wasGeneratedBy", "MintingEvidence", wid, "StepRun", audit_id)
        graph.add_rel("mintedBy", "MintingEvidence", wid, "StepRun", w["event_id"])
        graph.add_rel("appliesTo", "MintingEvidence", wid, "DatasetArtifact", final.key)
        graph.add_rel("usedPolicy", "MintingEvidence", wid, "OperationPolicy", runtime.policy["id"])
        for assoc in w["retained_associations"]:
            for c in [assoc["clinical_cell"], *assoc["physiological_cells"]]:
                graph.add_rel("supportedBy", "MintingEvidence", wid, "DataCellArtifact", c)
