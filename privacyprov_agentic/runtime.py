"""Bounded data tools with explicit runtime bindings and fine-grained derivations.

The controller can choose operations, but cannot supply data values, execute code,
change policies, or access an unregistered source. Only total one-to-one joins
are implemented. Intermediate data are retained as evidence, not scored as new
paper outcomes. This is a research harness, not a production security boundary.
"""
from __future__ import annotations

import copy
import csv
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
import pandas as pd

from privacyprov import WorkflowContext
from .algebra import EffectiveAnnotationAlgebra
from .common import ContractError, digest, milliseconds, write_json
from .fixtures import Source


@dataclass
class Table:
    uid: str
    version: str
    columns: list[str]
    row_ids: list[str]
    rows: list[dict[str, Any]]
    semantics: dict[str, list[str]]


def cell_id(uid: str, rid: str, column: str) -> str:
    return f"{uid}::record::{rid}::cell::{column}"


def record_id(uid: str, rid: str) -> str:
    return f"{uid}::record::{rid}"


class BoundedRuntime:
    def __init__(self, sources: Mapping[str, Source], policy: dict[str, Any],
                 *, run_id: str, output_dir: Path | str | None = None,
                 capture: bool = True, keep_values: bool = False,
                 controller: str = "configured"):
        self.sources = copy.deepcopy(dict(sources))
        self.policy = copy.deepcopy(policy)
        self.run_id = run_id
        self.controller = controller
        self.output_dir = Path(output_dir).resolve() if output_dir is not None else None
        self.capture = capture
        self.keep_values = keep_values
        self.ctx = WorkflowContext("ASD_bounded_feature_preparation", run_id=run_id,
                                   purpose="research", materialize_records=True,
                                   materialize_cells=True)
        self.graph = self.ctx.graph
        self.algebra = EffectiveAnnotationAlgebra(self.policy, self.graph)
        self.tables: dict[str, Table] = {}
        self.available: set[str] = set()
        self.events: list[dict[str, Any]] = []
        self.attempts: list[dict[str, Any]] = []
        self.read_sources: set[str] = set()
        self.source_cells: dict[str, dict[str, Any]] = {}
        self.final_id: str | None = None
        self.parent = f"{run_id}::S6_agentic_feature_preparation"
        self.graph.get_or_create_node("Step", "S6_agentic_feature_preparation",
                                      name="S6_agentic_feature_preparation", contract=self.policy["contract"])
        self.graph.get_or_create_node("StepRun", self.parent, controller=controller,
                                      run_id=run_id, operatorType="COMPOSITE", status="RUNNING")
        self.graph.add_rel("executes", "StepRun", self.parent, "Step", "S6_agentic_feature_preparation")
        self.graph.add_rel("contains", "PipelineRun", run_id, "StepRun", self.parent)
        self.graph.get_or_create_node("OperationPolicy", self.policy["id"],
                                      version=self.policy["version"], sha256=digest(self.policy))
        expected = set(self.policy["contract"]["source_ids"])
        if set(self.sources) != expected:
            raise ContractError(f"Expected registered sources {sorted(expected)}")
        for name, source in self.sources.items():
            if not source.rows or not source.columns:
                raise ContractError("Empty source datasets are outside the evaluated setting")
            if source.source_id != name or set(source.categories) != set(source.columns):
                raise ContractError(f"Inconsistent source identity or missing column labels: {name}")
            for row in source.rows:
                if list(row) != source.columns or any(pd.isna(v) for v in row.values()):
                    raise ContractError("Source rows must have consistent schemas and no null values")
            table = Table(source.uid, source.version, source.columns,
                          [f"r{i:06d}" for i in range(len(source.rows))],
                          copy.deepcopy(source.rows), copy.deepcopy(source.categories))
            self.tables[table.uid] = table
            if capture:
                self._register(table, is_source=True, source_id=name)
            anns = []
            for rid, row in zip(table.row_ids, table.rows):
                for col in table.columns:
                    ann = self.algebra.parse({"C": source.categories[col], **source.governance}).as_props()
                    cid = cell_id(table.uid, rid, col)
                    self.source_cells[cid] = {"source_id": name, "dataset_id": table.uid,
                                              "source_version": table.version, "row_id": rid,
                                              "column": col, "annotation": ann}
                    anns.append(ann)
                    if capture:
                        n = self.graph.nodes[("DataCellArtifact", cid)]
                        n.props.update(source_id=name, source_version=table.version, is_source=True)
                        self.algebra._merge_privacy_props(n, self.algebra.parse(ann), "asserted:effective")
            if capture:
                self.algebra._merge_privacy_props(self.graph.nodes[("DatasetArtifact", table.uid)],
                                                   self.algebra.parse(self.algebra.combine(anns)), "asserted:summary")

    def _register(self, table: Table, *, is_source: bool = False, source_id: str | None = None) -> None:
        frame = pd.DataFrame(table.rows, columns=table.columns, index=table.row_ids)
        self.ctx.register_dataframe(table.uid, frame, source="bounded_tools", role="source" if is_source else "intermediate")
        node = self.graph.nodes[("DatasetArtifact", table.uid)]
        node.props.update(version=table.version, is_source=is_source, source_id=source_id,
                          column_semantics=table.semantics, run_id=self.run_id)
        if not self.keep_values:
            for rid in table.row_ids:
                for col in table.columns:
                    self.graph.nodes[("DataCellArtifact", cell_id(table.uid, rid, col))].props.pop("value", None)

    def catalog(self) -> dict[str, Any]:
        """Only approved metadata, never protected row values, enters LLM context."""
        return {name: {"version": src.version, "columns": src.columns,
                       "description": src.description, "registered_key_options": self.policy["contract"]["allowed_join_keys"]}
                for name, src in self.sources.items()}

    def _get(self, handle: str) -> Table:
        if handle not in self.available:
            raise ContractError("Unknown or unread artifact handle")
        return self.tables[handle]

    def _new_table(self, rows: list[dict[str, Any]], rowids: list[str], columns: list[str],
                   semantics: dict, seq: int) -> Table:
        version = digest({"columns": columns, "rows": rows})
        uid = f"{self.run_id}::artifact::{seq:03d}@{version[:12]}"
        return Table(uid, version, columns, rowids, rows, copy.deepcopy(semantics))

    def execute(self, action: Mapping[str, Any]) -> dict[str, Any]:
        """Execute a validated action; rejected proposals are not fabricated events."""
        started = time.perf_counter_ns()
        action = copy.deepcopy(dict(action))
        if self.final_id is not None:
            raise ContractError("This execution already saved its final artifact")
        if len(self.attempts) >= int(self.policy["contract"]["max_operations"]):
            raise ContractError("Execution operation budget exceeded")
        attempt = {"attempt": len(self.attempts)+1, "action": action, "status": "REQUESTED"}
        self.attempts.append(attempt)
        try:
            result = self._execute(action)
            attempt.update(status="SUCCESS", elapsed_ms=milliseconds(started))
            return result
        except (ContractError, KeyError, TypeError, ValueError, OSError) as exc:
            attempt.update(status="REJECTED", error=f"{type(exc).__name__}: {exc}", elapsed_ms=milliseconds(started))
            raise ContractError(str(exc)) from exc

    def _execute(self, action: dict[str, Any]) -> dict[str, Any]:
        op = action.get("op")
        keys = {"Read": {"op", "source"}, "Project": {"op", "input", "columns"},
                "Join": {"op", "left", "right", "on"}, "Save": {"op", "input", "filename"}}
        if op not in self.policy["contract"]["operations"] or op not in keys:
            raise ContractError("Unsupported operation")
        if set(action) != keys[op]:
            raise ContractError(f"{op} requires exactly {sorted(keys[op])}")
        seq = len(self.events)+1
        event: dict[str, Any] = {"event_id": f"{self.run_id}::event::{seq:03d}", "sequence": seq,
                                "op": op, "status": "SUCCESS", "action": action,
                                "policy_id": self.policy["id"], "policy_version": self.policy["version"],
                                "policy_sha256": digest(self.policy), "input_ids": [], "input_versions": {},
                                "output_id": None, "parameters": {}, "cell_map": {}}
        table = None
        if op == "Read":
            name = action["source"]
            if name not in self.sources or "read" not in self.policy["contract"]["rights"].get(name, []):
                raise ContractError("Source is undeclared or read permission is absent")
            table = self.tables[self.sources[name].uid]
            self.available.add(table.uid)
            self.read_sources.add(name)
            event.update(input_ids=[table.uid], input_versions={table.uid: table.version}, parameters={"source": name})
        elif op == "Project":
            src = self._get(action["input"])
            cols = action["columns"]
            if not isinstance(cols, list) or not cols or any(not isinstance(c, str) for c in cols):
                raise ContractError("Projection columns must be a non-empty string list")
            if len(set(cols)) != len(cols) or not set(cols) <= set(src.columns):
                raise ContractError("Invalid, duplicate or unknown projection columns")
            table = self._new_table([{c: row[c] for c in cols} for row in src.rows], list(src.row_ids),
                                    cols, {c: src.semantics[c] for c in cols}, seq)
            event.update(input_ids=[src.uid], input_versions={src.uid: src.version},
                         parameters={"columns": cols})
            if self.capture:
                event["cell_map"] = {cell_id(table.uid, rid, c): [cell_id(src.uid, rid, c)]
                                     for rid in table.row_ids for c in cols}
        elif op == "Join":
            left, right = self._get(action["left"]), self._get(action["right"])
            on = action["on"]
            if on not in self.policy["contract"]["allowed_join_keys"]:
                raise ContractError("Undeclared join-key configuration")
            if not set(on) <= set(left.columns) & set(right.columns):
                raise ContractError("Join key is missing from an input")
            clinical = self.policy["clinical_column"]
            if clinical not in right.columns or clinical in left.columns:
                raise ContractError("Join must append the clinical h field from the right input")
            if not set(self.policy["left_link_columns"]) & set(left.columns):
                raise ContractError("Left join input must retain a physiological feature")
            def key(row): return tuple(row[c] for c in on)
            left_keys = [key(row) for row in left.rows]
            right_keys = [key(row) for row in right.rows]
            if len(set(left_keys)) != len(left_keys) or len(set(right_keys)) != len(right_keys):
                raise ContractError("Only one-to-one joins are supported; keys are not unique")
            if set(left_keys) != set(right_keys):
                raise ContractError("Total matching is required; unmatched rows are outside this experiment")
            lookup = {key(row): (rid, row) for rid, row in zip(right.row_ids, right.rows)}
            rows, matches = [], []
            for rid, row in zip(left.row_ids, left.rows):
                rrid, rrow = lookup[key(row)]
                rows.append({**row, clinical: rrow[clinical]})
                matches.append({"output_row": rid, "left_row": rid, "right_row": rrid})
            cols = left.columns + [clinical]
            table = self._new_table(rows, list(left.row_ids), cols,
                                    {**left.semantics, clinical: right.semantics[clinical]}, seq)
            cmap = {}
            if self.capture:
                for match in matches:
                    rid, rrid = match["output_row"], match["right_row"]
                    for c in left.columns:
                        cmap[cell_id(table.uid, rid, c)] = [cell_id(left.uid, rid, c)]
                    cmap[cell_id(table.uid, rid, clinical)] = [cell_id(right.uid, rrid, clinical)]
            event.update(input_ids=[left.uid, right.uid], input_versions={left.uid: left.version, right.uid: right.version},
                         parameters={"on": on, "join_type": "inner", "cardinality": "total_one_to_one", "right_columns": [clinical]},
                         matches=matches, cell_map=cmap,
                         key_semantics={"left": {k: left.semantics[k] for k in on},
                                        "right": {k: right.semantics[k] for k in on}})
        elif op == "Save":
            table = self._get(action["input"])
            name = action["filename"]
            if name not in self.policy["contract"]["save_filenames"]:
                raise ContractError("Output location is outside the execution contract")
            base = set(self.policy["base_columns"])
            if set(table.columns) not in (base, base | {self.policy["clinical_column"]}):
                raise ContractError("Final schema does not match either declared output schema")
            event.update(input_ids=[table.uid], input_versions={table.uid: table.version},
                         parameters={"filename": name, "final_artifact": table.uid})
            if self.output_dir is not None:
                target = (self.output_dir / name).resolve()
                if target.parent != self.output_dir:
                    raise ContractError("Output path traversal is forbidden")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.DictWriter(handle, fieldnames=table.columns)
                    writer.writeheader(); writer.writerows(table.rows)
            self.final_id = table.uid
        if op in ("Project", "Join"):
            assert table is not None
            event.update(output_id=table.uid, output_version=table.version,
                         output_columns=table.columns, output_row_ids=table.row_ids,
                         output_semantics=table.semantics)
            self.tables[table.uid] = table
            self.available.add(table.uid)
            if self.capture:
                self._register(table)
        if self.capture:
            self.events.append(event)
            self._capture_event(event)
        else:
            # This mode is only for plain timing; it is never accepted as audit evidence.
            self.events.append({k: v for k, v in event.items() if k != "cell_map"})
        if self.final_id:
            self.graph.nodes[("StepRun", self.parent)].props["status"] = "SUCCESS"
        assert table is not None
        return {"handle": table.uid, "columns": table.columns,
                "saved": self.final_id is not None}

    def _capture_event(self, e: dict) -> None:
        eid, op = e["event_id"], e["op"]
        self.graph.get_or_create_node("StepRun", eid, operatorType={"Project": "RED", "Join": "FUS"}.get(op, op.upper()),
                                      operation=op, parameters=e["parameters"], sequence=e["sequence"],
                                      input_bindings=e["input_ids"], output_bindings=[e["output_id"]] if e["output_id"] else [],
                                      status="SUCCESS", policy_version=e["policy_version"])
        self.graph.add_rel("hasSubStepRun", "StepRun", self.parent, "StepRun", eid)
        for uid in e["input_ids"]:
            self.graph.add_rel("used", "StepRun", eid, "DatasetArtifact", uid)
        if e["output_id"]:
            table = self.tables[e["output_id"]]
            self.graph.add_rel("wasGeneratedBy", "DatasetArtifact", table.uid, "StepRun", eid)
            input_cell_dataset = {}
            for uid in e["input_ids"]:
                src = self.tables[uid]
                for rid in src.row_ids:
                    for c in src.columns:
                        input_cell_dataset[cell_id(uid, rid, c)] = uid
            used_for_values = set()
            for outcell, incells in e["cell_map"].items():
                self.graph.add_rel("wasGeneratedBy", "DataCellArtifact", outcell, "StepRun", eid)
                for incell in incells:
                    self.graph.add_rel("wasDerivedFrom", "DataCellArtifact", outcell, "DataCellArtifact", incell,
                                       evidence="executed_copy_mapping", event_id=eid)
                    used_for_values.add(input_cell_dataset[incell])
            for uid in sorted(used_for_values):
                self.graph.add_rel("wasDerivedFrom", "DatasetArtifact", table.uid, "DatasetArtifact", uid,
                                   evidence="at_least_one_value_contributor", event_id=eid)
        if op == "Save":
            self.graph.nodes[("DatasetArtifact", self.final_id)].props["role"] = "final"
            self.graph.nodes[("DatasetArtifact", self.final_id)].props["location"] = e["parameters"]["filename"]

    def bundle(self) -> dict[str, Any]:
        if self.final_id is None:
            raise ContractError("No final output has been saved")
        if not self.capture:
            raise ContractError("Uninstrumented runs cannot produce evidence bundles")
        return {"schema_version": "1.0.0", "run_id": self.run_id, "controller": self.controller,
                "capture_complete_assumption": True, "policy": self.policy, "policy_sha256": digest(self.policy),
                "sources": {name: {"uid": s.uid, "version": s.version, "columns": s.columns,
                                    "row_ids": self.tables[s.uid].row_ids, "categories": s.categories,
                                    "governance": s.governance}
                            for name, s in self.sources.items()},
                "source_cells": self.source_cells, "events": copy.deepcopy(self.events),
                "attempts": copy.deepcopy(self.attempts), "final_artifact": self.final_id,
                "final_version": self.tables[self.final_id].version,
                "output_schema": self.tables[self.final_id].columns,
                "final_row_ids": self.tables[self.final_id].row_ids}

    def export(self, directory: Path | str, annotation: dict | None = None,
               *, include_source_snapshots: bool = False) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        write_json(directory / "trace.json", self.bundle())
        write_json(directory / "attempts.json", self.attempts)
        if annotation is not None:
            write_json(directory / "annotation.json", annotation)
        self.graph.export_json(directory / "graph.json")
        self.graph.export_neo4j_csv(directory / "nodes.csv", directory / "relationships.csv")
        # Explicit opt-in: experiment runners use synthetic fixtures. Real-data
        # callers should keep snapshots in a protected store, not publish them.
        if include_source_snapshots:
            write_json(directory / "sources.json", {k: s.to_dict() for k, s in self.sources.items()})
