import json
import unittest
from pathlib import Path
from unittest.mock import patch
from library import Library, build, snapshot
from workflow import develop, brief
from local_first import resolve


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.job = json.loads(Path('examples/days-job.json').read_text())
        self.add('def days(h): return h//24')

    def add(self, src):
        g = build(src)
        for n in g:
            self.lib.save(n,snapshot(g,n))

    def test_guard_blocks_even_with_old_approval(self):
        legacy = dict(self.job)
        del legacy['boundary']
        plan = develop(self.lib,legacy)['plan']
        captured = []
        r = develop(self.lib,self.job,plan,capture=captured)
        self.assertEqual(r['status'],'need_example')
        self.assertEqual(brief(r)['question']['args'],[25])
        self.assertEqual(r['question']['outputs'],[1,2])
        self.assertNotIn('plan',r)
        self.assertFalse(captured)
        self.assertFalse(self.lib.history('billing_days'))

    def test_answer_floor(self):
        self.job['examples'].append([[25],1])
        r = develop(self.lib,self.job)
        self.assertEqual(r['status'],'candidate')
        self.assertEqual(develop(self.lib,self.job,r['plan'])['status'],'registered')

    def test_answer_ceil(self):
        self.job['examples'].append([[25],2])
        self.assertEqual(develop(self.lib,self.job)['status'],'need_implementation')
        self.add('def up(h): return (h+23)//24')
        self.job['use'].append('up')
        self.assertEqual(develop(self.lib,self.job)['candidate'],self.lib.resolve('up'))

    def test_real_tie(self):
        self.add('def up(h): return (h+23)//24')
        self.job['use'].append('up')
        q = develop(self.lib,self.job)['question']
        self.assertEqual(q,dict(args=[25],outputs=[1,2],kind='library'))

    def test_indistinguishable_tie(self):
        self.add('def also(h): return (h+0)//24')
        self.job['use'].append('also')
        r = brief(develop(self.lib,self.job))
        self.assertEqual(r['status'],'ambiguous')
        self.assertEqual(len(r['choices']),2)

    def test_nested_call(self):
        self.add('def div(x): return x//24\ndef amount(x): return div(x)*2')
        j=dict(self.job,use=['amount'],examples=[[[24],2]],checks=[[[48],4]])
        self.assertEqual(develop(self.lib,j)['question']['outputs'],[2,4])

    def test_threshold(self):
        self.add('def discount(x):\n if x>=5: return 1\n return 0')
        j=dict(self.job,use=['discount'],examples=[[[1],0]],checks=[[[10],1]])
        self.assertEqual(develop(self.lib,j)['question']['args'],[5])

    def test_inputs(self):
        for bad in (None,True,[],[[True,120]],[[0,95]],[[120,0]],[[0,120,5]]):
            with self.assertRaises(ValueError):
                develop(self.lib,dict(self.job,boundary=bad))

    def test_budget(self):
        with patch('boundary.MAX_RUNS',1):
            r=develop(self.lib,self.job)
            self.assertEqual(r['status'],'incomplete')
            self.assertNotIn('plan',r)

    def test_both_backends(self):
        for backend in ('python','seed'):
            r,fn=resolve(self.lib,self.job,backend=backend,fallback=self.fail)
            self.assertIsNone(fn)
            self.assertEqual(r['status'],'need_example')
            self.assertEqual(r['requests'],0)

    def test_variable_divisor(self):
        self.add('def ceildiv(n,d): return (n+d-1)//d')
        j=dict(self.job,use=['ceildiv'],examples=[[[0,1],0]],checks=[[[10,5],2]],
               boundary=[[0,10],[1,5]])
        r=develop(self.lib,j)
        self.assertEqual(r['status'],'need_example')
        self.assertGreaterEqual(r['question']['args'][1],1)

    def test_bound_to_plan(self):
        self.job['examples'].append([[25],1])
        r=develop(self.lib,self.job)
        j=dict(self.job,boundary=[[0,121]])
        self.assertEqual(develop(self.lib,j,r['plan'])['status'],'approval_mismatch')

    def test_checks_are_not_proposed(self):
        self.job['checks'].append([[25],1])
        self.assertEqual(develop(self.lib,self.job)['status'],'candidate')

    def test_missing_policy_is_not_inferred(self):
        # A capped billing policy outside the examples is not modeled by rounding.
        j=dict(self.job,examples=[[[24],1],[[25],1]],checks=[[[48],2]])
        report,fn=resolve(self.lib,j)
        self.assertEqual(report['status'],'candidate')
        self.assertNotEqual(fn(72),min(2,72//24))
