"""Optional Neo4j import and audit runner. No APOC or unrestricted Cypher needed.

This path requires a user-provided running database and is not exercised by the
in-memory experiments. Actual Neo4j outcomes are recorded separately.
"""
from __future__ import annotations

import os
import re
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any
from .audits import QUERY_SUITE, expected_query
from .common import canonical, milliseconds, percentile, read_json, write_csv, write_json
from .experiments import start_manifest

VISIBILITY = "MATCH (y:PPXNode {ppx_uid:$root}) RETURN $role IN coalesce(y.privacy_roles,[]) AS visible"
BASE = "MATCH (y:PPXNode {ppx_uid:$root}) WHERE $role IN coalesce(y.privacy_roles,[]) "
QUERIES = {
    "contributors": BASE + "MATCH (y)-[:containsDR]->()-[:containsRC]->(c:DataCellArtifact) "
        "MATCH (c)-[:wasDerivedFrom*0..]->(s:DataCellArtifact) "
        "WHERE s.is_source=true AND $role IN coalesce(s.privacy_roles,[]) "
        "RETURN collect(DISTINCT s.source_id) AS sources",
    "sensitivity": BASE + "RETURN y.privacy_categories AS categories",
    "minting_origin": BASE + "MATCH (w:MintingEvidence)-[:appliesTo]->(y) "
        "MATCH (w)-[:mintedBy]->(e:StepRun) "
        "RETURN e.key AS event_id,w.rule_id AS rule_id,w.policy_version AS policy_version ORDER BY event_id",
    "purpose": BASE + "RETURN $purpose IN coalesce(y.privacy_usages,[]) AS permitted",
    "retention": BASE + "RETURN y.privacy_erasures AS obligations",
    "erasure_impact": BASE + "MATCH (y)-[:containsDR]->()-[:containsRC]->(c:DataCellArtifact) "
        "MATCH (c)-[:wasDerivedFrom*0..]->(s:DataCellArtifact) "
        "WHERE s.is_source=true AND s.source_id=$source AND $role IN coalesce(s.privacy_roles,[]) "
        "RETURN count(s)>0 AS affects_final,collect(DISTINCT s.privacy_erasures) AS obligation_lists"
}


def uid(run_id: str, label: str, key: str) -> str:
    return f"{run_id}|{label}|{key}"


def props_neo(props: dict) -> dict:
    out={}
    for key,value in props.items():
        if value is None: continue
        if isinstance(value,dict) or (isinstance(value,list) and any(isinstance(v,(dict,list)) for v in value)):
            out[key+"_json"]=canonical(value)
        else: out[key]=value
    return out


def import_graph(driver, database: str, graph: dict, run_id: str, *, replace: bool=False) -> None:
    if replace:
        driver.execute_query("MATCH (n:PPXNode {ppx_run_id:$run}) DETACH DELETE n",run=run_id,database_=database)
    else:
        rows,_,_=driver.execute_query("MATCH (n:PPXNode {ppx_run_id:$run}) RETURN count(n) AS n",run=run_id,database_=database)
        if rows and rows[0]['n']:
            raise ValueError(f"Run {run_id} already exists in Neo4j; use --replace for that run only")
    driver.execute_query("CREATE CONSTRAINT ppx_uid_unique IF NOT EXISTS FOR (n:PPXNode) REQUIRE n.ppx_uid IS UNIQUE",database_=database)
    groups=defaultdict(list)
    for n in graph['nodes']:
        label=n['label']
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',label):raise ValueError("Invalid graph label")
        props=props_neo({k:v for k,v in n.items() if k!='label'})
        props.update(ppx_run_id=run_id)
        groups[label].append({"uid":uid(run_id,label,n['key']),"props":props})
    for label,items in groups.items():
        for start in range(0,len(items),1000):
            driver.execute_query(f"UNWIND $rows AS row MERGE (n:PPXNode {{ppx_uid:row.uid}}) SET n:{label} SET n += row.props",
                                 rows=items[start:start+1000],database_=database)
    groups=defaultdict(list)
    for e in graph['relationships']:
        typ=e['type']
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',typ):raise ValueError("Invalid relationship type")
        groups[typ].append({"start":uid(run_id,e['start_label'],e['start_key']),
                            "end":uid(run_id,e['end_label'],e['end_key']),
                            "props":props_neo({k:v for k,v in e.items() if k not in ('type','start_label','start_key','end_label','end_key')})})
    for typ,items in groups.items():
        for start in range(0,len(items),1000):
            driver.execute_query(f"UNWIND $rows AS row MATCH (a:PPXNode {{ppx_uid:row.start}}) "
                                 f"MATCH (b:PPXNode {{ppx_uid:row.end}}) CREATE (a)-[r:{typ}]->(b) SET r += row.props",
                                 rows=items[start:start+1000],database_=database)


def query(driver,database: str,name: str,root: str,*,role='DPO',purpose='QA',source='N') -> dict:
    params={'root':root,'role':role,'purpose':purpose,'source':source}
    visible,_,_=driver.execute_query(VISIBILITY,parameters_=params,database_=database)
    allowed=bool(visible and visible[0]['visible'])
    if name=='visibility':return {'visible':allowed}
    if not allowed:return {'status':'NOT_VISIBLE'}
    records,_,_=driver.execute_query(QUERIES[name],parameters_=params,database_=database)
    rows=[dict(x) for x in records]
    if name=='contributors':return {'sources':sorted(rows[0]['sources']) if rows else []}
    if name=='sensitivity':return {'categories':sorted(rows[0]['categories'])}
    if name=='minting_origin':return {'origins':rows}
    if name=='purpose':return {'purpose':purpose,'permitted':bool(rows[0]['permitted'])}
    if name=='retention':return {'obligations':sorted(rows[0]['obligations'])}
    if name=='erasure_impact':
        return {'source':source,'affects_final':bool(rows and rows[0]['affects_final']),
                'inherited_obligations':sorted(set().union(*(set(x) for x in rows[0]['obligation_lists']))) if rows else []}
    raise ValueError(name)


def run_neo4j(input_dir: Path,output: Path,*,uri: str,user: str,password_env: str,database: str='neo4j',
              repeats: int=5,replace: bool=False) -> list[dict]:
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise RuntimeError("Install the optional database dependency: pip install -e '.[neo4j]'") from exc
    password=os.environ.get(password_env)
    if not password:raise ValueError(f"Set environment variable {password_env}; do not put passwords in command arguments")
    manifest=start_manifest(output,'2_neo4j_audit_support',{'input':str(input_dir),'database':database,'repeats':repeats,'backend':'neo4j'})
    rows=[]
    with GraphDatabase.driver(uri,auth=(user,password)) as driver:
        driver.verify_connectivity()
        for entry in read_json(input_dir/'run_index.json'):
            if entry['status']!='SUCCESS':continue
            d=input_dir/'runs'/entry['path'];bundle=read_json(d/'trace.json');ref=read_json(d/'reference.json')
            t=time.perf_counter_ns();import_graph(driver,database,read_json(d/'graph.json'),entry['run_id'],replace=replace);import_ms=milliseconds(t)
            root=uid(entry['run_id'],'DatasetArtifact',bundle['final_artifact'])
            for qid,name,args in QUERY_SUITE:
                query(driver,database,name,root,**args)
                times=[]
                for _ in range(repeats):
                    t=time.perf_counter_ns();answer=query(driver,database,name,root,**args);times.append(milliseconds(t))
                expected=expected_query(name,ref,bundle['policy'],**args)
                rows.append({'run_id':entry['run_id'],'scenario':entry['scenario'],'controller':entry['controller'],
                             'is_ablation':entry.get('is_ablation',False),'query_id':qid,'backend':'neo4j',
                             'correct':answer==expected,'answer':answer,'expected':expected,'import_ms':import_ms,
                             'median_ms':statistics.median(times),'p95_ms':percentile(times,.95)})
                write_csv(output/'neo4j_audit_results.csv',rows)
    manifest.update(status='COMPLETE',neo4j_executed=True,queries=len(rows),correct=sum(x['correct'] for x in rows))
    write_json(output/'manifest.json',manifest)
    return rows
