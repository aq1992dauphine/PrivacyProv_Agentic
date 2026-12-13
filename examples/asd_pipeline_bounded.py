"""Ordinary preprocessing -> bounded S6 -> split/train/evaluate, with synthetic data.

This demonstrates the insertion API; it does not pretend the original enriched
four-record example is an unlinked, unannotated clinical dataset. The original
privacyprov/examples/asd_workflow_instrumented.py remains unchanged. Downstream
accuracy is a smoke check, not an experiment on clinical predictive performance.
Run from project root: python examples/asd_pipeline_bounded.py --output results/demo
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import accuracy_score

from privacyprov_agentic.api import prepare_dataframe
from privacyprov_agentic.fixtures import load_policy, make_sources
from privacyprov_agentic.common import write_json


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--scenario',choices=['E1','E2','E3','E4','E6','E7','E8'],default='E4')
    args=parser.parse_args()
    p=load_policy();sources=make_sources(40,7,p)
    # Stand-in for the curated/normalized D at the original S6 boundary.
    d=pd.DataFrame(sources['D'].rows);n=pd.DataFrame(sources['N'].rows)
    prepared=prepare_dataframe(d,n,run_id='asd_insertion_demo',scenario=args.scenario,policy=p,output_dir=args.output)
    y=prepared.dataframe
    features=['HR_norm','EDA_norm','ACC_norm']+(['h'] if 'h' in y else [])
    train,test=train_test_split(y,test_size=.25,random_state=7,stratify=y['chall_behav'])
    model=DecisionTreeClassifier(max_depth=3,random_state=7).fit(train[features],train['chall_behav'])
    result={'scenario':args.scenario,'final_feature_preparation_annotation':prepared.annotation['final'],
            'rows':len(y),'downstream_pipeline_completed':True,
            'synthetic_smoke_accuracy':float(accuracy_score(test['chall_behav'],model.predict(test[features]))),
            'warning':'Synthetic downstream smoke test only; do not report this as clinical accuracy or downstream privacy validation.'}
    write_json(args.output/'pipeline_smoke.json',result)
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
