from __future__ import annotations

import copy
import json
import random
import statistics
import time
import tracemalloc
from pathlib import Path
from typing import Any

from .audits import AuditIndex, QUERY_SUITE, expected_query
from .common import canonical, digest, environment, milliseconds, percentile, read_json, set_scores, write_csv, write_json
from .controllers import DEFAULT_SCENARIOS, SCENARIOS, execute_scenario, task_goal
from .fixtures import load_policy, make_sources
from .gold import manual_gold
from .live_agent import ChatClient, run_live
from .reconstruct import materialize, reconstruct
from .reference import evaluate_reference
from .runtime import BoundedRuntime


def start_manifest(directory: Path, experiment: str, config: dict) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    code_root = Path(__file__).parent
    fingerprint = digest({p.name: p.read_text(encoding="utf-8") for p in sorted(code_root.glob("*.py"))})
    m = {"experiment": experiment, "configuration": config, "environment": environment(),
         "code_fingerprint": fingerprint, "status": "RUNNING",
         "data_origin": "synthetic ASD-shaped fixtures, not a clinical validation",
         "live_results_included": False, "neo4j_executed": False}
    write_json(directory/"manifest.json", m)
    return m


def annotation_scores(actual: dict, expected: dict) -> dict:
    result = {}
    for facet in ("C", "U", "R", "A"):
        for k, v in set_scores(actual[facet], expected[facet]).items():
            result[f"{facet}_{k}"] = v
    result["annotation_exact"] = all(result[f"{f}_exact"] for f in ("C", "U", "R", "A"))
    return result


def _evaluate_run(runtime: BoundedRuntime, sources: dict, policy: dict, directory: Path,
                  *, minting: bool, scenario: str, repeat: int, n: int, seed: int,
                  execution_ms: float, setup_ms: float, session: dict | None = None) -> tuple[dict, dict]:
    t = time.perf_counter_ns()
    bundle = runtime.bundle()
    capture_bundle_ms = milliseconds(t)
    t = time.perf_counter_ns()
    result = reconstruct(bundle, minting=minting)
    reconstruct_ms = milliseconds(t)
    t = time.perf_counter_ns()
    ref = evaluate_reference(sources, policy, runtime.events)
    reference_ms = milliseconds(t)
    actual_rows = runtime.tables[runtime.final_id].rows
    data_equal = canonical(actual_rows) == canonical(ref["rows"])
    contributor_score = set_scores(result["contributors"], ref["contributors"])
    lineage_actual = {canonical([outcell, root]) for outcell, parents in result["final_cell_roots"].items() for root in parents}
    lineage_expected = {canonical([outcell, root]) for outcell, parents in ref["final_cell_roots"].items() for root in parents}
    lineage_score = set_scores(lineage_actual, lineage_expected)
    default_policy = digest(policy) == digest(load_policy())
    gold_exact = None
    if scenario in SCENARIOS and default_policy:
        gold_exact = all(set(ref["final"][f]) == set(manual_gold(scenario)[f]) for f in ("C", "U", "R", "A"))
    row = {"run_id": runtime.run_id, "scenario": scenario, "controller": runtime.controller,
           "n_records": n, "repeat": repeat, "seed": seed, "status": "SUCCESS", "is_ablation": not minting,
           "actual_enrichment": policy["clinical_column"] in runtime.tables[runtime.final_id].columns,
           "actual_join_keys": [e["parameters"]["on"] for e in runtime.events if e["op"] == "Join"],
           "data_equal_to_configured_replay": data_equal, "manual_gold_matches_reference": gold_exact,
           "contributor_exact": contributor_score["exact"], "contributor_precision": contributor_score["precision"],
           "contributor_recall": contributor_score["recall"],
           "cell_lineage_exact": lineage_score["exact"], "cell_lineage_precision": lineage_score["precision"],
           "cell_lineage_recall": lineage_score["recall"], "contributing_sources": result["contributing_sources"],
           "read_but_not_contributing": result["read_but_not_contributing"],
           "setup_ms": setup_ms, "execution_ms": execution_ms, "bundle_ms": capture_bundle_ms,
           "reconstruction_ms": reconstruct_ms, "reference_ms": reference_ms,
           "operation_count": len(runtime.events), "minting_witness_count": len(result["minting_witnesses"]),
           **annotation_scores(result["final"], ref["final"])}
    if minting:
        row["mechanism_check_pass"] = data_equal and contributor_score["exact"] and lineage_score["exact"] and row["annotation_exact"] and gold_exact is not False
    else:
        row["mechanism_check_pass"] = data_equal and contributor_score["exact"] and lineage_score["exact"] and all(
            set(result["final"][f]) == set(ref["inherited"][f]) for f in ("C", "U", "R", "A"))
    if session is not None:
        row.update(model_rounds=session["model_rounds"], invalid_proposals=session["invalid_proposals"],
                   model_request_ms=session["model_request_ms"], end_to_end_ms=session["end_to_end_ms"],
                   task_success=session["task_success"])
        write_json(directory/"agent_session.json", session)
    materialize(runtime, result)
    runtime.export(directory, result, include_source_snapshots=True)
    write_json(directory/"reference.json", ref)
    write_json(directory/"metrics.json", row)
    entry = {"run_id": runtime.run_id, "path": str(directory.name), "scenario": scenario,
             "controller": runtime.controller, "status": "SUCCESS", "is_ablation": not minting}
    return row, entry


def experiment1(output: Path, *, n: int = 4, repeats: int = 3, seed: int = 7,
                scenarios: list[str] | None = None, policy: dict | None = None) -> list[dict]:
    p = policy or load_policy()
    scenarios = scenarios or DEFAULT_SCENARIOS
    manifest = start_manifest(output, "1_correctness_equivalence", {"n": n, "repeats": repeats, "seed": seed,
                                                                  "scenarios": scenarios, "mode": "configured_and_scripted"})
    rows, index = [], []
    runs = output/"runs"; runs.mkdir(parents=True, exist_ok=True)
    for repeat in range(repeats):
        sources = make_sources(n, seed+repeat, p)
        for scenario in scenarios:
            spec = SCENARIOS[scenario]
            rid = f"{scenario}_n{n}_seed{seed+repeat}_rep{repeat}"
            directory = runs/rid
            try:
                start = time.perf_counter_ns()
                rt = BoundedRuntime(sources, p, run_id=rid, output_dir=directory,
                                    controller=spec["controller"])
                setup_ms = milliseconds(start)
                start = time.perf_counter_ns(); execute_scenario(rt, scenario); elapsed = milliseconds(start)
                row, entry = _evaluate_run(rt, sources, p, directory, minting=spec["minting"], scenario=scenario,
                                          repeat=repeat, n=n, seed=seed+repeat, execution_ms=elapsed, setup_ms=setup_ms)
            except Exception as exc:
                row = {"run_id": rid, "scenario": scenario, "controller": spec["controller"], "n_records": n,
                       "repeat": repeat, "seed": seed+repeat, "status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
                write_json(directory/"failure.json", row)
                entry = {"run_id": rid, "path": rid, "scenario": scenario, "status": "FAILED", "controller": spec["controller"]}
            rows.append(row); index.append(entry)
            write_csv(output/"correctness.csv", rows)
            write_json(output/"run_index.json", index)
    pairs = []
    for repeat in range(repeats):
        for a,b in (("E1","E3"),("E2","E4"),("E1","E6"),("E1","E8")):
            left = next((r for r in rows if r["scenario"] == a and r["repeat"] == repeat and r["status"] == "SUCCESS"), None)
            right = next((r for r in rows if r["scenario"] == b and r["repeat"] == repeat and r["status"] == "SUCCESS"), None)
            if left and right:
                aa = read_json(runs/left["run_id"]/"annotation.json")
                bb = read_json(runs/right["run_id"]/"annotation.json")
                pairs.append({"configured_or_reference": a, "compared": b, "repeat": repeat,
                              "annotations_equal": all(set(aa["final"][f]) == set(bb["final"][f]) for f in ("C","U","R","A")),
                              "contributors_equal": aa["contributors"] == bb["contributors"]})
    write_csv(output/"paired_equivalence.csv", pairs)
    ablations=[]
    for entry in index:
        if entry['status'] != 'SUCCESS' or entry.get('is_ablation'):
            continue
        d=runs/entry['path'];bundle=read_json(d/'trace.json');ref=read_json(d/'reference.json')
        for mode in ('all_candidates','original_only'):
            ablated=reconstruct(bundle,contributor_mode=mode)
            ablations.append({'run_id':entry['run_id'],'scenario':entry['scenario'],
                              'controller':entry['controller'],'mechanism_mode':mode,
                              'is_intentional_ablation':True,
                              **annotation_scores(ablated['final'],ref['final'])})
    write_csv(output/'contributor_ablations.csv',ablations)
    manifest.update(status="COMPLETE", trials=len(rows), failed=sum(x["status"] != "SUCCESS" for x in rows),
                    mechanism_failures=sum(x.get("mechanism_check_pass") is False for x in rows))
    write_json(output/"manifest.json", manifest)
    summarize_experiment1(output, rows)
    return rows


def live_experiment(output: Path, client: ChatClient, *, n: int = 4, repeats: int = 5,
                    seed: int = 7, policy: dict | None = None) -> list[dict]:
    p = policy or load_policy()
    manifest = start_manifest(output, "1_live_agent_with_configured_replay", {"n":n,"repeats_per_goal":repeats,"seed":seed,
                                                                           "chat":client.config.public()})
    rows, index = [], []
    runs = output/"runs";runs.mkdir(parents=True, exist_ok=True)
    for repeat in range(repeats):
        for kind in ("base", "enriched"):
            rid = f"live_{kind}_n{n}_seed{seed+repeat}_rep{repeat}"
            directory = runs/rid
            sources = make_sources(n, seed+repeat, p)
            start = time.perf_counter_ns()
            rt = BoundedRuntime(sources,p,run_id=rid,output_dir=directory,controller="live_llm")
            setup_ms=milliseconds(start)
            session=run_live(rt,task_goal(kind,p,repeat),client)
            if session["status"] == "SUCCESS":
                required = set(p["base_columns"]) | ({p["clinical_column"]} if kind == "enriched" else set())
                session["task_success"] = set(rt.tables[rt.final_id].columns) == required
                try:
                    row,entry=_evaluate_run(rt,sources,p,directory,minting=True,scenario=f"live_{kind}",repeat=repeat,n=n,
                                            seed=seed+repeat,execution_ms=session["end_to_end_ms"],setup_ms=setup_ms,session=session)
                except Exception as exc:
                    session.update(status="FAILED",error=f"Evaluation failure: {exc}")
            if session["status"] != "SUCCESS":
                row={"run_id":rid,"scenario":f"live_{kind}","controller":"live_llm","n_records":n,"repeat":repeat,
                     "seed":seed+repeat,"status":"FAILED","error":session.get("error"),
                     "model_rounds":session["model_rounds"],"invalid_proposals":session["invalid_proposals"],
                     "model_request_ms":session["model_request_ms"],"end_to_end_ms":session["end_to_end_ms"],"task_success":False}
                entry={"run_id":rid,"path":rid,"scenario":f"live_{kind}","controller":"live_llm","status":"FAILED"}
                write_json(directory/"agent_session.json",session)
                write_json(directory/"partial_events.json",rt.events)
                write_json(directory/"attempts.json",rt.attempts)
                write_json(directory/"failure.json",row)
            rows.append(row); index.append(entry)
            write_csv(output/"correctness.csv",rows);write_json(output/"run_index.json",index)
    manifest.update(status="COMPLETE",live_results_included=True,trials=len(rows),
                    failed=sum(r["status"]!="SUCCESS" for r in rows),
                    task_successes=sum(r.get("task_success") is True for r in rows))
    write_json(output/"manifest.json",manifest);summarize_experiment1(output,rows)
    return rows


def summarize_experiment1(output: Path, rows: list[dict]) -> None:
    lines=["# Experiment 1: observed results", "", "Generated from recorded runs; no results are assumed.",
           "Scripted controllers provide deterministic branch coverage, not live LLM evidence.", "",
           "| Scenario | Controller | Attempted | Completed | Full-policy exact | Mechanism checks passed |",
           "|---|---|---:|---:|---:|---:|"]
    for scenario in dict.fromkeys(r['scenario'] for r in rows):
        group=[r for r in rows if r['scenario']==scenario]
        ok=[r for r in group if r['status']=='SUCCESS']
        lines.append(f"| {scenario} | {group[0]['controller']} | {len(group)} | {len(ok)} | {sum(r.get('annotation_exact') is True for r in ok)} | {sum(r.get('mechanism_check_pass') is True for r in ok)} |")
    lines += ["", "E5 deliberately suppresses minting while the full reference policy remains unchanged. Its expected discrepancy is an ablation result, not a successful full-policy annotation.",
              "For live runs, task success and propagation correctness are separate measurements; failed trials remain in the denominator.",
              "Synthetic records are not a clinical validation. No re-identification attack or completed erasure is evaluated."]
    (output/"summary.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def experiment2(input_dir: Path, output: Path, *, query_repeats: int = 5) -> list[dict]:
    manifest = start_manifest(output,"2_graph_audit_support",{"input":str(input_dir),"query_repeats":query_repeats,"backend":"in_memory"})
    records=[]
    run_index = read_json(input_dir/"run_index.json")
    if not any(e.get("status") == "SUCCESS" for e in run_index):
        raise ValueError("No successful traces are available for the audit experiment")
    for entry in run_index:
        if entry['status'] != 'SUCCESS':
            continue
        d=input_dir/"runs"/entry['path']
        bundle=read_json(d/"trace.json");ref=read_json(d/"reference.json")
        t=time.perf_counter_ns();graph=AuditIndex(read_json(d/"graph.json"));index_ms=milliseconds(t)
        for qid, name, args in QUERY_SUITE:
            expected=expected_query(name,ref,bundle['policy'],**args)
            graph.query(name,bundle['final_artifact'],**args)  # excluded warm-up
            times=[]
            for _ in range(query_repeats):
                start=time.perf_counter_ns();answer=graph.query(name,bundle['final_artifact'],**args);times.append(milliseconds(start))
            records.append({"run_id":entry['run_id'],"scenario":entry['scenario'],"controller":entry['controller'],
                            "is_ablation":entry.get('is_ablation',False),"query_id":qid,"backend":"in_memory",
                            "correct":answer==expected,"answer":answer,"expected":expected,"index_ms":index_ms,
                            "query_repeats":query_repeats,"median_ms":statistics.median(times),"p95_ms":percentile(times,.95)})
    write_csv(output/"audit_results.csv",records)
    manifest.update(status="COMPLETE",queries=len(records),correct=sum(r['correct'] for r in records))
    write_json(output/"manifest.json",manifest)
    production=[r for r in records if not r['is_ablation']]
    (output/"summary.md").write_text(
        f"# Experiment 2\n\nBackend: in-memory queries over exported provenance graphs (not Neo4j).\n\n"
        f"Non-ablation queries: {sum(r['correct'] for r in production)}/{len(production)} correct.\n"
        f"All queries including intentional ablations: {sum(r['correct'] for r in records)}/{len(records)} correct.\n\n"
        "Role arguments implement an experimental authorized view, not authenticated production access control.\n"
        "Erasure queries identify affected artifacts; they do not prove deletion.\n",encoding='utf-8')
    return records


def experiment3(output: Path, *, sizes: list[int] | None=None, repeats: int=5, seed: int=7,
                policy: dict | None=None, measure_memory: bool=False) -> list[dict]:
    sizes=sizes or [4,50,200];p=policy or load_policy()
    manifest=start_manifest(output,"3_runtime_storage_cost",{"sizes":sizes,"repeats":repeats,"seed":seed,
                                                             "controller":"configured_replay","live_model_calls":False,
                                                             "memory_profile_is_separate":measure_memory})
    records=[];query_records=[];memory_records=[]
    for n in sizes:
        for scenario in ("E1","E2"):
            for rep in range(-1,repeats):
                s=make_sources(n,seed+max(rep,0),p)
                rid=f"perf_{scenario}_n{n}_rep{rep}"
                # Build a separate immutable plan before either timed execution.
                planrt=BoundedRuntime(s,p,run_id=rid+'_plan',capture=False)
                execute_scenario(planrt,scenario)
                plan=copy.deepcopy(planrt.events)
                order=["plain","instrumented"]
                random.Random(seed+n+rep).shuffle(order)
                setup_ms=instrumented_ms=plain_ms=plain_setup_ms=0.0
                rt=None;plain=None
                for which in order:
                    if which=='plain':
                        t=time.perf_counter_ns();plainrt=BoundedRuntime(s,p,run_id=rid+'_plain',capture=False,controller='configured_replay');plain_setup_ms=milliseconds(t)
                        t=time.perf_counter_ns();execute_scenario(plainrt,scenario);plain_ms=milliseconds(t)
                        plain={"rows":plainrt.tables[plainrt.final_id].rows}
                    else:
                        t=time.perf_counter_ns();rt=BoundedRuntime(s,p,run_id=rid,controller='configured_replay');setup_ms=milliseconds(t)
                        t=time.perf_counter_ns();execute_scenario(rt,scenario);instrumented_ms=milliseconds(t)
                assert rt is not None and plain is not None
                t=time.perf_counter_ns();b=rt.bundle();bundle_ms=milliseconds(t)
                t=time.perf_counter_ns();result=reconstruct(b);recon_ms=milliseconds(t)
                t=time.perf_counter_ns();materialize(rt,result);materialize_ms=milliseconds(t)
                t=time.perf_counter_ns();g=rt.graph.to_json_dict();serialized=json.dumps(g,default=str).encode();serialize_ms=milliseconds(t)
                t=time.perf_counter_ns();idx=AuditIndex(g);index_ms=milliseconds(t)
                ref=evaluate_reference(s,p,rt.events)
                if rep < 0: # one excluded warm-up per size/path
                    continue
                exact=all(set(result['final'][f])==set(ref['final'][f]) for f in ('C','U','R','A'))
                records.append({"scenario":scenario,"n_records":n,"repeat":rep,"controller":"configured_replay",
                                "timing_order":order,"data_equal":canonical(plain['rows'])==canonical(rt.tables[rt.final_id].rows),
                                "annotation_exact":exact,"source_setup_ms":setup_ms,"plain_source_setup_ms":plain_setup_ms,"plain_execution_ms":plain_ms,
                                "instrumented_execution_ms":instrumented_ms,"bundle_ms":bundle_ms,
                                "reconstruction_ms":recon_ms,"annotation_materialization_ms":materialize_ms,
                                "serialization_ms":serialize_ms,"audit_index_ms":index_ms,
                                "incremental_execution_ms":instrumented_ms-plain_ms,
                                "instrumented_to_plain_ratio":instrumented_ms/plain_ms if plain_ms else None,
                                "nodes":len(g['nodes']),"edges":len(g['relationships']),"graph_json_bytes":len(serialized),
                                "trace_json_bytes":len(canonical(b).encode()),"operation_count":len(rt.events)})
                for qid,name,args in QUERY_SUITE:
                    idx.query(name,rt.final_id,**args)
                    times=[]
                    for _ in range(5):
                        t=time.perf_counter_ns();answer=idx.query(name,rt.final_id,**args);times.append(milliseconds(t))
                    query_records.append({"scenario":scenario,"n_records":n,"repeat":rep,"query_id":qid,
                                          "backend":"in_memory","median_ms":statistics.median(times),
                                          "correct":answer==expected_query(name,ref,p,**args)})
                write_csv(output/"performance_raw.csv",records)
                write_csv(output/"query_scaling.csv",query_records)
            if measure_memory:
                tracemalloc.start()
                m=BoundedRuntime(make_sources(n,seed,p),p,run_id=f'memory_{scenario}_{n}')
                execute_scenario(m,scenario);a=reconstruct(m.bundle());materialize(m,a)
                _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
                memory_records.append({"scenario":scenario,"n_records":n,"python_peak_traced_bytes":peak,
                                       "measurement":"separate pass; Python allocations only, not RSS"})
    summaries=[]
    for n in sizes:
        for scenario in ('E1','E2'):
            group=[r for r in records if r['n_records']==n and r['scenario']==scenario]
            item={"scenario":scenario,"n_records":n,"repetitions":len(group)}
            for metric in ('plain_execution_ms','instrumented_execution_ms','source_setup_ms','plain_source_setup_ms','bundle_ms',
                           'reconstruction_ms','annotation_materialization_ms','graph_json_bytes','trace_json_bytes'):
                vals=[r[metric] for r in group]
                item[metric+'_median']=statistics.median(vals);item[metric+'_p95']=percentile(vals,.95)
            summaries.append(item)
    write_csv(output/"performance_summary.csv",summaries)
    if memory_records: write_csv(output/"memory_separate_pass.csv",memory_records)
    manifest.update(status='COMPLETE',measurements=len(records),
                    all_data_equal=all(r['data_equal'] for r in records),
                    all_annotations_exact=all(r['annotation_exact'] for r in records))
    write_json(output/"manifest.json",manifest)
    lines=['# Experiment 3','',
           'Measured local fixture costs. No live model calls or Neo4j timings are included.',
           'Source registration, tool execution, bundle construction, reconstruction, annotation materialization and serialization are separate.',
           'Plain execution uses the same bounded data-tool implementation with fine-grained capture disabled; contract checks and the minimal action skeleton are retained.',
           'The execution ratio measures incremental capture over that common controller/tool path; source registration and offline annotation costs are reported separately.',
           'File saving is excluded from both timed paths. One warm-up is excluded per size/path. Order is randomized; raw repetitions are retained.', '',
           '| Path | Rows | Repeats | Instrumented execution median ms | Reconstruction median ms | Graph bytes median |',
           '|---|---:|---:|---:|---:|---:|']
    for r in summaries:
        lines.append(f"| {r['scenario']} | {r['n_records']} | {r['repetitions']} | {r['instrumented_execution_ms_median']:.3f} | {r['reconstruction_ms_median']:.3f} | {r['graph_json_bytes_median']:.0f} |")
    (output/'summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return records
