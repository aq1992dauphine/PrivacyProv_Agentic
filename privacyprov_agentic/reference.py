"""Independent configured replay/reference evaluator.

Uses pandas merge and direct source symbols, not runtime cell_map, reconstruction
results, minting_witnesses or PrivacyProv's facet implementation. It necessarily
shares the declared policy/specification, but has a separate data/lineage path.
Small literal/manual expectations in gold.py are an additional independent check.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import pandas as pd
from .fixtures import Source
from .runtime import cell_id


@dataclass
class RefTable:
    data: pd.DataFrame
    origins: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    semantics: dict[str, list[str]] = field(default_factory=dict)
    candidates: list[dict[str, Any]] = field(default_factory=list)


def close(categories, implications):
    result = set(categories)
    while True:
        extended = result | {t for c in result for t in implications.get(c, [])}
        if extended == result:
            return sorted(result)
        result = extended


def evaluate_reference(sources: dict[str, Source], policy: dict, events: list[dict],
                       *, lineage: bool = True) -> dict[str, Any]:
    tables, source_anns = {}, {}
    for name, s in sources.items():
        df = pd.DataFrame(s.rows, columns=s.columns, index=[f"r{i:06d}" for i in range(len(s.rows))])
        t = RefTable(df, semantics=s.categories)
        if lineage:
            for rid in df.index:
                for c in df.columns:
                    ident = cell_id(s.uid, rid, c)
                    t.origins[(rid, c)] = {ident}
                    source_anns[ident] = {"C": set(s.categories[c]), **{f: set(s.governance[f]) for f in ("U", "R", "A")},
                                          "source_id": name}
        tables[s.uid] = t
    final_id = None
    for e in events:
        op, ins, params = e["op"], e["input_ids"], e["parameters"]
        if op == "Read":
            # Touch/copy the registered source to approximate the real Read boundary.
            tables[ins[0]].data = tables[ins[0]].data.copy()
            continue
        if op == "Save":
            final_id = ins[0]; continue
        if op == "Project":
            src = tables[ins[0]]
            cols = params["columns"]
            t = RefTable(src.data.loc[:, cols].copy(), semantics={c: src.semantics[c] for c in cols},
                         candidates=list(src.candidates))
            if lineage:
                t.origins = {(rid, c): set(src.origins[(rid, c)]) for rid in t.data.index for c in cols}
        elif op == "Join":
            l, r = tables[ins[0]], tables[ins[1]]
            on, h = params["on"], policy["clinical_column"]
            # Independent merge + row-id columns validate actual values and alignment.
            lf = l.data.copy(); lf["__left_rid"] = lf.index
            rf = r.data.loc[:, on+[h]].copy(); rf["__right_rid"] = rf.index
            merged = lf.merge(rf, on=on, how="left", sort=False, validate="one_to_one", indicator=True)
            if len(merged) != len(r.data) or not (merged["_merge"] == "both").all():
                raise ValueError("Reference requires total one-to-one matching")
            merged = merged.set_index("__left_rid")
            outcols = list(l.data.columns)+[h]
            outdata = merged.loc[:, outcols].copy()
            t = RefTable(outdata, semantics={**l.semantics, h: r.semantics[h]},
                         candidates=list(l.candidates)+list(r.candidates))
            trigger = any(policy["join_policy"]["key_category"] in close(src.semantics[c], policy["category_implications"])
                          for src in (l, r) for c in on)
            if lineage:
                for rid in outdata.index:
                    rrid = merged.at[rid, "__right_rid"]
                    for c in l.data.columns:
                        t.origins[(rid, c)] = set(l.origins[(rid, c)])
                    t.origins[(rid, h)] = set(r.origins[(rrid, h)])
                    if trigger:
                        left_roots = set().union(*(l.origins[(rid, c)] for c in policy["left_link_columns"] if c in l.data.columns))
                        t.candidates.append({"event_id": e["event_id"], "row": rid,
                                             "left": left_roots, "right": set(r.origins[(rrid, h)])})
        else:
            raise ValueError(f"Reference does not support {op}")
        tables[e["output_id"]] = t
    if final_id is None:
        raise ValueError("No final output in reference execution")
    final = tables[final_id]
    rows = final.data.to_dict(orient="records")
    if not lineage:
        return {"rows": rows, "columns": list(final.data.columns)}
    roots = set().union(*final.origins.values())
    anns = [source_anns[x] for x in roots]
    inherited = {"C_explicit": sorted(set().union(*(x["C"] for x in anns))),
                 "U": sorted(set.intersection(*(x["U"] for x in anns))),
                 "R": sorted(set().union(*(x["R"] for x in anns))),
                 "A": sorted(set.intersection(*(x["A"] for x in anns)))}
    inherited["C"] = close(inherited["C_explicit"], policy["category_implications"])
    active = set()
    for candidate in final.candidates:
        rid = candidate["row"]
        if rid not in final.data.index:
            continue
        retained = set().union(*(final.origins[(rid, c)] for c in final.data.columns))
        if retained & candidate["left"] and retained & candidate["right"]:
            active.add(candidate["event_id"])
    annotation = {k: list(v) for k, v in inherited.items()}
    if active:
        annotation["C_explicit"] = sorted(set(annotation["C_explicit"]) | set(policy["join_policy"]["mint_categories"]))
        annotation["C"] = close(annotation["C_explicit"], policy["category_implications"])
        annotation["A"] = sorted(set(annotation["A"]) & set(policy["join_policy"]["restrict_roles_to"]))
    return {"rows": rows, "columns": list(final.data.columns), "final": annotation, "inherited": inherited,
            "contributors": sorted(roots), "contributing_sources": sorted({source_anns[x]["source_id"] for x in roots}),
            "final_cell_roots": {cell_id(final_id, rid, col): sorted(origins)
                                 for (rid, col), origins in final.origins.items()},
            "minting_event_ids": sorted(active)}
