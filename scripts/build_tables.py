"""Build Markdown/LaTeX result tables from experiment files, never guessed values.

Usage: python scripts/build_tables.py --results results/offline --output results/tables
The input must contain exp1, exp2, exp3 from the `all` command. Live/Neo4j results
are separate and intentionally not merged into these controlled-fixture tables.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path


def rows(path):
    with path.open(newline='',encoding='utf-8') as f:return list(csv.DictReader(f))


def esc(x):
    return str(x).replace('\\','\\textbackslash{}').replace('_','\\_').replace('%','\\%').replace('&','\\&')


def table(headers,data,path):
    md=['| '+' | '.join(headers)+' |','|'+'|'.join(['---']*len(headers))+'|']
    md += ['| '+' | '.join(map(str,row))+' |' for row in data]
    path.with_suffix('.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    tex=['% Measured controlled/scripted results only. See manifests and methodology.',
         '\\begin{tabular}{'+'l'*len(headers)+'}','\\hline',
         ' & '.join(esc(x) for x in headers)+r' \\',r'\hline']
    tex += [' & '.join(esc(x) for x in row)+r' \\' for row in data]
    tex += [r'\hline',r'\end{tabular}']
    path.with_suffix('.tex').write_text('\n'.join(tex)+'\n',encoding='utf-8')


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--results',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    r=rows(a.results/'exp1'/'correctness.csv');data=[]
    for case in dict.fromkeys(x['scenario'] for x in r):
        g=[x for x in r if x['scenario']==case]
        ok=[x for x in g if x['status']=='SUCCESS']
        data.append([case,g[0]['controller'],len(g),len(ok),sum(x.get('annotation_exact')=='True' for x in ok),
                     sum(x.get('mechanism_check_pass')=='True' for x in ok)])
    table(['Scenario','Controller','Attempted','Completed','Full-policy exact','Mechanism pass'],data,a.output/'correctness')
    r=rows(a.results/'exp2'/'audit_results.csv');data=[]
    for q in dict.fromkeys(x['query_id'] for x in r):
        g=[x for x in r if x['query_id']==q and x['is_ablation']=='False']
        data.append([q,'in-memory',len(g),sum(x['correct']=='True' for x in g)])
    table(['Query','Backend','Non-ablation checks','Correct'],data,a.output/'audit_support')
    r=rows(a.results/'exp3'/'performance_summary.csv')
    data=[[x['scenario'],x['n_records'],x['repetitions'],f"{float(x['instrumented_execution_ms_median']):.3f}",
           f"{float(x['reconstruction_ms_median']):.3f}",f"{float(x['graph_json_bytes_median']):.0f}"] for x in r]
    table(['Path','Rows','Repeats','Execution ms','Reconstruction ms','Graph bytes'],data,a.output/'performance')
    (a.output/'READ_BEFORE_REPORTING.md').write_text(
        'These tables summarize controlled configured/scripted fixtures, not live LLM agents.\n'
        'E5 intentionally omits minting, so full-policy disagreement is expected.\n'
        'Do not describe in-memory query timings as Neo4j performance.\n'
        'Performance values are machine-specific. Report the manifests, input sizes, warm-ups and repetitions.\n'
        'Synthetic health-related values are not a clinical dataset or a re-identification benchmark.\n',encoding='utf-8')
    print(a.output.resolve())

if __name__=='__main__':main()
