"""Optional figures; matplotlib defaults are retained (no prescribed colours)."""
import argparse
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

p=argparse.ArgumentParser();p.add_argument('--results',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
r=pd.read_csv(a.results/'exp3'/'performance_summary.csv')
for metric,title,ylabel in [('instrumented_execution_ms_median','Instrumented tool execution','Milliseconds (median)'),
                            ('reconstruction_ms_median','Final-output annotation reconstruction','Milliseconds (median)'),
                            ('graph_json_bytes_median','Provenance graph size','Serialized JSON bytes')]:
    fig,ax=plt.subplots(figsize=(6.4,4))
    for scenario,g in r.groupby('scenario'):
        g=g.sort_values('n_records');ax.plot(g['n_records'],g[metric],marker='o',label=scenario)
    ax.set_xlabel('Synthetic records per source');ax.set_ylabel(ylabel);ax.set_title(title);ax.legend();fig.tight_layout()
    fig.savefig(a.output/(metric+'.png'),dpi=180);fig.savefig(a.output/(metric+'.svg'));plt.close(fig)
print(a.output.resolve())
