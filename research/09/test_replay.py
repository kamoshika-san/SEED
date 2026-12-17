import hashlib
import json
from pathlib import Path
import unittest

from replay import attach_meter, safe_python, score


class ReplayTests(unittest.TestCase):
    def test_blocks_nonfixture_code(self):
        for source in ('def answer(x): return x.__class__',
                       'def answer(x):\n import sys\n return x',
                       'def answer(x): return open(x)'):
            with self.assertRaises(ValueError):
                safe_python(source,{},['x'],True)

    def test_supported_code_satisfies_all_checks(self):
        good='{"use":["heaviest","cost","steps"]}'
        self.assertEqual(score('freight','seed',good),('pass','use',80,80,True))
        bad=json.dumps({'code':'def answer(w,d,p): return cost(steps(w),p)'})
        self.assertEqual(score('freight','python',bad),('invalid','code',0,80,False))

    def test_meter_must_cover_every_attempt(self):
        source=b'a synthetic example'
        trial=[dict(task='t',arm=a,repeat=1,answers=['{}']) for a in ('seed','python')]
        report=dict(totals={a:dict(passed=1,regressions=0) for a in ('python','seed')})
        data=dict(submissions_sha256=hashlib.sha256(source).hexdigest(),
                  model_snapshot='fictional-fixed-test-model',max_output_tokens_per_call=20,
                  trials=[dict(task='t',arm=a,repeat=1,calls=[
                         dict(input_tokens=90 if a=='python' else 70,output_tokens=10)])
                          for a in ('seed','python')])
        self.assertEqual(attach_meter(report,trial,source,data)['formal_gate'],'met')
        data['trials'][0]['calls'][0]['input_tokens']=71
        self.assertEqual(attach_meter(report,trial,source,data)['formal_gate'],'not_met')
        data['trials'].pop()
        with self.assertRaises(ValueError):
            attach_meter(report,trial,source,data)
        with self.assertRaises(ValueError):
            attach_meter(report,trial,source+b'wrong',data)


if __name__=='__main__':
    unittest.main()
