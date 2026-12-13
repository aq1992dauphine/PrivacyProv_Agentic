"""In-memory audit queries over the EXPORTED provenance graph.

These queries do not read experiment gold labels or annotation.json. The role
argument illustrates the manuscript's authorized view, but is not authentication.
"""
from __future__ import annotations

from typing import Any


class AuditIndex:
    def __init__(self, graph: dict[str, Any]):
        self.nodes = {(n["label"], n["key"]): n for n in graph["nodes"]}
        self.adj = {}
        for e in graph["relationships"]:
            self.adj.setdefault((e["start_label"], e["start_key"], e["type"]), []).append((e["end_label"], e["end_key"]))

    def node(self, label: str, key: str) -> dict:
        return self.nodes[(label, key)]

    def allowed(self, final: str, role: str) -> bool:
        return role in self.node("DatasetArtifact", final).get("privacy_roles", [])

    def root_cells(self, final: str) -> set[tuple[str, str]]:
        stack = []
        for label, key in self.adj.get(("DatasetArtifact", final, "containsDR"), []):
            stack += self.adj.get((label, key, "containsRC"), [])
        seen, roots = set(), set()
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            pred = self.adj.get((*node, "wasDerivedFrom"), [])
            if pred:
                stack += pred
            elif self.nodes[node].get("is_source"):
                roots.add(node)
        return roots

    def query(self, name: str, final: str, *, role: str = "DPO", purpose: str = "QA",
              source: str = "N") -> dict[str, Any]:
        visible = self.allowed(final, role)
        if name == "visibility":
            return {"visible": visible}
        if not visible:
            return {"status": "NOT_VISIBLE"}
        out = self.node("DatasetArtifact", final)
        if name == "contributors":
            roots = self.root_cells(final)
            # Both source and final endpoint permissions must allow the query.
            vals = {self.nodes[x]["source_id"] for x in roots
                    if role in self.nodes[x].get("privacy_roles", [])}
            return {"sources": sorted(vals)}
        if name == "sensitivity":
            return {"categories": sorted(out.get("privacy_categories", []))}
        if name == "minting_origin":
            origins = []
            for (label, key), node in self.nodes.items():
                if label != "MintingEvidence" or ("DatasetArtifact", final) not in self.adj.get((label, key, "appliesTo"), []):
                    continue
                for _, eid in self.adj.get((label, key, "mintedBy"), []):
                    origins.append({"event_id": eid, "rule_id": node["rule_id"], "policy_version": node["policy_version"]})
            return {"origins": sorted(origins, key=lambda x: x["event_id"])}
        if name == "purpose":
            return {"purpose": purpose, "permitted": purpose in out.get("privacy_usages", [])}
        if name == "retention":
            return {"obligations": sorted(out.get("privacy_erasures", []))}
        if name == "erasure_impact":
            roots = [self.nodes[c] for c in self.root_cells(final)
                     if self.nodes[c].get("source_id") == source and role in self.nodes[c].get("privacy_roles", [])]
            return {"source": source, "affects_final": bool(roots),
                    "inherited_obligations": sorted(set().union(*(set(n.get("privacy_erasures", [])) for n in roots))) if roots else []}
        raise ValueError(f"Unknown query: {name}")


QUERY_SUITE = [
    ("Q1_contributors", "contributors", {}),
    ("Q2_sensitivity", "sensitivity", {}),
    ("Q3_minting_origin", "minting_origin", {}),
    ("Q4a_purpose_QA", "purpose", {"purpose": "QA"}),
    ("Q4b_purpose_research", "purpose", {"purpose": "research"}),
    ("Q5a_retention", "retention", {}),
    ("Q5b_erasure_N", "erasure_impact", {"source": "N"}),
    ("Q6a_visibility_DataScientist", "visibility", {"role": "DataScientist"}),
    ("Q6b_visibility_DPO", "visibility", {"role": "DPO"})
]


def expected_query(name: str, reference: dict, policy: dict, **kwargs) -> dict:
    role = kwargs.get("role", "DPO")
    final = reference["final"]
    if name == "visibility":
        return {"visible": role in final["A"]}
    if role not in final["A"]:
        return {"status": "NOT_VISIBLE"}
    if name == "contributors":
        return {"sources": reference["contributing_sources"]}
    if name == "sensitivity":
        return {"categories": final["C"]}
    if name == "minting_origin":
        return {"origins": [{"event_id": eid, "rule_id": policy["join_policy"]["id"],
                              "policy_version": policy["version"]} for eid in reference["minting_event_ids"]]}
    if name == "purpose":
        purpose = kwargs.get("purpose", "QA")
        return {"purpose": purpose, "permitted": purpose in final["U"]}
    if name == "retention":
        return {"obligations": final["R"]}
    if name == "erasure_impact":
        source = kwargs.get("source", "N")
        present = source in reference["contributing_sources"]
        return {"source": source, "affects_final": present,
                "inherited_obligations": sorted(policy["source_governance"][source]["R"]) if present else []}
    raise ValueError(name)
