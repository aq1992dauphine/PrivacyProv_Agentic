"""A pandas-facing insertion point for a single feature-preparation step."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import pandas as pd

from .controllers import SCENARIOS, execute_scenario, task_goal
from .fixtures import load_policy, sources_from_frames
from .live_agent import ChatClient, run_live
from .reconstruct import materialize, reconstruct
from .reference import evaluate_reference
from .runtime import BoundedRuntime


@dataclass
class PreparationResult:
    dataframe: pd.DataFrame
    annotation: dict[str, Any]
    reference: dict[str, Any]
    runtime: BoundedRuntime
    session: dict[str, Any] | None = None


def prepare_dataframe(d: pd.DataFrame, supplementary: pd.DataFrame, *,
                      run_id: str, scenario: str = 'E4', policy: dict | None = None,
                      output_dir: Path | str | None = None,
                      live_client: ChatClient | None = None,
                      goal_kind: str = 'enriched') -> PreparationResult:
    """Prepare a final dataset and reconstruct its annotation.

    Call this at the S6 boundary after ordinary curation/normalization. Inputs
    must match a fully annotated registered schema; see sources_from_frames.
    `scenario` selects a deterministic fixture unless live_client is supplied.
    No source-value snapshots are exported by this API. final.csv is the intended
    generated artifact; graph/trace files still contain sensitive governance data
    and require protected storage. Downstream model annotations are not inferred.
    """
    p=policy or load_policy()
    sources=sources_from_frames(d,supplementary,p)
    rt=BoundedRuntime(sources,p,run_id=run_id,output_dir=output_dir,
                      controller='live_llm' if live_client else SCENARIOS[scenario]['controller'])
    session=None
    if live_client:
        session=run_live(rt,task_goal(goal_kind,p),live_client)
        if session['status']!='SUCCESS':
            from .common import write_json
            if output_dir:write_json(Path(output_dir)/'agent_session.json',session)
            raise RuntimeError(session.get('error','Live agent failed'))
    else:
        execute_scenario(rt,scenario)
    annotation=reconstruct(rt.bundle(),minting=True if live_client else SCENARIOS[scenario]['minting'])
    reference=evaluate_reference(sources,p,rt.events)
    materialize(rt,annotation)
    if output_dir:
        from .common import write_json
        rt.export(output_dir,annotation,include_source_snapshots=False)
        write_json(Path(output_dir)/'reference.json',reference)
        if session:write_json(Path(output_dir)/'agent_session.json',session)
    final=rt.tables[rt.final_id]
    return PreparationResult(pd.DataFrame(final.rows,columns=final.columns),annotation,reference,rt,session)
