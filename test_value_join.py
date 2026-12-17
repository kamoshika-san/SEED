import json
from random import Random
import unittest

from library import Library, snapshot
from seed import build, run
from value_join import inverse_floor_add
from workflow import develop


class ValueJoinTests(unittest.TestCase):
    def setUp(self):
        self.lib=Library(':memory:')
        self.addCleanup(self.lib.db.close)

    def install(self,source):
        g=build(source)
        for n in g:
            self.lib.save(n,snapshot(g,n))

    def job(self,options=None,rates=None):
        funcs={'head@1':[['A','B'],'X'],'middle@1':[['X','U'],'Y'],'tail@1':[['Y'],'Z']}
        funcs.update(options or {})
        cases=rates or [[[2,7,11],123],[[3,9,7],105],[[4,4,0],0],[[0,0,5],0]]
        return dict(schema='seed-job-1',name='answer',value_join=True,
                    types=dict(inputs=['A','B','U'],output='Z',functions=funcs),
                    examples=cases,checks=[[[10,20,3],112],[[20,10,-3],-113]])

    def example(self):
        self.install('def head(a,b): return a+b\ndef middle(x,u): return x*u\n'
                     'def tail(y): return y+y//4')

    def test_inverse_round_trip_and_holes(self):
        for d in range(1,16):
            for offset in (-9,0,11):
                for x in range(-120,121):
                    self.assertEqual(inverse_floor_add(x+x//d+offset,d,offset),x)
                for q in range(-8,9):
                    self.assertIsNone(inverse_floor_add(q*(d+1)+d+offset,d,offset))

    def test_exact_join_is_not_name_specific_and_accepts_signed_ints(self):
        self.example()
        out=develop(self.lib,self.job())
        self.assertEqual(out['status'],'candidate')
        self.assertEqual(out['trace'][-2]['value_join']['status'],'exact')
        self.assertFalse(self.lib.history('answer'))
        self.assertEqual(develop(self.lib,self.job(),out['plan'])['status'],'registered')
        g=self.lib.get('answer')['graph']
        rng=Random(42)
        for _ in range(100):
            a,b,u=[rng.randint(-80,80) for _ in range(3)]
            y=(a+b)*u
            self.assertEqual(run(g,'f0',[a,b,u]),dict(ok=True,value=y+y//4))

    def test_coincident_examples_do_not_hide_a_distinct_candidate(self):
        self.example()
        self.install('def other(a,b): return 2*a')
        spec=self.job({'other@1':[['A','B'],'X']},
                      [[[1,1,3],7],[[2,2,7],35],[[3,3,4],30]])
        out=develop(self.lib,spec)
        self.assertEqual(out['status'],'ambiguous')
        c=out['trace'][-1]['candidates']
        self.assertEqual(len(c),2)
        wrong=next(x['id'] for x in c if 'other@1' in x['expression'])
        self.assertEqual(develop(self.lib,dict(spec,select=wrong))['status'],'rejected')
        self.assertFalse(self.lib.history('answer'))

    def test_unrecognized_body_falls_back_to_exact_typed_search(self):
        self.install('def head(a,b): return a+b\ndef middle(x,u): return x*u\n'
                     'def tail(y): return (y*5)//4')
        out=develop(self.lib,self.job())
        self.assertEqual(out['status'],'candidate')
        self.assertEqual(out['trace'][-2]['value_join']['status'],'fallback')

    def test_small_work_budget_does_not_certify_a_partial_search(self):
        self.example()
        spec=dict(self.job(),limits={'search':2})
        r=develop(self.lib,spec)
        self.assertEqual(r['status'],'incomplete')
        self.assertEqual(r['trace'][-1]['value_join']['work'],2)
        self.assertFalse(self.lib.history('answer'))

    def test_noninteger_trial_falls_back_not_wrongly_treated_as_integer(self):
        self.example()
        spec=self.job(rates=[[[True,7,11],110],[[3,9,7],105]])
        out=develop(self.lib,spec)
        self.assertEqual(out['status'],'candidate')
        self.assertEqual(out['trace'][-2]['value_join']['status'],'fallback')

    def test_random_small_catalogs_match_exhaustive_candidate_ids(self):
        self.example()
        self.install('def head_alt(a,b): return a-b\ndef mid_alt(x,u): return x*u+3\n'
                     'def tail_alt(y): return y+y//5+1')
        names={'head_alt@1':[['A','B'],'X'],'mid_alt@1':[['X','U'],'Y'],
               'tail_alt@1':[['Y'],'Z']}
        rng=Random(811)
        for _ in range(16):
            variant=rng.randrange(8)
            examples=[]
            for i in range(4):
                a,b,u=[rng.randint(-4,9) for _ in range(3)]
                x=a-b if variant&1 else a+b
                y=x*u+(3 if variant&2 else 0)
                z=y+y//5+1 if variant&4 else y+y//4
                examples.append([[a,b,u],z])
            spec=self.job(names,examples)
            # Hidden checks don't select between candidates; only the selected
            # candidate, if one exists, is verified with these afterwards.
            spec['checks']=[[[20,40,10],750]]
            fast=develop(self.lib,spec)
            slow=develop(self.lib,dict(spec,value_join=False))
            a=next(s for s in fast['trace'] if s['stage']=='synth')
            b=next(s for s in slow['trace'] if s['stage']=='synth')
            self.assertEqual(fast['status'],slow['status'])
            self.assertEqual({c['id'] for c in a['candidates']},{c['id'] for c in b['candidates']})

    def test_optimization_requires_an_explicit_catalog(self):
        self.example()
        spec=self.job()
        del spec['types']
        with self.assertRaises(ValueError):
            develop(self.lib,spec)


if __name__=='__main__':
    unittest.main()
