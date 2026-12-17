import json
from pathlib import Path
import unittest
from library import Library,snapshot
from points_contract import remember_failure
from seed import build
from transfer import Transition,audit,priorities


def graph(expr):
    return snapshot(build('def f(x): return '+expr),'f')['graph']


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.job = json.loads(Path('examples/points-job.json').read_text())
        self.lib.save('triple',snapshot(build('def triple(x): return 3*x'),'triple'))
        self.floor = Transition(45,0,300,'below')

    def test_orientations(self):
        for a in (-7,-2,1,3):
            for b in (-5,0,13):
                for limit in (-9,0,15):
                    for side in ('above','below'):
                        t = Transition(a,b,limit,side)
                        def violates(x):
                            return a*x+b>limit if side=='above' else a*x+b<limit
                        self.assertTrue(violates(t.at(1)))
                        self.assertFalse(violates(t.edge))
                        self.assertFalse(violates(t.at(-1)))

    def test_explicit_transfer(self):
        before = priorities(self.lib,self.job)
        remember_failure(self.lib,self.job)
        after = priorities(self.lib,self.job)
        self.assertEqual(priorities(self.lib,dict(self.job,name='unrelated')),before)
        self.assertEqual(after,(1,0,-1))
        def check(order):
            return audit(graph('45*x'),lambda x:max(300,x*45),self.floor,(0,40),order,1)
        self.assertEqual(check(before)['status'],'incomplete')
        self.assertEqual(check(after),dict(status='rejected',probes=[6],expected=300,actual=270))

    def test_different_source_changes_order(self):
        self.lib.save('hole',snapshot(build('def hole(x): return min(x*3,90)+(x==29)'),'hole'))
        job = dict(self.job,use=['hole'])
        remember_failure(self.lib,job)
        self.assertEqual(priorities(self.lib,job),(-1,0,1))

    def test_full_coverage(self):
        r = audit(graph('x'),lambda x:x,self.floor,(6,10),budget=5)
        self.assertEqual(r['status'],'passed')
        self.assertEqual(sorted(r['probes']),list(range(6,11)))

    def test_outside(self):
        r = audit(graph('x'),lambda x:x,self.floor,(100,200),budget=2)
        self.assertEqual(r,dict(status='incomplete',probes=[100,101]))

    def test_fault_does_not_pass(self):
        r = audit(graph('1//(x-7)'),lambda x:1,self.floor,(0,20))
        self.assertEqual(r['status'],'incomplete')
        self.assertEqual(r['reason'],'execution')

    def test_boolean_is_not_integer(self):
        r = audit(graph('x==7'),lambda x:1,self.floor,(7,7))
        self.assertEqual(r['status'],'rejected')

    def test_invalid(self):
        with self.assertRaises(ValueError):
            Transition(0,0,1,'above')
        for order in [(1,1,0),(True,0,-1),(-1,1)]:
            with self.assertRaises(ValueError):
                audit(graph('x'),lambda x:x,self.floor,(0,10),order)
