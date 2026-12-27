"""Paired IFEval subset, fixed prompts, no user-provided input."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time

from fingerprint import TARGETS, error_class, post, strict_object
from probe import MAX_BYTES, encode, sha, token_count
from ife_score import strict

BASE = Path(__file__).resolve().parent
REPS = 10
MODELS = ('MiniMax-M4', 'MiniMax-M3')
PARAMS = dict(max_tokens=1920, stream=False, temperature=1, top_p=0.95,
              reasoning_effort='max')


def questions():
    qs = json.loads((BASE/'ife_cases.json').read_bytes(), object_pairs_hook=strict_object)
    if len(qs) != 6 or len({q['key'] for q in qs}) != 6:
        raise ValueError('questions')
    return qs


def plan():
    qs = questions()
    jobs = []
    for n in range(REPS):
        order = sorted(qs, key=lambda q: sha(encode([n,q['key']])))
        for i,q in enumerate(order):
            if not 1 <= len(q['prompt'].encode()) <= 1500:
                raise ValueError('prompt size')
            for m in MODELS[::1 if (n+i)%2==0 else -1]:
                body = dict(PARAMS,model=m,messages=[dict(role='user',content=q['prompt'])])
                jobs.append(dict(seq=len(jobs)+1, rep=n+1, item=str(q['key']), model=m,
                                 request_sha256=sha(encode(body))))
    return jobs


def text_fields(q, text):
    # No stylistic normalization. Remove only one complete leading reasoning block.
    if not isinstance(text,str):
        raise ValueError('no final text')
    final = re.sub(r'\A\s*<think>.*?</think>\s*', '', text, count=1, flags=re.S)
    if not final.strip() or '<think>' in final or '</think>' in final:
        raise ValueError('ambiguous answer')
    # A reproducible equality feature, NOT encryption. Public test prompts only.
    features = [int(sha(encode([i,c]))[:15],16)+1 for i,c in enumerate(final[:128])]
    return dict(passed=bool(strict(q,final)), final_sha256=sha(final.encode()),
                chars=len(final), prefix=features+[0]*(128-len(features)))


def sample(job,q,provider,mode,key):
    body = encode(dict(PARAMS,model=job['model'],messages=[dict(role='user',content=q['prompt'])]))
    if sha(body) != job['request_sha256']:
        raise ValueError('request')
    result = dict(job,provider=provider,mode=mode,started=datetime.now(timezone.utc).isoformat(),
                  state='transport',http=None,header_sha256=None,id_sha256=None,response_sha256=None,
                  echo=None,finish=None,prompt_tokens=None,completion_tokens=None,passed=None,
                  chars=None,final_sha256=None,prefix=None)
    begin = time.monotonic()
    try:
        if mode=='offline':
            code,data,rid = 200,encode(dict(model=job['model'],choices=[dict(
                finish_reason='stop',message=dict(content='Fixture text.'))],
                usage=dict(prompt_tokens=201,completion_tokens=20))),None
        elif mode=='live' and key:
            code,data,rid = post(provider,body,key,timeout=300)
        else:
            raise ValueError('unknown mode')
        result.update(http=code,state='invalid',header_sha256=rid)
        if len(data)>MAX_BYTES:
            return result
        result['response_sha256'] = sha(data)
        if code != 200:
            result['state']='http'
            return result
        obj = json.loads(data,object_pairs_hook=strict_object)
        if error_class(obj):
            result['state']='api'
            return result
        if isinstance(obj.get('id'),str):
            result['id_sha256']=sha(obj['id'].encode())
        result['echo']=obj.get('model') if obj.get('model') in MODELS else 'other'
        for f in ('prompt_tokens','completion_tokens'):
            result[f]=token_count(obj['usage'].get(f))
        if len(obj['choices'])!=1 or result['echo']!=job['model']:
            return result
        choice=obj['choices'][0]
        why=choice['finish_reason']
        result['finish']=why if why in ('stop','length') else 'other'
        if why=='length':
            result['state']='length'
        elif why=='stop' and not choice['message'].get('tool_calls'):
            result['state']='unscored'
            msg=choice['message']['content']
            if mode=='live' and key in (msg or ''):
                result['state']='invalid'
                return result
            result.update(text_fields(q,msg), state='ok')
    except Exception:
        pass
    finally:
        result['elapsed_ms']=int((time.monotonic()-begin)*1000)
    return result


def good(r):
    return (r['state'] in ('ok','length','unscored') and r['http']==200
            and r['echo']==r['model'] and r['finish'] in ('stop','length')
            and type(r["completion_tokens"]) is int and r["completion_tokens"]<=PARAMS["max_tokens"]
            and all(type(r[f]) is int and 0<=r[f]<=2048 for f in ('prompt_tokens','completion_tokens')))


def collect(mode,provider,dest):
    key=os.environ.get(TARGETS[provider][2]) if mode=='live' else None
    if mode=='live' and (not key or os.getenv('GITHUB_ACTIONS')!='true'
                         or os.getenv('GITHUB_RUN_NUMBER')!='2'
                         or os.getenv('GITHUB_RUN_ATTEMPT')!='1'
                         or os.getenv('GITHUB_REF')!='refs/heads/main'):
        raise ValueError('initial approved run only')
    jobs=plan()
    if encode(jobs)+b'\n'!=(BASE/'met_plan.json').read_bytes():
        raise ValueError('plan changed')
    qs={str(q['key']):q for q in questions()}
    dest.mkdir()
    with (dest/('met-'+provider+'.jsonl')).open('xb') as fp, ThreadPoolExecutor(2) as pool:
        for i in range(0,len(jobs),2):
            futures=[pool.submit(sample,j,qs[j['item']],provider,mode,key) for j in jobs[i:i+2]]
            pair=[f.result() for f in futures]
            for r in pair:
                fp.write(encode(r)+b'\n')
            fp.flush()
            if not all(map(good,pair)):
                return 1
    return 0


def validate(file,mode,provider,partial=False):
    lines=file.read_bytes().splitlines(keepends=True)
    jobs=plan()
    if not lines or len(lines)%2 or len(lines)>len(jobs) or encode(jobs)+b'\n'!=(BASE/'met_plan.json').read_bytes():
        raise ValueError('size or plan')
    records=[]
    qs={str(q['key']):q for q in questions()}
    for j,line in zip(jobs,lines):
        r=json.loads(line,object_pairs_hook=strict_object)
        template=sample(j,qs[j['item']],provider,'offline',None)
        if set(r)!=set(template) or encode(r)+b'\n'!=line or r['mode']!=mode or r['provider']!=provider:
            raise ValueError('schema')
        if any(type(r[k])!=type(v) or r[k]!=v for k,v in j.items()):
            raise ValueError('request')
        dt=datetime.fromisoformat(r['started'])
        if dt.isoformat()!=r['started'] or dt.tzinfo!=timezone.utc:
            raise ValueError('date')
        for k,v in r.items():
            if k.endswith('sha256') and v is not None and not re.fullmatch('[0-9a-f]{64}',v):
                raise ValueError('digest')
        for k in ('chars','elapsed_ms','prompt_tokens','completion_tokens','http'):
            if r[k] is not None and token_count(r[k]) is None:
                raise ValueError('number')
        if r['state'] not in ('ok','length','unscored','transport','http','api','invalid') or r['finish'] not in (None,'length','stop','other') or r['echo'] not in (*MODELS,None,'other'):
            raise ValueError('category')
        if r['state']=='ok':
            if not (r['http']==200 and r['echo']==j['model'] and r['finish']=='stop' and
                    r['response_sha256'] and r['final_sha256'] and type(r['passed']) is bool
                    and r['chars']>0 and len(r['prefix'])==128):
                raise ValueError('score')
            for i,v in enumerate(r['prefix']):
                if type(v)!=int or not 0<=v<=2**60 or (v==0)!=(i>=r['chars']):
                    raise ValueError('feature')
        elif any(r[k] is not None for k in ('passed','prefix','chars','final_sha256')):
            raise ValueError('unexpected score')
        if not good(r) and j['seq']<=len(lines)-2:
            raise ValueError('unexpected continuation')
        records.append(r)
    if not partial and (len(lines)!=len(jobs) or not all(map(good,records))):
        raise ValueError('partial')
    return records


if __name__=='__main__':
    ap=argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument('--mode',choices=['offline','live'],required=True)
    ap.add_argument('--provider',choices=TARGETS,required=True)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--verify',action='store_true')
    a=ap.parse_args()
    if a.verify:
        validate(a.out/('met-'+a.provider+'.jsonl'),a.mode,a.provider,os.getenv('OUTCOME')=='failure')
    else:
        sys.exit(collect(a.mode,a.provider,a.out))
