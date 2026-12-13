"""Reuse PrivacyProv facets, ontology and graph annotation machinery.

The original engine skips empty U/A sets when intersecting and unions materialized
permissions on repeat annotation. This subclass uses strict *effective* facets:
all four keys are required, and [] explicitly means no permitted purpose/role.
No global monkey-patch or change to the user's original files is made.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence
from privacyprov.core.graph import ProvenanceGraph, Node
from privacyprov.privacy.models import PrivacyConfig
from privacyprov.privacy.operation_policy import OperationPolicyConfig
from privacyprov.privacy.propagation_engine import PrivacyFacets, PrivacyPropagationEngine


class EffectiveAnnotationAlgebra(PrivacyPropagationEngine):
    def __init__(self, policy: Mapping[str, Any], graph: ProvenanceGraph | None = None):
        self.policy = dict(policy)
        super().__init__(graph if graph is not None else ProvenanceGraph(),
                         PrivacyConfig.from_mapping(policy), OperationPolicyConfig())

    def parse(self, value: Mapping[str, Any]) -> PrivacyFacets:
        missing = {"C", "U", "R", "A"} - set(value)
        if missing:
            raise ValueError(f"Missing effective facets: {sorted(missing)}; empty and absent are distinct")
        for name in ("C", "U", "R", "A"):
            if not isinstance(value[name], (list, tuple, set, frozenset)):
                raise ValueError(f"Facet {name} must be a collection, not a scalar or null")
        explicit = sorted(set(value.get("C_explicit", value["C"])))
        return PrivacyFacets(C=sorted(self.ontology.closure(explicit)), C_explicit=explicit,
                             U=sorted(set(value["U"])), R=sorted(set(value["R"])), A=sorted(set(value["A"])))

    def _combine_facets(self, facets_list: Sequence[PrivacyFacets]) -> PrivacyFacets:
        if not facets_list:
            raise ValueError("The manuscript assumes a non-empty contributor set")
        explicit = set().union(*(set(f.C_explicit or f.C) for f in facets_list))
        return PrivacyFacets(
            C=sorted(self.ontology.closure(explicit)), C_explicit=sorted(explicit),
            U=sorted(set.intersection(*(set(f.U) for f in facets_list))),
            R=sorted(set().union(*(set(f.R) for f in facets_list))),
            A=sorted(set.intersection(*(set(f.A) for f in facets_list))))

    def combine(self, values: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
        return self._combine_facets([self.parse(x) for x in values]).as_props()

    def mint(self, value: Mapping[str, Any], categories: Iterable[str],
             roles: Iterable[str] | None) -> dict[str, list[str]]:
        f = self.parse(value)
        f.C_explicit = sorted(set(f.C_explicit) | set(categories))
        f.C = sorted(self.ontology.closure(f.C_explicit))
        # None = no new restriction; [] = deny all. Never broaden empty A.
        if roles is not None:
            f.A = sorted(set(f.A) & set(roles))
        return f.as_props()

    def annotate(self, node: Node, facets: Mapping[str, Any], *, origin: str,
                 run: Node | None = None) -> None:
        self._annotate_node(node, self.parse(facets), source=origin,
                            granularity="dataset", generated_by=run,
                            note="Bounded final-output annotation; effective C/U/R/A sets.")

    def _merge_privacy_props(self, node: Node, facets: PrivacyFacets, source: str) -> None:
        # A recomputation replaces the materialized effective annotation.
        for key, value in (("privacy_categories", facets.C),
                           ("privacy_categories_explicit", facets.C_explicit),
                           ("privacy_usages", facets.U), ("privacy_erasures", facets.R),
                           ("privacy_roles", facets.A)):
            node.props[key] = sorted(set(value))
        node.props["privacy_annotation_sources"] = [source]
