import json
import unittest
from copy import deepcopy
from pathlib import Path
from library import Library,build,snapshot
from local_first import resolve
from points_contract import remember_failure
from workflow import develop


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.job = json.loads(Path('examples/points-job.json').read_text())
        self.add('triple','3*x')

    def add(self,name,expr):
        self.lib.save(name,snapshot(build(f'def {name}(x): return {expr}'),name))

    def test_first_probe_and_approval(self):
        old = dict(self.job)
        old.pop('contract')
        plan = develop(self.lib,old)['plan']
        result = develop(self.lib,self.job,plan)
        self.assertEqual(result['counterexample'],dict(args=[31],actual=93,expected=90))
        self.assertEqual(result['trace'][-1]['runs'],1)
        self.assertNotIn('plan',result)
        self.assertFalse(self.lib.history('reward'))
        self.assertIsNone(resolve(self.lib,self.job)[1])
        self.assertEqual(develop(self.lib,self.job)['status'],'rejected')

    def test_learn_and_register(self):
        original = deepcopy(self.job)
        remember_failure(self.lib,self.job)
        result = develop(self.lib,self.job)
        self.assertEqual(self.job,original)
        self.assertEqual(result['trace'][0]['stage'],'memory')
        self.assertEqual(result['trace'][-1]['mode'],'template')
        for backend in ('seed','python'):
            report,fn = resolve(self.lib,self.job,backend=backend)
            self.assertEqual([fn(x) for x in range(61)],[3*min(x,30) for x in range(61)])
        with self.assertRaises(ValueError):
            remember_failure(self.lib,self.job)
        self.assertEqual(develop(self.lib,self.job,result['plan'])['status'],'registered')

    def test_scope(self):
        remember_failure(self.lib,self.job)
        for changes in (dict(name='other'),dict(boundary=[[0,61]]),
                        dict(contract='award 3 points per visit up to a total cap of 93.')):
            result = develop(self.lib,dict(self.job,**changes))
            self.assertEqual(result['status'],'rejected')
            self.assertNotEqual(result['trace'][0]['stage'],'memory')
        self.assertEqual(result['counterexample']['args'],[32])

    def test_replay_never_moves_checks(self):
        remember_failure(self.lib,self.job)
        self.job['checks'].append([[31],90])
        result = develop(self.lib,self.job)
        self.assertEqual(result['trace'][-1]['stage'],'check')
        self.assertEqual(result['status'],'rejected')

    def test_bad_spec(self):
        for text in (None,'maximum 90','award 0 points per visit up to a total cap of 90.',
                     self.job['contract']+' bonus',self.job['contract'].replace('90','50')):
            with self.assertRaises(ValueError):
                develop(self.lib,dict(self.job,contract=text))
        with self.assertRaises(ValueError):
            develop(self.lib,dict(self.job,boundary=[[-1,60]]))

    def test_nondivisible(self):
        r = develop(self.lib,dict(self.job,contract='award 3 points per visit up to a total cap of 95.'))
        self.assertEqual(r['counterexample'],dict(args=[32],actual=96,expected=95))

    def test_unrelated_hole(self):
        self.add('off','min(90,3*x)+x//42-x//43')
        r = develop(self.lib,dict(self.job,use=['off']))
        self.assertEqual(r['counterexample']['args'],[42])

    def test_exhaustion(self):
        self.add('other','min(3*x,90)')
        j = dict(self.job,use=['other'],boundary=[[0,300]])
        r = develop(self.lib,j)
        self.assertEqual(r['status'],'incomplete')
        self.assertNotIn('plan',r)
        self.assertEqual(r['trace'][-1]['runs'],256)

    def test_generated_plan_binds_rule(self):
        j = dict(self.job,use=[])
        r = develop(self.lib,j)
        self.assertEqual(r['status'],'candidate')
        self.add('canonical','min(90,x*3)')
        old = dict(self.job,use=['canonical'])
        old.pop('contract')
        self.assertEqual(develop(self.lib,old,r['plan'])['status'],'approval_mismatch')

    def test_zero_cap(self):
        j = dict(self.job,contract='来店1回につき5ポイント付与。ただし最大0ポイント。',
                 examples=[[[0],0]],checks=[[[1],0]],use=[])
        self.assertEqual(resolve(self.lib,j)[1](60),0)
