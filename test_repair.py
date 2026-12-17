import json
from pathlib import Path
import unittest
import test_library
from library import Library, build, run, snapshot
from repair import repair

CASES = json.loads(Path('packs.json').read_text())
CHECK = json.loads(Path('check_boxes.json').read_text())


class Repairs(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.lib.save('boxes', snapshot(build(Path('faulty.seed').read_text()), 'boxes'))

    def add(self, expr):
        self.lib.save('f', snapshot(build('def f(x): return '+expr), 'f'))

    def test_preview(self):
        r = repair(self.lib, 'boxes', CASES)
        self.assertEqual(r['status'], 'candidate')
        self.assertEqual(r['failures'], [dict(actual=4,case=1)])
        self.assertEqual(len(self.lib.history('')), 1)

    def test_grid(self):
        r = repair(self.lib,'boxes',CASES,CHECK,apply_as='fixed')
        self.assertEqual(r['status'],'registered')
        g = self.lib.get('fixed')['graph']
        for size in range(1,51):
            for n in range(201):
                self.assertEqual(run(g,'f0',[n,size]),dict(ok=True,value=len(range(0,n,size))))
        self.assertEqual(run(self.lib.get('boxes')['graph'],'f0',[30,10])['value'],4)

    def test_ambiguous(self):
        r = repair(self.lib,'boxes',CHECK[:1],CASES,apply_as='fixed')
        self.assertEqual(r['status'],'ambiguous')
        self.assertGreater(len(r['candidates']),1)
        self.assertFalse(self.lib.history('fixed'))

    def test_existing_name(self):
        with self.assertRaisesRegex(ValueError,'new name'):
            repair(self.lib,'boxes',CASES,CHECK,apply_as='boxes')
        self.assertEqual(len(self.lib.history('')),1)

    def test_separate_validation(self):
        for checks in [None, CASES, [[[1],2]]]:
            with self.assertRaises(ValueError):
                repair(self.lib,'boxes',CASES,checks,apply_as='fixed')

    def test_bad_check(self):
        r = repair(self.lib,'boxes',CASES,[[[0,10],1]],apply_as='fixed')
        self.assertEqual(r['status'],'rejected')
        self.assertFalse(self.lib.history('fixed'))

    def test_checks_never_drive_search(self):
        r = repair(self.lib,'boxes',CASES[:1],CHECK)
        self.assertEqual((r['status'],r['tried']),('rejected',0))

    def test_budget(self):
        r = repair(self.lib,'boxes',CASES,CHECK,limit=6,apply_as='fixed')
        self.assertEqual(r['status'],'incomplete')
        self.assertEqual(len(r['candidates']),1)
        self.assertFalse(self.lib.history('fixed'))

    def test_loop_limit(self):
        g = build('def f(x):\n while x>0: x=x+1\n return x')
        self.lib.save('f',snapshot(g,'f'))
        r = repair(self.lib,'f',[[[2],0]],budget=10)
        self.assertEqual(r['status'],'incomplete')
        self.assertGreater(r['limited'],0)

    def test_constant(self):
        self.add('x+4')
        r = repair(self.lib,'f',[[[2],5],[[7],10]])
        self.assertEqual(r['status'],'candidate')
        self.assertEqual(r['candidates'][0]['edit']['new'],3)

    def test_comparison(self):
        self.add('x<2')
        r = repair(self.lib,'f',[[[0],True],[[2],True],[[3],False]])
        self.assertEqual(r['status'],'ambiguous')  # x<3 and x<=2

    def test_non_numeric(self):
        self.add('True')
        self.assertEqual(repair(self.lib,'f',[[[0],1]])['status'],'no_match')

    def test_passing(self):
        self.assertEqual(repair(self.lib,'boxes',CASES[:1])['status'],'passing')

    def test_exception(self):
        self.add('x//0')
        r = repair(self.lib,'f',[[[2],2],[[1],1]])
        self.assertEqual(r['failures'][0]['error'],'ZeroDivisionError')

    def test_invalid_inputs(self):
        for opts in [dict(budget=0),dict(limit=-1)]:
            with self.assertRaises(ValueError):
                repair(self.lib,'boxes',CASES,**opts)
        with self.assertRaises(ValueError):
            repair(self.lib,'boxes',[[[1],2]])


class Flow(unittest.TestCase):
    setUp=test_library.Tests.setUp
    cli=test_library.Tests.cli

    def test_cli(self):
        self.cli('add','faulty.seed','boxes')
        r=self.cli('repair','boxes@1','--file','packs.json','--check','check_boxes.json','--apply-as','fixed')
        self.assertEqual(r['status'],'registered')
        self.assertEqual(self.cli('run','fixed','30','10')['value'],3)
        self.assertEqual(self.cli('run','boxes','30','10')['value'],4)
        self.assertEqual(self.cli('repair','fixed','--cases',json.dumps(CASES))['status'],'passing')
