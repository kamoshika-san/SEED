import unittest
from unittest.mock import patch
from library import Library, build, snapshot
from learning import learn
import test_library


class Extraction(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)

    def add(self, name, expr, args='a,b'):
        g = build(f'def f({args}): return {expr}')
        return self.lib.save(name, snapshot(g,'f'))

    def examples(self):
        g = self.lib.compile('examples.seed', [])
        for name in g:
            self.lib.save(name, snapshot(g,name))

    def test_preview(self):
        self.examples()
        before = self.lib.history('')
        c, = learn(self.lib)['candidates']
        self.assertEqual(c['checks'],dict(passed=42,exceptions=7))
        self.assertEqual(len(c['origins']),3)
        self.assertEqual(before,self.lib.history(''))

    def test_idempotent(self):
        self.examples()
        first, = learn(self.lib,True)['candidates']
        second, = learn(self.lib,True)['candidates']
        self.assertEqual(first['status'],'registered')
        self.assertEqual(second['status'],'existing')
        self.assertEqual(first['id'],second['id'])
        self.assertEqual(len(self.lib.history('')),4)

    def test_alias_and_versions(self):
        self.add('foo','a*b+1')
        self.add('alias','a*b+1')
        self.assertFalse(learn(self.lib)['candidates'])
        self.add('foo','a')
        self.assertFalse(learn(self.lib)['candidates'])

    def test_constants(self):
        self.add('foo','a*b+1')
        self.add('bar','a*b+2')
        self.assertFalse(learn(self.lib)['candidates'])

    def test_binding(self):
        self.add('foo','a*b+a')
        self.add('bar','a*b+b')
        self.assertFalse(learn(self.lib)['candidates'])

    def test_no_success(self):
        self.add('foo','(a+b)//0')
        self.add('bar','(x+y)//0','x,y')
        self.assertFalse(learn(self.lib,True)['candidates'])

    def test_threshold(self):
        self.examples()
        self.assertFalse(learn(self.lib,minimum=4)['candidates'])
        with self.assertRaises(ValueError):
            learn(self.lib,minimum=1)

    def test_context(self):
        self.add('foo','max(a*b+2,3)')
        self.add('bar','[x*y+2]','x,y')
        c, = learn(self.lib)['candidates']
        self.assertIn('(p0*p1)+2',c['source'])

    def test_conflict_rollback(self):
        self.examples()
        self.add('foo','a*b+1')
        self.add('bar','x*y+1','x,y')
        first,last = learn(self.lib)['candidates']
        self.add(last['name'],'a')
        with self.assertRaisesRegex(ValueError,'conflict'):
            learn(self.lib,True)
        self.assertFalse(self.lib.history(first['name']))
        self.assertEqual(len(self.lib.history(last['name'])),1)
        self.assertEqual(self.lib.db.execute('select count(*) from objects').fetchone()[0],6)

    def test_bad_generation(self):
        self.examples()
        with patch('learning.render',return_value='p0-p1'):
            with self.assertRaisesRegex(ValueError,'structural'):
                learn(self.lib,True)
        self.assertFalse(self.lib.history('seed_auto_'))

    def test_multiple_roots(self):
        self.add('foo','(a*b+1)//b')
        self.add('bar','(x*y+1)//y','x,y')
        self.add('other','a*b+1')
        self.assertEqual(sorted(len(c['origins']) for c in learn(self.lib)['candidates']),[2,3])


class Flow(unittest.TestCase):
    setUp=test_library.Tests.setUp
    cli=test_library.Tests.cli

    def test_end_to_end(self):
        for f in ('price','spare','shipments'):
            self.cli('add','examples.seed',f)
        self.assertFalse(self.cli('find','--file','packs.json')['matches'])
        candidate, = self.cli('learn','--apply')['candidates']
        match, = self.cli('find','--file','packs.json')['matches']
        self.assertEqual(candidate['id'],match['id'])
        output=self.cli('exec','order.seed','order','37','--use','boxes='+match['id'])
        self.assertEqual(output['value'],2000)
        self.assertEqual(self.cli('run','spare','37','10')['value'],3)


if __name__=='__main__':
    unittest.main()
