import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

import met_run as m
from met_score import report


class TestMET(unittest.TestCase):
    def test_bodies(self):
        jobs=m.plan()
        self.assertEqual(len(jobs),12*m.REPS)
        self.assertEqual(len(jobs),120)
        self.assertEqual(len({r['request_sha256'] for r in jobs}),12)
        self.assertEqual(m.encode(jobs)+b'\n',(m.BASE/'met_plan.json').read_bytes())
        for i in range(0,len(jobs),2):
            a,b=jobs[i:i+2]
            self.assertEqual(a['item'],b['item'])
            self.assertEqual({a['model'],b['model']},set(m.MODELS))
        self.assertLessEqual(len(jobs)*2*(2048*5+m.PARAMS["max_tokens"]*20)/1e6,12)

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(m,'post') as post:
                for p in m.TARGETS:
                    self.assertEqual(m.collect('offline',p,root/p),0)
                    f=next((root/p).iterdir())
                    f.rename(root/f.name)
                post.assert_not_called()
            out=report(root,'offline')
            self.assertEqual(out['hamming']['n_questions'],6)
            self.assertTrue(all(r['p_raw']==1 for r in out['hamming']['comparisons'].values()))
            f=root/'met-minimax.jsonl'
            with self.assertRaises(ValueError):
                m.validate(f,'live','minimax')
            lines=f.read_bytes().splitlines(keepends=True)
            for bad in (lines[:1],lines[:-2],lines[::-1], [lines[0].replace(b'"http":200', b'"extra":1,"http":200')]+lines[1:]):
                f.write_bytes(b''.join(bad))
                with self.assertRaises(ValueError):
                    m.validate(f,'offline','minimax')

    def test_isolate(self):
        job=m.plan()[0];q=next(q for q in m.questions() if str(q['key'])==job['item'])
        for body in ('<think>private</think>Hello!','Hello!'):
            a=m.text_fields(q,body)
            self.assertEqual(a['chars'],6)
            self.assertEqual(a['prefix'][6:],[0]*122)
            self.assertEqual(a['final_sha256'],m.sha(b'Hello!'))
        for value in (None,'','<think>no end'):
            with self.assertRaises(ValueError):
                m.text_fields(q,value)
        with patch.object(m,'post',return_value=(400,b'private',None)) as send:
            r=m.sample(job,q,'minimax','live','dummy')
            self.assertNotIn('private',str(r))
            self.assertEqual(send.call_count,1)
            self.assertFalse(m.good(r))

    def test_guard(self):
        with patch.dict(m.os.environ,{},clear=True),patch.object(m,'post') as send:
            with self.assertRaises(ValueError):
                m.collect('live','sophnet',None)
            send.assert_not_called()
