"""Fixed, non-streaming four-arm experiment. No full outputs or free-text errors."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time

from behavior_cases import cases
from fingerprint import TARGETS, error_class, post, strict_object
from probe import encode, sha, MAX_BYTES, token_count

BASE = Path(__file__).resolve().parent / 'benchmark'
PARAMS = dict(max_tokens=2048, stream=False, temperature=1, top_p=0.95, reasoning_effort='max')
MODELS = ['MiniMax-M4','MiniMax-M3']
STAGES = ('pilot','extension')
# Missing, truncated, or ambiguous answers remain visible. Never send a follow-up.
def items(stage):
    data = json.loads((BASE/'questions.json').read_bytes(), object_pairs_hook=strict_object)
    prefs = cases()
    if len(data)!=32 or len(prefs)!=16 or stage not in STAGES:
        raise ValueError('bad dataset')
    group = data[:8] + prefs[:8] if stage=='pilot' else data[8:] + prefs[8:]
    return sorted(group, key=lambda x: sha(('bench-v1/'+x['id']).encode()))


def plan(stage):
    result = []
    for i, q in enumerate(items(stage)):
        if not (0 < len(q['prompt'].encode()) <= 1300):
            raise ValueError('prompt size')
        for m in (MODELS if i%2==0 else MODELS[::-1]):
            body = dict(PARAMS,model=m,messages=[dict(role='user',content=q['prompt'])])
            result.append(dict(seq=len(result)+1, item=q['id'], body=body, request_sha256=sha(encode(body))))
    return result


def manifest(stage):
    return encode(dict(stage=stage,requests=plan(stage)))+b'\n'


def parse(text, letters):
    # A provider may put one <think> block at the very start of content.
    if not isinstance(text,str):
        return None
    clean = re.sub(r'\A\s*<think>.*?</think>', '', text, count=1, flags=re.S).strip()
    m = re.fullmatch(r'(?:\*\*([A-J])\*\*|([A-J]))[.。]?',clean)
    if not m:
        return None
    choice = m[1] or m[2]
    return choice if choice in letters else None


def sample(req,provider,mode,key):
    body = encode(req['body'])
    if sha(body)!=req['request_sha256']:
        raise ValueError('digest')
    row = dict(seq=req['seq'],item=req['item'],model=req['body']['model'],provider=provider,mode=mode,
               started=datetime.now(timezone.utc).isoformat(),request_sha256=sha(body),
               http=None,state='transport',answer=None,finish=None,response_sha256=None,
               content_sha256=None,header_id_sha256=None,id_sha256=None,echo=None,
               prompt_tokens=None,completion_tokens=None)
    start = time.monotonic()
    try:
        if mode=='offline':
            fake = dict(model=row['model'],choices=[dict(finish_reason='stop',message=dict(content='B'))],
                        usage=dict(prompt_tokens=100,completion_tokens=40))
            code,data,rid = 200,encode(fake),None
        elif mode=='live' and key:
            code,data,rid = post(provider,body,key,timeout=300)
        else:
            raise ValueError('bad mode')
        row.update(http=code,header_id_sha256=rid,state='invalid')
        if len(data)>MAX_BYTES:
            return row
        row['response_sha256']=sha(data)
        if code!=200:
            row['state']='http'
            return row
        obj=json.loads(data,object_pairs_hook=strict_object)
        if error_class(obj):
            row['state']='api'
            return row
        out=obj['choices'][0]
        msg=out['message'].get('content')
        usage=obj.get('usage') or {}
        for field in ('prompt_tokens','completion_tokens'):
            row[field]=token_count(usage.get(field))
        if isinstance(obj.get('id'),str):
            row['id_sha256']=sha(obj['id'].encode())
        if isinstance(msg,str):
            row['content_sha256']=sha(msg.encode())
        finish=out.get('finish_reason')
        row['finish']=finish if finish in ('stop','length') else 'other'
        row['echo']=obj.get('model') if obj.get('model') in MODELS else 'other'
        if row['echo']!=row['model'] or row['finish']=='other':
            return row
        row['state']='unscored'
        if finish=='stop' and len(obj['choices'])==1 and not out['message'].get('tool_calls'):
            row['answer']=parse(msg,'ABCDEFGH' if req['item'].startswith('F') else 'ABCDEFGHIJ')
            if row['answer']:
                row['state']='answer'
    except Exception:
        pass
    finally:
        row['elapsed_ms']=int((time.monotonic()-start)*1000)
    return row


def safe_to_continue(r):
    return (r['state'] in ('unscored','answer') and r['http']==200
            and r['echo']==r['model'] and r['finish'] in ('length','stop')
            and r['prompt_tokens'] is not None and r['prompt_tokens']<=2048
            and r['completion_tokens'] is not None and r['completion_tokens']<=2048)


def collect(mode,provider,stage,dest):
    key = os.environ.get(TARGETS[provider][2]) if mode=='live' else None
    if mode=='live' and (not key or os.getenv('GITHUB_RUN_ATTEMPT')!='1' or
                         os.getenv('GITHUB_REF')!='refs/heads/main' or os.getenv('GITHUB_ACTIONS')!='true' or
                         stage!='extension' or os.getenv('GITHUB_RUN_NUMBER')!='3'):
        raise ValueError('requires approved initial run')
    if manifest(stage)!=(BASE/(stage+'.json')).read_bytes():
        raise ValueError('plan changed')
    dest.mkdir()
    with (dest/('bench-'+provider+'.jsonl')).open('xb') as fp:
        for req in plan(stage):
            r=sample(req,provider,mode,key)
            fp.write(encode(r)+b'\n')
            fp.flush()
            if not safe_to_continue(r):
                return 1
    return 0


def validate(path,mode,provider,stage,partial=False):
    raw=path.read_bytes()
    lines=raw.splitlines(keepends=True)
    reqs=plan(stage)
    if not lines or len(lines)>len(reqs) or manifest(stage)!=(BASE/(stage+'.json')).read_bytes():
        raise ValueError('wrong count or manifest')
    records=[]
    for req,line in zip(reqs,lines):
        r=json.loads(line,object_pairs_hook=strict_object)
        template=sample(req,provider,'offline',None)
        if set(r)!=set(template) or encode(r)+b'\n'!=line:
            raise ValueError('invalid structure')
        for k in ('seq','item','model','provider','request_sha256'):
            if r[k]!=template[k] or type(r[k])!=type(template[k]):
                raise ValueError('wrong sample')
        for k,v in r.items():
            if k.endswith('_sha256') and v is not None and not re.fullmatch('[0-9a-f]{64}',v):
                raise ValueError('bad digest')
        dt=datetime.fromisoformat(r['started'])
        if dt.tzinfo!=timezone.utc or dt.isoformat()!=r['started'] or r['mode']!=mode:
            raise ValueError('wrong timestamp or mode')
        for k in ('prompt_tokens','completion_tokens','elapsed_ms','http'):
            if r[k] is not None and token_count(r[k]) is None:
                raise ValueError('invalid number')
        if r['state'] not in ('answer','transport','invalid','http','api','unscored') or r['finish'] not in (None,'stop','other','length') or r['echo'] not in [None,'other']+MODELS:
            raise ValueError('unknown classification')
        if (r['state']=='answer')!=(r['answer'] is not None):
            raise ValueError('answer state')
        if r['answer'] is not None:
            allowed='ABCDEFGH' if r['item'].startswith('F') else 'ABCDEFGHIJ'
            if r['answer'] not in list(allowed) or r['finish']!='stop' or r['http']!=200 or not r['response_sha256'] or not r['content_sha256']:
                raise ValueError('answer')
        if not safe_to_continue(r) and len(records)+1<len(lines):
            raise ValueError('unexpected continuation')
        records.append(r)
    if not partial and (len(records)!=len(reqs) or not all(map(safe_to_continue,records))):
        raise ValueError("partial run")
    return records


if __name__=='__main__':
    ap=argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument('--mode',choices=('offline','live'),required=True)
    ap.add_argument('--stage',choices=STAGES,required=True)
    ap.add_argument('--provider',choices=TARGETS,required=True)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--verify',action='store_true')
    args=ap.parse_args()
    if args.verify:
        validate(args.out/('bench-'+args.provider+'.jsonl'),args.mode,args.provider,args.stage,os.getenv("OUTCOME")=="failure")
    else:
        sys.exit(collect(args.mode,args.provider,args.stage,args.out))
