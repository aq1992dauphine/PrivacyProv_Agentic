from __future__ import annotations

import copy
import random
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any
import pandas as pd
from .common import digest, read_json


@dataclass
class Source:
    source_id: str
    rows: list[dict[str, Any]]
    categories: dict[str, list[str]]
    governance: dict[str, list[str]]
    description: str

    @property
    def columns(self) -> list[str]:
        return list(self.rows[0]) if self.rows else []

    @property
    def version(self) -> str:
        return digest({"columns": self.columns, "rows": self.rows})

    @property
    def uid(self) -> str:
        return f"{self.source_id}@{self.version[:16]}"

    def to_dict(self) -> dict[str, Any]:
        return {"source_id": self.source_id, "version": self.version,
                "rows": self.rows, "categories": self.categories,
                "governance": self.governance, "description": self.description}


def load_policy(path: Path | str | None = None) -> dict[str, Any]:
    if path:
        p = read_json(path)
    else:
        p = read_json(files("privacyprov_agentic").joinpath("default_policy.json"))
    for key in ("id", "version", "roles", "usages", "source_governance", "column_categories",
                "base_columns", "clinical_column", "left_link_columns", "join_policy", "contract"):
        if key not in p:
            raise ValueError(f"Missing policy key: {key}")
    if p["join_policy"]["scope"] != "retained_same_record_physiological_clinical_association":
        raise ValueError("Only the documented retained-association minting scope is supported")
    return p


def make_sources(n: int = 4, seed: int = 7, policy: dict | None = None) -> dict[str, Source]:
    """Synthetic ASD-shaped rows, NOT clinical observations or the original ASD data.

    The target already has a health label: unlike a misleading toy policy, this
    does not pretend the original behaviour target is non-sensitive. Enrichment
    adds restrictions/risk even when it adds no previously absent health category.
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    p = policy or load_policy()
    rng = random.Random(seed)
    d, notes = [], []
    for i in range(n):
        # k is a synthetic registered QI tuple. Uniqueness is for testing the
        # supported total one-to-one join, not an anonymity claim.
        k = f"age{6+i%6}|area{10000+i:06d}|window{i%24:02d}"
        sid = f"opaque-{seed}-{i:06d}"
        d.append({"k": k, "sid": sid, "HR_norm": round(rng.random(), 6),
                  "EDA_norm": round(rng.random(), 6), "ACC_norm": round(rng.random(), 6),
                  "chall_behav": int(i % 2)})
        notes.append({"k": k, "sid": sid, "h": rng.randint(0, 5)})
    rng.shuffle(notes)  # Deliberately break index alignment: join provenance must use keys.
    return {name: Source(name, rows, copy.deepcopy(p["column_categories"][name]),
                         copy.deepcopy(p["source_governance"][name]), description)
            for name, rows, description in (
                ("D", d, "Synthetic physiological features and behavioural target"),
                ("N", notes, "Synthetic structured supplementary clinical assessment h"))}


def sources_from_frames(d: pd.DataFrame, n: pd.DataFrame, policy: dict | None = None) -> dict[str, Source]:
    """Adapter for an already-curated D and supplied N; keys must be explicit.

    Accepts only the bounded example schema. Extra sensitive columns are not
    silently ignored or mislabeled. Callers must preselect/annotate them explicitly.
    """
    p = policy or load_policy()
    result = {}
    for name, frame in (("D", d), ("N", n)):
        expected = set(p["column_categories"][name])
        if set(frame.columns) != expected or frame.empty or frame.isna().any().any():
            raise ValueError(f"{name} must be non-empty, without nulls, and have columns {sorted(expected)}")
        # to_json converts numpy scalars to JSON-native Python types.
        import json
        rows = json.loads(frame.to_json(orient="records", double_precision=15))
        result[name] = Source(name, rows, copy.deepcopy(p["column_categories"][name]),
                              copy.deepcopy(p["source_governance"][name]), "User-supplied registered source")
    return result
