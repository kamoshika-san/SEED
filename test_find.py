import json
import tempfile
import unittest
from pathlib import Path
from library import Library, build, snapshot
from discovery import find
import test_library

CASES = json.loads(Path('packs.json').read_text())


class Search(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name)/'test.db')
        self.addCleanup(self.lib.db.close)
        self.uid = self.add('packs', '(a+b-1)//b')

    def add(self, name, expr, params='a,b'):
        g = build(f'def f({params}): return {expr}')
        return self.lib.save(name, snapshot(g, 'f'))['id']

    def search(self, cases=CASES, **kw):
        return find(self.lib, cases, **kw)

    def test_ambiguity(self):
        self.add('constant','3')
        self.assertEqual(len(self.search(CASES[:2])['matches']),2)
        self.assertEqual(self.search()['matches'],[dict(id=self.uid,refs=['packs@1'])])

    def test_error_isolation(self):
        self.add('bad','1//0')
        r=self.search()
        self.assertFalse(r['complete'])
        self.assertEqual(r['errors'][0]['error'],'ZeroDivisionError')
        self.assertEqual(r['matches'][0]['id'],self.uid)

    def test_alias_and_case_dedup(self):
        self.add('alias','(a+b-1)//b')
        r=self.search(CASES*2)
        self.assertEqual(r['stats']['calls'],3)
        self.assertEqual(r['matches'][0]['refs'],['alias@1','packs@1'])

    def test_history(self):
        self.add('packs','a//b')
        self.assertFalse(self.search()['matches'])
        self.assertEqual(self.search(history=True)['matches'][0]['id'],self.uid)

    def test_short_circuit(self):
        r=self.search([[[1,1],0],[[1,0],0]])
        self.assertTrue(r['complete'])
        self.assertEqual(r['stats']['calls'],1)
        self.assertEqual(r['matches'],[])

    def test_types(self):
        self.add('echo','x','x')
        self.assertFalse(self.search([[[[True]],[1]]])['matches'])
        self.assertTrue(self.search([[[[True]],[True]]])['matches'])
        self.assertFalse(self.search([[[1,1],True]])['matches'])

    def test_arity(self):
        self.add('zero','0','')
        r=self.search([[[],0]])
        self.assertEqual(r['stats']['skipped_arity'],1)
        self.assertEqual(r['matches'][0]['refs'],['zero@1'])

    def test_validation(self):
        for cases in ([],{},[1],[[1,2]],[[[],1.0]],[[[],1],[[1],1]],[[[],1],[[],True]]):
            with self.subTest(cases=cases), self.assertRaises(ValueError):
                self.search(cases)
        with self.assertRaises(ValueError):
            self.search(budget=0)

    def test_loop(self):
        g=build('def f(a,b):\n while True: a=0')
        self.lib.save('loop',snapshot(g,'f'))
        r=self.search(budget=5)
        self.assertEqual(r['errors'][0]['detail'],'step limit')
        self.assertEqual(len(r['matches']),1)

    def test_corrupt(self):
        self.lib.db.execute("UPDATE objects SET payload='{}'")
        self.assertFalse(self.search()['complete'])


class Command(unittest.TestCase):
    setUp=test_library.Tests.setUp
    cli=test_library.Tests.cli

    def test_reuse(self):
        self.cli('add','demo.seed','packs')
        r=self.cli('find','--file','packs.json')
        ref=r['matches'][0]['id']
        self.cli('add','reserve.seed','packs')
        self.assertEqual(self.cli('exec','order.seed','order','21','--use','boxes='+ref)['value'],1500)
        self.assertEqual(self.cli('find','--history','--cases',json.dumps(CASES))['matches'],r['matches'])
        self.cli('find','--cases','[]',fail=True)


if __name__=='__main__':
    unittest.main(verbosity=2)
