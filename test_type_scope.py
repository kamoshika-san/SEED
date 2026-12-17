import json
from itertools import product
from random import Random
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from discovery import find
from library import Library, snapshot
from seed import build, run
from type_scope import ScopeLimit, checked_catalog, plan_scope
from workflow import develop


class MixedScopeTests(unittest.TestCase):
    def setUp(self):
        self.lib=Library(':memory:')
        self.addCleanup(self.lib.db.close)

    def add(self,source):
        g=build(source)
        for n in g:
            self.lib.save(n,snapshot(g,n))

    def test_type_mismatch_is_not_runtime_fault(self):
        self.add('def inc(x): return x+1\ndef head(xs): return xs[0]')
        examples=[[[1],2],[[3],4]]
        out=find(self.lib,examples)
        self.assertTrue(out['complete'])
        self.assertEqual(out['stats']['skipped_domain'],1)
        result=develop(self.lib,dict(schema='seed-job-1', name='answer',
                                     examples=examples,checks=[[[7],8]]))
        self.assertEqual(result['status'],'candidate')
        self.assertEqual(result['candidate'],self.lib.resolve('inc'))

    def test_real_failure_on_supported_type_is_not_suppressed(self):
        self.add('def head(xs): return xs[0]\ndef fallback(xs): return 0')
        out=find(self.lib,[[[[]],0]])
        self.assertFalse(out['complete'])
        self.assertEqual(out['stats']['skipped_domain'],0)
        self.assertEqual(out['errors'][0]['error'],'IndexError')
        r=develop(self.lib,dict(schema='seed-job-1',name='answer',
                                examples=[[[[]],0]],checks=[[[[0]],0]]))
        self.assertEqual(r['status'],'incomplete')
        self.assertFalse(self.lib.history('answer'))

    def test_unknown_shape_not_suppressed(self):
        self.add('def broken(x):\n ys=x\n return ys[0]\ndef good(x): return x+1')
        out=find(self.lib,[[[1],2]])
        self.assertFalse(out['complete'])
        self.assertEqual(out['errors'][0]['error'],'TypeError')

    def job(self):
        self.add(Path('materials.seed').read_text())
        self.add('def wrong(x): return x+20')
        return dict(schema='seed-job-1',name='answer',
                    examples=json.loads(Path('materials.json').read_text()),
                    checks=json.loads(Path('check_materials.json').read_text()),
                    types=dict(inputs=['N','S','Unit'],output='Gross',functions={
                        'bags@1':[['N','S'],'Packs'],'cost@1':[['Packs','Unit'],'Net'],
                        'tax@1':[['Net'],'Gross'],'wrong@1':[['Minute'],'Minute']}))

    def test_typed_synthesis_checks_and_approval(self):
        spec=self.job()
        plan=develop(self.lib,spec)
        self.assertEqual(plan['status'],'candidate')
        self.assertEqual(plan['trace'][-2]['candidates'][0]['expression'],
                         'tax@1(cost@1(bags@1(p0,p1),p2))')
        self.assertEqual(plan['trace'][-2]['tried'],1)
        self.assertFalse(self.lib.history('answer'))
        tweaked=json.loads(json.dumps(spec))
        tweaked['types']['functions']['wrong@1'][1]='Hour'
        self.assertEqual(develop(self.lib,tweaked,plan['plan'])['status'],'approval_mismatch')
        saved=develop(self.lib,spec,plan['plan'])
        self.assertEqual(saved['status'],'registered')
        self.assertEqual(run(self.lib.get('answer')['graph'],'f0',[46,9,145]),
                         dict(ok=True,value=957))

    def test_unpinned_and_missing_catalog_refs(self):
        spec=self.job()
        with self.assertRaises(ValueError):
            develop(self.lib,dict(spec,use=['bags']))
        spec['types']['functions']['missing@1']=[['N'],'Packs']
        with self.assertRaises(ValueError):
            develop(self.lib,spec)
        with self.assertRaises(ValueError):
            develop(self.lib,dict(spec,types=None))

    def test_reachable_constants_and_limit(self):
        t=checked_catalog(dict(inputs=['N'], output='R', functions={
            'one@1':[[],'Offset'],'inc@1':[['N','Offset'],'R'],
            'none@1':[['Unused'],'R']}),1)
        self.assertEqual(set(plan_scope(t,1)[0]),set())
        self.assertEqual(set(plan_scope(t,2)[0]),{'one@1','inc@1'})
        with self.assertRaises(ScopeLimit):
            plan_scope(t,depth=2,limit=1)

    def test_type_scope_matches_brute_force_small_catalogs(self):
        rng=Random(401)
        kinds=('A','B','C')
        for _ in range(24):
            fns={str(i):(tuple(rng.choices(kinds,k=rng.randrange(3))),rng.choice(kinds))
                 for i in range(5)}
            inputs=('A','B')
            target=rng.choice(kinds)
            def trees(kind,cost):
                if cost==0:
                    return [frozenset()] if kind in inputs else []
                out=[]
                for ref,(args,result) in fns.items():
                    if result!=kind:
                        continue
                    for counts in product(range(cost),repeat=len(args)):
                        if sum(counts)!=cost-1:
                            continue
                        for children in product(*(trees(t,n) for t,n in zip(args,counts))):
                            out.append(frozenset({ref}).union(*children))
                return out
            expected=set().union(*(tree for cost in (1,2,3) for tree in trees(target,cost)))
            self.assertEqual(set(plan_scope((inputs,target,fns),3)[0]),expected)

    def test_direct_reuse_not_blocked_by_unused_planning(self):
        self.add('def inc(x): return x+1')
        job=dict(schema='seed-job-1', name='answer',
                 examples=[[[1],2]],checks=[[[4],5]],
                 types=dict(inputs=['N'],output='R',functions={'inc@1':[['N'],'R']}))
        self.assertEqual([e['stage'] for e in develop(self.lib,job)['trace']],
                         ['types','find','check'])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            db=Path(directory)/'example.db'
            for name in ('bags','cost','tax'):
                subprocess.run([sys.executable,'library.py','--db',str(db),
                                'add','materials.seed',name],capture_output=True,check=True)
            output=subprocess.check_output([sys.executable,'workflow.py',
                                            'examples/typed-materials-job.json','--db',str(db)])
            self.assertEqual(json.loads(output)['status'],'candidate')
