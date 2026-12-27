"""Offline analysis of the precommitted IFEval subset and character MMD."""
from collections import Counter
import json
import argparse
from pathlib import Path
from met_run import REPS, MODELS, questions, validate
from met_stats import ARMS, analyze


def report(folder, mode):
    stats={}
    data={str(q['key']):{k:[] for k in ARMS} for q in questions()}
    for provider,stem in [('minimax','O'),('sophnet','S')]:
        batch=validate(folder/('met-'+provider+'.jsonl'),mode,provider,partial=True)
        for model in MODELS:
            arm=stem+model[-1]
            rows=[r for r in batch if r['model']==model]
            valid=[r for r in rows if r['state']=='ok']
            for r in valid:
                data[r['item']][arm].append(r['prefix'])
            stats[arm]=dict(planned=REPS*len(data),observed=len(rows),
                passed=sum(r['passed'] for r in valid),valid=len(valid),
                missing=REPS*len(data)-len(rows),states=dict(Counter(r['state'] for r in rows)),
                per_item={q:dict(valid=len(data[q][arm]),passed=sum(
                       r['passed'] for r in valid if r['item']==q),
                       unique=len({r['final_sha256'] for r in valid if r['item']==q})) for q in data})
    # Never silently turn a partial ten-repetition question into a four-repetition one.
    complete={q:g for q,g in data.items() if all(len(v)==REPS for v in g.values())}
    m=analyze(complete)
    m['excluded']=sorted(set(data)-set(complete))
    return dict(mode=mode,strict=stats,hamming=m)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('folder',type=Path)
    ap.add_argument('--mode',choices=('offline','live'),required=True)
    a=ap.parse_args()
    print(json.dumps(report(a.folder,a.mode),indent=2,sort_keys=True))
