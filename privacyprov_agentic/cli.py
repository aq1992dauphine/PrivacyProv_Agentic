from __future__ import annotations

import argparse
import sys
from pathlib import Path
from .common import read_json, write_json
from .controllers import DEFAULT_SCENARIOS
from .experiments import experiment1, experiment2, experiment3, live_experiment
from .fixtures import load_policy
from .live_agent import ChatClient, ChatConfig
from .reconstruct import reconstruct


def positive(value: str) -> int:
    n=int(value)
    if n < 1:raise argparse.ArgumentTypeError('Expected a positive integer')
    return n


def sizes(value: str) -> list[int]:
    return [positive(x.strip()) for x in value.split(',')]


def prepare_output(path: Path, overwrite: bool) -> None:
    if path.exists() and any(path.iterdir()) and not overwrite:
        raise ValueError(f"Output {path} is not empty. Choose another directory or pass --overwrite (files are replaced, not recursively deleted).")
    path.mkdir(parents=True,exist_ok=True)


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description='Bounded agentic PrivacyProv experiments. Offline is NOT a live-agent evaluation.')
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('all','experiment1','experiment2','experiment3','live','neo4j'):
        q=sub.add_parser(name)
        q.add_argument('--output',type=Path,required=True)
        q.add_argument('--overwrite',action='store_true')
        q.add_argument('--repeats',type=positive,default=5)
        if name in ('all','experiment1','experiment3','live'):
            q.add_argument('--seed',type=int,default=7)
            q.add_argument('--policy',type=Path)
        if name in ('all','experiment1','live'):
            q.add_argument('--n',type=positive,default=4)
        if name in ('all','experiment3'):
            q.add_argument('--sizes',type=sizes,default=[4,50,200])
            q.add_argument('--memory',action='store_true',help='Separate tracemalloc pass; never included in latency measurements')
        if name=='experiment1':
            q.add_argument('--scenarios',default=','.join(DEFAULT_SCENARIOS))
        if name in ('experiment2','neo4j'):
            q.add_argument('--input',type=Path,required=True,help='Experiment 1 or live directory containing run_index.json')
        if name=='live':
            q.add_argument('--protocol',choices=['ollama','openai'],required=True)
            q.add_argument('--base-url',required=True,help='Ollama host (no /api/chat), or OpenAI-compatible base ending /v1')
            q.add_argument('--model',required=True)
            q.add_argument('--api-key-env',default='PRIVACYPROV_API_KEY')
            q.add_argument('--timeout',type=float,default=120)
            q.add_argument('--max-turns',type=positive,default=12)
            q.add_argument('--max-output-tokens',type=positive,default=1024)
            q.add_argument('--temperature',type=float,default=None)
        if name=='neo4j':
            q.add_argument('--uri',default='bolt://localhost:7687')
            q.add_argument('--user',default='neo4j')
            q.add_argument('--password-env',default='NEO4J_PASSWORD')
            q.add_argument('--database',default='neo4j')
            q.add_argument('--replace',action='store_true',help='Replace only imported PPXNode nodes for these experiment runs')
    q=sub.add_parser('reconstruct');q.add_argument('--trace',type=Path,required=True);q.add_argument('--output',type=Path,required=True)
    q.add_argument('--no-minting',action='store_true')
    args=parser.parse_args(argv)
    try:
        if args.command=='reconstruct':
            result=reconstruct(read_json(args.trace),minting=not args.no_minting);write_json(args.output,result)
            print(f'Reconstructed annotation: {args.output}');return 0
        prepare_output(args.output,args.overwrite)
        p=load_policy(getattr(args,'policy',None))
        if args.command=='all':
            write_json(args.output/'run_manifest.json',{'mode':'offline_configured_and_scripted','live_model_calls':False,'neo4j_executed':False})
            a=experiment1(args.output/'exp1',n=args.n,repeats=args.repeats,seed=args.seed,policy=p)
            b=experiment2(args.output/'exp1',args.output/'exp2',query_repeats=args.repeats)
            c=experiment3(args.output/'exp3',sizes=args.sizes,repeats=args.repeats,seed=args.seed,policy=p,measure_memory=args.memory)
            failed=any(r['status']!='SUCCESS' or not r.get('mechanism_check_pass',False) for r in a)
            failed|=any(not r['correct'] for r in b if not r['is_ablation'])
            failed|=any(not r['annotation_exact'] or not r['data_equal'] for r in c)
            print(f'Completed {len(a)} configured/scripted trials, {len(b)} audit checks, {len(c)} performance measurements.')
            print('E5 is an intentional no-minting ablation. No live-agent or Neo4j result is claimed.')
        elif args.command=='experiment1':
            chosen=[x.strip() for x in args.scenarios.split(',')]
            if any(x not in DEFAULT_SCENARIOS for x in chosen):raise ValueError('Unknown scenario; choose E1 through E8')
            rows=experiment1(args.output,n=args.n,repeats=args.repeats,seed=args.seed,scenarios=chosen,policy=p)
            failed=any(r['status']!='SUCCESS' or not r.get('mechanism_check_pass',False) for r in rows)
        elif args.command=='experiment2':
            rows=experiment2(args.input,args.output,query_repeats=args.repeats)
            failed=any(not r['correct'] for r in rows if not r['is_ablation'])
        elif args.command=='experiment3':
            rows=experiment3(args.output,sizes=args.sizes,repeats=args.repeats,seed=args.seed,policy=p,measure_memory=args.memory)
            failed=any(not r['annotation_exact'] or not r['data_equal'] for r in rows)
        elif args.command=='live':
            config=ChatConfig(args.protocol,args.base_url,args.model,args.api_key_env,args.timeout,args.max_output_tokens,args.temperature,args.max_turns)
            rows=live_experiment(args.output,ChatClient(config),n=args.n,repeats=args.repeats,seed=args.seed,policy=p)
            failed=any(r['status']!='SUCCESS' or not r.get('mechanism_check_pass',False) or not r.get('task_success',False) for r in rows)
        else:
            from .neo4j_support import run_neo4j
            rows=run_neo4j(args.input,args.output,uri=args.uri,user=args.user,password_env=args.password_env,
                           database=args.database,repeats=args.repeats,replace=args.replace)
            failed=any(not r['correct'] for r in rows if not r['is_ablation'])
        print(f'Results: {args.output.resolve()}')
        return 2 if failed else 0
    except (ValueError,RuntimeError,FileNotFoundError,KeyError) as exc:
        print(f'Error: {exc}',file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
