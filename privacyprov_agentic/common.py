from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import random
import sys
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping


class ContractError(ValueError):
    """An action is outside the declared bounded execution contract."""


class EvidenceError(ValueError):
    """The available evidence cannot support the requested annotation."""


def json_default(obj: Any) -> Any:
    if is_dataclass(obj):
        return asdict(obj)
    if isinstance(obj, (set, frozenset)):
        return sorted(obj)
    if isinstance(obj, Path):
        return str(obj)
    if hasattr(obj, "item"):
        return obj.item()
    raise TypeError(f"Not JSON serializable: {type(obj).__name__}")


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False, default=json_default)


def digest(obj: Any) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def write_json(path: Path | str, value: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False,
                              default=json_default) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path | str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_csv(path: Path | str, records: list[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not records:
        path.write_text("", encoding="utf-8")
        return
    fields = list(dict.fromkeys(k for row in records for k in row))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in records:
            writer.writerow({k: canonical(v) if isinstance(v, (list, dict, set, tuple)) else v
                             for k, v in row.items()})


def environment() -> dict[str, Any]:
    versions = {}
    for name in ("pandas", "numpy", "scikit-learn", "PyYAML", "neo4j"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return {"python": sys.version, "platform": platform.platform(),
            "machine": platform.machine(), "processor": platform.processor(),
            "cpu_count": os.cpu_count(), "packages": versions,
            "clock": "time.perf_counter_ns", "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def set_scores(actual: Iterable[str], expected: Iterable[str]) -> dict[str, Any]:
    a, e = set(actual), set(expected)
    return {"exact": a == e, "precision": len(a & e) / len(a) if a else 1.0,
            "recall": len(a & e) / len(e) if e else 1.0,
            "missing": sorted(e - a), "extra": sorted(a - e)}


def milliseconds(start_ns: int) -> float:
    return (time.perf_counter_ns() - start_ns) / 1e6


def percentile(values: list[float], q: float) -> float:
    if not values:
        raise ValueError("An empty sample has no percentile")
    values = sorted(values)
    pos = (len(values)-1)*q
    lo = int(pos)
    hi = min(lo+1, len(values)-1)
    return values[lo] + (values[hi]-values[lo])*(pos-lo)
