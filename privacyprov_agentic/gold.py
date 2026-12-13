"""Small, independently stated expectations for the default synthetic policy.

These literal sets are deliberately separate from production propagation. They
are not applicable to a customized policy; the independent replay then remains
the configured reference, and separate manual gold should be supplied.
"""
from __future__ import annotations


def manual_gold(scenario: str) -> dict[str, list[str]]:
    base = {"C": ["biometric", "health", "quasi_identifier", "sensitive_personal_data"],
            "U": ["QA", "research"], "R": ["r_D"], "A": ["DPO", "DataScientist"]}
    if scenario in ("E2", "E4", "E5", "E7"):
        base["U"] = ["research"]
        base["R"] = ["r_D", "r_N"]
    if scenario in ("E2", "E4", "E5"):
        base["C"] = sorted(base["C"] + ["privacy_risk", "reidentification_risk"])
        base["A"] = ["DPO"]
    return base
