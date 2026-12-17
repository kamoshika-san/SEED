import json
import unittest
from pathlib import Path
import test_library
from library import Library, build, snapshot, run
from synthesis import synth

CASES = json.loads(Path('materials.json').read_text())
CHECK = json.loads(Path('check_materials.json').read_text())
SELECT = 'sha256:9983a22e8dbbcdc69b07dfedf6f0f820ad14cadcff3c634b757f1a965bac049a'


class Composition(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)

    def add(self, source):
        g = build(source)
        for name in g:
            self.lib.save(name, snapshot(g,name))

    def test_ambiguity(self):
        self.add(Path('materials.seed').read_text())
        r = synth(self.lib,CASES,CHECK,apply_as='price')
        self.assertEqual(r['status'],'ambiguous')
        self.assertEqual(len(r['candidates']),2)
        self.assertFalse(self.lib.history('price'))
        self.assertEqual(r['tried'],4725)

    def test_grid_and_frozen_dependencies(self):
        self.add(Path('materials.seed').read_text())
        result = synth(self.lib,CASES,CHECK,select=SELECT,apply_as='price')
        self.assertEqual(result['status'],'registered')
        self.add('def tax(x): return 0')
        g = self.lib.get('price')['graph']
        for n in range(101):
            for size in range(1,11):
                for unit in (0,1,9,10,17,99,127,500):
                    amount = len(range(0,n,size))*unit
                    self.assertEqual(run(g,'f0',[n,size,unit]),
                                     dict(ok=True,value=amount*11//10))

    def test_minimal(self):
        self.add('def double(x): return 2*x\ndef plus(x): return x+1')
        r = synth(self.lib,[[[2],4],[[7],14]])
        self.assertEqual(r['status'],'candidate')
        self.assertEqual(r['tried'],2)

    def test_branching_tree(self):
        self.add('def times(x,y): return x*y\ndef inc(x): return x+1')
        r = synth(self.lib,[[[2],9],[[5],36],[[0],1]])
        self.assertIn('times(inc(p0),inc(p0))',[c['expression'] for c in r['candidates']])

    def test_validation_rejects(self):
        self.add('def inc(x): return x+1')
        r = synth(self.lib,[[[1],2]],[[[2],4]],apply_as='bad')
        self.assertEqual(r['status'],'rejected')
        self.assertFalse(self.lib.history('bad'))

    def test_validation_required(self):
        for checks in (None,[[[1],2]],[[[1,2],3]]):
            with self.assertRaises(ValueError):
                synth(self.lib,[[[1],2]],checks,apply_as='bad')

    def test_partial(self):
        self.add('def a(x): return x+1\ndef b(x): return x-1')
        r = synth(self.lib,[[[1],2]],[[[2],3]],limit=1,apply_as='bad')
        self.assertEqual(r['status'],'incomplete')
        self.assertFalse(self.lib.history('bad'))

    def test_budget(self):
        self.add('def loop(x):\n while True: x=0')
        self.assertEqual(synth(self.lib,[[[1],1]],budget=5)['status'],'incomplete')

    def test_no_match(self):
        self.add('def inc(x): return x+1')
        self.assertEqual(synth(self.lib,[[[1],4]],depth=2)['status'],'no_match')

    def test_invalid_selection(self):
        self.add('def inc(x): return x+1')
        with self.assertRaises(ValueError):
            synth(self.lib,[[[1],2]],select='unknown')

    def test_existing_name(self):
        self.add('def inc(x): return x+1')
        with self.assertRaises(ValueError):
            synth(self.lib,[[[1],2]],[[[2],3]],apply_as='inc')

    def test_alias(self):
        self.add('def inc(x): return x+1\ndef alias(x): return x+1')
        r = synth(self.lib,[[[3],5]],refs=['inc@1','alias'])
        self.assertEqual(r['status'],'candidate')
        self.assertEqual(r['functions'],1)

    def test_zero_arity(self):
        self.add('def yes(): return True')
        self.assertEqual(synth(self.lib,[[[],1]])['status'],'no_match')
        self.assertEqual(synth(self.lib,[[[],True]])['status'],'candidate')

    def test_exception_isolation(self):
        self.add('def fail(x): return x//0\ndef inc(x): return x+1')
        self.assertEqual(synth(self.lib,[[[1],2]])['status'],'candidate')


class Flow(unittest.TestCase):
    setUp=test_library.Tests.setUp
    cli=test_library.Tests.cli

    def test_cli(self):
        for name in ('bags','cost','tax'):
            self.cli('add','materials.seed',name)
        r = self.cli('synth','--file','materials.json','--check','check_materials.json',
                     '--select',SELECT,'--apply-as','price')
        self.assertEqual(r['status'],'registered')
        self.cli('export','price',self.bundle)
        self.cli('import',self.bundle,'quote',db='new')
        self.assertEqual(self.cli('run','quote','46','9','145',db='new')['value'],957)
