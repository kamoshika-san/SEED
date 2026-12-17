"""Synthetic accounting fixtures only. No model results."""
import unittest
from score import ARMS, STAGES, REPEATS, score


class Accounting(unittest.TestCase):
    def setUp(self):
        self.log = dict(snapshot='test-only',meter='usage',budget=200,rows=[
            dict(arm=a,repeat=r,stage=s,passed=s!='setup',autonomous=s!='setup',
                 input=40,output=40 if a=='seed' else 60,minutes=0,interventions=0,
                 regressions=0,false_accepts=0)
            for a in ARMS for r in range(1,REPEATS+1) for s in STAGES])

    def test_threshold_and_setup(self):
        self.assertEqual(score(self.log)['decision'],'replicate')
        self.log['rows'][-len(STAGES)]['input']+=1
        self.assertEqual(score(self.log)['decision'],'review_cost')

    def test_proxy(self):
        self.log['meter']='body'
        self.assertEqual(score(self.log)['decision'],'pending')

    def test_failure_included(self):
        self.log['rows'][-1].update(passed=False,autonomous=False,regressions=1)
        result = score(self.log)
        self.assertEqual(result['decision'],'review_quality')
        self.assertEqual(result['arms']['seed']['tokens'],1440)

    def test_missing_and_duplicate(self):
        self.log['rows'].pop()
        with self.assertRaises(ValueError):
            score(self.log)
        self.log['rows'].append(self.log['rows'][0])
        with self.assertRaises(ValueError):
            score(self.log)

    def test_human_time(self):
        self.log['rows'][-len(STAGES)]['minutes']=1
        self.assertEqual(score(self.log)['decision'],'review_intervention')

    def test_invalid(self):
        for change in [dict(input=-1),dict(output=201),dict(interventions=1),dict(false_accepts=1)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                score(dict(self.log,rows=self.log['rows'][:-1]+[dict(self.log['rows'][-1],**change)]))


if __name__=='__main__':
    unittest.main()
