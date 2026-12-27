"""Summarize exactly the preregistered questions, with no model access."""
import argparse
from pathlib import Path
from collections import Counter
from benchmark_run import items,validate,STAGES,TARGETS,MODELS

ARMS=[(p,m) for p in TARGETS for m in MODELS]


def votes(v):
    a,b,*_=v
    if any(x is None for x in v) or a==b:
        return None
    return tuple('4' if x==a else '3' if x==b else '-' for x in v[2:])


def analyze(paths,mode,independent=False):
    if not 1<=len(paths)<=2:
        raise ValueError('pilot [extension]')
    if independent and len(paths)!=1:
        raise ValueError('separate run required')
    answers={}
    records={}
    qs={}
    for stage,path in zip(STAGES[1:] if independent else STAGES,paths):
        for item in items(stage):
            qs[item['id']]=item
        for provider in TARGETS:
            for r in validate(path/('bench-'+provider+'.jsonl'),mode,provider,stage):
                k=r['item'],provider,r['model']
                records[k]=r
                answers[k]=r['answer']
    def four(q):
        return [answers[q,p,m] for p,m in ARMS]
    table = ['# '+mode+' · 四路选择对照','',
             '列序为原厂 M4、原厂 M3、SophNet M4、SophNet M3。缺答含截断和格式不符。','',
             '|题目|标准|原4|原3|S4|S3|','|---|---|---|---|---|---|']
    counts=Counter()
    bench=[q for q in sorted(qs) if q.startswith('B')]
    prefs=[q for q in sorted(qs) if q.startswith('F')]
    for q in bench+prefs:
        key=qs[q].get('answer','偏好')
        vals=four(q)
        table.append('|'+ '|'.join([q,key]+[x or '缺答' for x in vals])+'|')
        if q in bench:
            v=votes(vals)
            if v:
                counts[v]+=1
    table+=['','## MMLU-Pro 子集','',
            '|端点|计划|可评分|正确|正确/计划|正确/可评分|截断|',
            '|---|---|---|---|---|---|---|']
    for p,m in ARMS:
        vals=[answers[q,p,m] for q in bench]
        valid=sum(x is not None for x in vals)
        correct=sum(x==qs[q]['answer'] for q,x in zip(bench,vals))
        cut=sum(records[q,p,m]['finish']=='length' for q in bench)
        ratio=f'{correct/valid:.1%}' if valid else '—'
        table.append(f'|{p} {m}|{len(bench)}|{valid}|{correct}|{correct/len(bench):.1%}|{ratio}|{cut}|')
    both=[q for q in bench if None not in four(q)[:2]]
    diff=[q for q in both if four(q)[0]!=four(q)[1]]
    table+=['',f'原厂双有效 {len(both)} 题，其中选择不同 {len(diff)} 题。四路有效且原厂分歧 {sum(counts.values())} 题。']
    for j,m in enumerate(MODELS):
        stat=Counter()
        for pair,n in counts.items():
            stat[pair[j]]+=n
        table.append(f"- SophNet {m} 匹配原厂 M4 / M3 / 均不匹配 = {stat['4']} / {stat['3']} / {stat['-']}。")
    table+=['','## 语义选项换位','',
            '同一道题必须原版和换位版选中同一语义。仅在两端四路都稳定且两个原厂型号选择不同的组上比较。']
    if independent:
        table.append('独立批次只有换位版，不单独计算语义稳定性。')
    elif len(paths)==2:
        stable=[0]*4
        comparisons=[]
        for q in prefs:
            if not q.endswith('a'):
                continue
            r=q[:-1]+'b'
            mapped=[qs[r]['labels'][ord(x)-65] if x else None for x in four(r)]
            v=[a if a==b else None for a,b in zip(four(q),mapped)]
            stable=[n+int(x is not None) for n,x in zip(stable,v)]
            if votes(v):
                comparisons.append((q[:-1],votes(v)))
        table+=['','四路各自稳定组数（分母 8）为 '+' / '.join(map(str,stable))+'。',f'可用于方向比较 {len(comparisons)} 组。']
        for group,pair in comparisons:
            table.append(f'- {group}，S4/S3 各匹配的原厂型号（- 为均不同） {pair[0]} / {pair[1]}。')
    else:
        table.append('首阶段仅有原版，暂不评估换位稳定性。')
    table+=['','仅描述选择行为。相同答案、共同错误与分数差异均不能认证模型权重。']
    return '\n'.join(table)+'\n'


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=('live','offline'),required=True)
    p.add_argument('--independent',action='store_true')
    p.add_argument('paths',nargs='+',type=Path)
    a=p.parse_args()
    print(analyze(a.paths,a.mode,a.independent),end='')
