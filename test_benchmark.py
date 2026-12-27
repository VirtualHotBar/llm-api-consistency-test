import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
import benchmark_run as b
import benchmark_score as score

class Bench(unittest.TestCase):
    def test_plans(self):
        ids=set()
        for s,n in zip(b.STAGES,[32,64]):
            plan=b.plan(s)
            self.assertEqual(len(plan),n)
            self.assertEqual(b.manifest(s),(b.BASE/(s+'.json')).read_bytes())
            for i in range(0,n,2):
                a,c=[q['body'].copy() for q in plan[i:i+2]]
                self.assertEqual({a.pop('model'),c.pop('model')},set(b.MODELS))
                self.assertEqual(a,c)
                self.assertEqual(a['max_tokens'],2048)
                self.assertEqual(a['reasoning_effort'],'max')
                self.assertNotIn(plan[i]['item'],ids)
                ids.add(plan[i]['item'])
        self.assertEqual(len(ids),48)

    def test_extract(self):
        for t in ('B',' **B**.','<think>A</think>\nB'):
            self.assertEqual(b.parse(t,'ABC'),'B')
        for t in ('B or C','<think>B',None,'','The answer is A','J','ABC'):
            self.assertIsNone(b.parse(t,'ABC'))

    def test_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            dirs=[]
            for stage in b.STAGES:
                d=Path(tmp)/stage
                dirs.append(d)
                d.mkdir()
                for provider in b.TARGETS:
                    out=d/provider
                    self.assertEqual(b.collect('offline',provider,stage,out),0)
                    file=next(out.iterdir())
                    file.rename(d/file.name)
            self.assertIn('原厂双有效 32 题，其中选择不同 0 题',score.analyze(dirs,'offline'))
            self.assertIn('原厂双有效 24 题',score.analyze(dirs[1:],'offline',True))
            with self.assertRaises(ValueError):
                score.analyze(dirs,'offline',True)
            with self.assertRaises(ValueError):
                score.analyze(dirs,'live')
            f=d/file.name
            f.write_bytes(f.read_bytes().splitlines(keepends=True)[0])
            with self.assertRaises(ValueError):
                b.validate(f,'offline',provider,stage)

    def test_invalid(self):
        q=b.plan('pilot')[0]
        for http,obj in [(400,{}),(200,{'error':{'message':'sensitive'}}),(200,dict(model='wrong',choices=[dict(finish_reason='stop',message=dict(content='A'))]))]:
            with patch.object(b,'post',return_value=(http,b.encode(obj),None)) as mock:
                row=b.sample(q,'minimax','live','dummy')
                self.assertEqual(mock.call_count,1)
                self.assertFalse(b.safe_to_continue(row))
                self.assertIsNone(row['answer'])
                self.assertNotIn('sensitive',str(row))

    def test_guards(self):
        with patch.dict(b.os.environ,{'GITHUB_REF':'refs/heads/main','GITHUB_ACTIONS':'true','GITHUB_RUN_ATTEMPT':'1','GITHUB_RUN_NUMBER':'3','MINIMAX_API_KEY':'dummy'}),patch.object(b,'post') as mock:
            with self.assertRaises(ValueError):
                b.collect('live','minimax','pilot',None)
            mock.assert_not_called()

    def test_direction(self):
        self.assertEqual(score.votes('ABCA'),('-','4'))
        self.assertEqual(score.votes('ABBA'),('3','4'))
        self.assertIsNone(score.votes('AAAA'))
        self.assertIsNone(score.votes(['A','B',None,'A']))
