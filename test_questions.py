import unittest
from unittest.mock import patch
from library import Library,build,snapshot
from local_first import resolve
from workflow import develop,brief
from questions import rank


class Questions(unittest.TestCase):
    def setUp(self):
        self.lib=Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.job=dict(schema='seed-job-1',name='choice',boundary=[[0,10]],
                      examples=[[[0],False],[[8],True]],checks=[[[10],True]],
                      question_policy='information')

    def add(self,name,expr):
        self.lib.save(name,snapshot(build('def f(x): return '+expr),'f'))

    def thresholds(self):
        for n in range(1,9):
            self.add('t'+str(n),'x>='+str(n))

    def test_legacy(self):
        self.thresholds()
        self.job.pop('question_policy')
        self.assertEqual(develop(self.lib,self.job)['question']['args'],[1])

    def test_partition(self):
        self.thresholds()
        report=develop(self.lib,self.job,approval='sha256:'+'0'*64)
        self.assertEqual(report['question']['args'],[4])
        self.assertEqual(report['question']['worst_remaining'],4)
        self.assertEqual(report['question']['bits'],1)
        self.assertEqual(report['trace'][-1]['runs'],8)
        self.assertNotIn('plan',report)
        self.assertFalse(self.lib.history('choice'))

    def test_alias(self):
        self.thresholds()
        self.add('also','x>=1')
        self.assertEqual(develop(self.lib,self.job)['trace'][-1]['candidates'],8)

    def test_check_not_asked(self):
        self.thresholds()
        self.job['checks']=[[[4],True]]
        r=develop(self.lib,self.job)
        self.assertEqual(r['trace'][-1]['candidates'],8)
        self.assertNotIn(r['question']['args'],[[0],[4],[8]])

    def test_real_ranking(self):
        for i in (1,2,3,4):
            self.add(f'a{i}',f'x>={i}')
        self.assertEqual(develop(self.lib,self.job)['question']['args'],[2])

    def test_multiway(self):
        for i in (1,2,3):
            self.add(f'a{i}',f'x*(x-8)*(x-10)*{i}')
        r=develop(self.lib,dict(self.job,examples=[[[0],0],[[8],0]],checks=[[[10],0]]))
        self.assertEqual(len(r['question']['outputs']),3)
        self.assertAlmostEqual(r['question']['bits'],1.584963,places=6)

    def test_nested_outputs(self):
        self.assertEqual(rank([[1],[True],[1],[True]]),(1,-2,-8))

    def test_incomplete(self):
        self.thresholds()
        with patch('questions.MAX_RUNS',7):
            r=develop(self.lib,self.job)
            self.assertEqual(r['status'],'incomplete')
            self.assertNotIn('plan',r)

    def test_tie(self):
        self.add('a','x>=3')
        self.add('b','x>2')
        r=brief(develop(self.lib,self.job))
        self.assertEqual(r['status'],'ambiguous')
        self.assertEqual(len(r['choices']),2)

    def test_stops(self):
        self.thresholds()
        r,fn=resolve(self.lib,self.job,fallback=self.fail)
        self.assertIsNone(fn)
        self.assertEqual(r['status'],'need_example')

    def test_validation(self):
        with self.assertRaises(ValueError):
            develop(self.lib,dict(self.job,question_policy='unknown'))
        del self.job['boundary']
        with self.assertRaises(ValueError):
            develop(self.lib,self.job)

    def test_exception_does_not_vote(self):
        self.add('a','x>=4')
        self.add('b','(x>=4)+(1//(x-4))*0>0')
        r=develop(self.lib,self.job)
        self.assertEqual(r['status'],'incomplete')
        self.assertNotIn('plan',r)
