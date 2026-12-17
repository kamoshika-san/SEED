from random import Random
import unittest

from library import Library, snapshot
from seed import build
from workflow import brief, develop


class HybridTests(unittest.TestCase):
    def setUp(self):
        self.lib=Library(':memory:')
        self.addCleanup(self.lib.db.close)
        sig_h=[['A','B'],'X']
        sig_m=[['X','U'],'Y']
        sig_t=[['Y'],'Z']
        self.ports={**{n+'@1':sig_h for n in ('first','second')},
                    **{n+'@1':sig_m for n in ('nominal','more','pair')},
                    **{n+'@1':sig_t for n in ('tax','ordered','odd','length')}}
        source='''
def first(a,b): return a+b
def second(a,b): return a-b
def nominal(x,u): return x*u+1
def more(x,u): return x*u*2
def pair(x,u): return [x,u]
def tax(y): return y+y//4
def ordered(y): return y*11//10+3
def odd(y): return y%17
def length(y): return len(y)
'''
        g=build(source)
        for n in g:
            self.lib.save(n,snapshot(g,n))

    def job(self,examples=None,checks=None):
        return dict(schema='seed-job-1',name='answer',value_join=True,partial_join=True,
                    types=dict(inputs=['A','B','U'],output='Z',functions=self.ports),
                    examples=examples or [[[2,7,11],220],[[3,9,7],187],[[0,0,5],3]],
                    checks=checks or [[[10,20,3],201],[[20,10,-3],-195]])

    def run_modes(self,job):
        fast=develop(self.lib,job)
        slow=develop(self.lib,dict(job,value_join=False,partial_join=False))
        self.assertEqual(fast['status'],slow['status'])
        fstage=next(s for s in fast['trace'] if s['stage']=='synth')
        sstage=next(s for s in slow['trace'] if s['stage']=='synth')
        self.assertEqual({c['id'] for c in fstage['candidates']},
                         {c['id'] for c in sstage['candidates']})
        return fast,fstage

    def test_cross_group_middle_and_ordered_tail(self):
        fast,stage=self.run_modes(self.job())
        self.assertEqual(fast['status'],'candidate')
        self.assertEqual(stage['candidates'][0]['expression'],
                         'ordered@1(more@1(first@1(p0,p1),p2))')
        self.assertEqual(develop(self.lib,self.job(),fast['plan'])['status'],'registered')
        self.assertEqual(stage['value_join']['status'],'hybrid')

    def test_forward_nonmonotonic_tail_wins(self):
        rows=[(2,7,11),(3,9,7),(5,3,11),(0,0,5)]
        expected=lambda a,b,u:((a+b)*u*2)%17
        f=lambda rs:[[list(a),expected(*a)] for a in rs]
        out,stage=self.run_modes(self.job(f(rows),f([(12,9,5),(1,1,7)])))
        self.assertEqual(out['status'],'candidate')
        self.assertTrue(stage['candidates'][0]['expression'].startswith('odd@1(more@1('))

    def test_list_values_are_not_excluded_from_forward_search(self):
        out,stage=self.run_modes(self.job([[[2,7,11],2],[[3,9,7],2],[[5,3,11],2]],
                                         [[[12,9,5],2],[[1,1,7],2]]))
        self.assertEqual(out['status'],'ambiguous')
        self.assertTrue(any(c['expression'].startswith('length@1(pair@1(')
                            for c in stage['candidates']))

    def test_incomplete_retains_hit_without_approval(self):
        job=self.job([[[2,7,11],125],[[3,9,7],106],[[0,0,5],1]],[[[10,20,3],113]])
        job['limits']={'search':8}
        out=develop(self.lib,job)
        self.assertEqual(out['status'],'incomplete')
        self.assertTrue(out['trace'][-1]['candidates'])
        self.assertEqual(brief(out)['provisional_candidates'],1)
        self.assertNotIn('plan',out)
        self.assertFalse(self.lib.history('answer'))

    def test_generated_tasks_match_exhaustive_candidate_sets(self):
        rng=Random(17)
        for _ in range(15):
            h,m,t=rng.randrange(2),rng.randrange(2),rng.randrange(3)
            def expected(a,b,u):
                q=a+b if h==0 else a-b
                net=q*u+1 if m==0 else q*u*2
                return (net+net//4,net*11//10+3,net%17)[t]
            examples=[]
            for j in range(4):
                args=[rng.randint(-20,20) for _ in range(3)]
                examples.append([args,expected(*args)])
            self.run_modes(self.job(examples,[[[90,3,20],expected(90,3,20)]]))

    def test_malformed_flag(self):
        with self.assertRaises(ValueError):
            develop(self.lib,dict(self.job(),value_join=False))


if __name__=='__main__':
    unittest.main()
