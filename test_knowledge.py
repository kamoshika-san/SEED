import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from knowledge import Knowledge
from library import Library, build, digest, snapshot

EXAMPLE = Path(__file__).parent/'examples'/'bags-ku.json'
SIG = [['Quantity','PackSize'],'Packs']


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'test.db'
        self.spec = json.loads(EXAMPLE.read_text())
        legacy = Library(self.path)
        self.old = legacy.save('bags',snapshot(build('def bags(n,s): return (n+s-1)//s'),'bags'),SIG)
        legacy.db.close()
        self.ku = Knowledge(self.path)
        self.addCleanup(self.ku.close)

    def test_search_disclosure(self):
        self.ku.put(self.spec)
        q = json.loads((EXAMPLE.parent/'bags-search.json').read_text())
        before = self.ku.show('packs')
        fields = set()
        for level,extra in enumerate(['','id ref signature','scope meaning contract',
                                      'graph tests','dependencies provenance evidence stats']):
            fields.update(extra.split())
            out = self.ku.search(q,level)
            self.assertEqual(out['status'],'candidate')
            self.assertEqual(set(out['items'][0]) if level else out['items'],fields if level else [])
        self.assertEqual(before,self.ku.show('packs'))

    def test_search_revision(self):
        q = dict(scope=self.spec['scope'],signature=SIG)
        first = self.ku.put(self.spec)
        self.ku.put(dict(self.spec,meaning='changed'))
        self.ku.check('packs',[[[21,10],2]])
        self.assertEqual(self.ku.search(q)['status'],'none')
        for pin in (first['id'],first['ref']):
            self.assertEqual(self.ku.search(dict(q,pin=pin))['status'],'candidate')
            self.assertEqual(self.ku.search(dict(q,pin=pin,scope='other'))['status'],'none')
        self.ku.put(dict(self.spec,scope='other'))
        self.assertEqual(self.ku.search(q)['status'],'none')

    def test_search_filters(self):
        q = dict(scope=self.spec['scope'],signature=SIG)
        self.ku.put(self.spec)
        for change in (dict(scope='other'),dict(signature=[SIG[0],'Money']),
                       dict(meaning='other'),dict(contract='other'),dict(examples=[[[21,10],2]])):
            self.assertEqual(self.ku.search(dict(q,**change))['status'],'none')
        self.assertEqual(self.ku.show('packs')['status'],'tested')

    def test_search_bounds(self):
        q = dict(scope=self.spec['scope'],signature=SIG)
        self.ku.put(self.spec)
        self.ku.put(dict(self.spec,name='other'))
        self.assertEqual(self.ku.search(q)['status'],'ambiguous')
        for opts in (dict(limit=1),dict(scan=1)):
            out = self.ku.search(q,**opts)
            self.assertEqual(out['status'],'incomplete')
            self.assertEqual(len(out['items']),1)
        for change in (dict(pin='packs'),dict(requires=['bags']),dict(extra=True),
                       dict(examples=[]),dict(signature=None)):
            with self.assertRaises(ValueError):
                self.ku.search(dict(q,**change))
        for opts in (dict(level=True),dict(level=5),dict(scan=0),dict(limit=21)):
            with self.assertRaises(ValueError):
                self.ku.search(q,**opts)

    def test_search_dependencies(self):
        g = build('def inc(x): return x+1\ndef pair(x,y): return inc(x)+y')
        self.ku.lib.save('pair',snapshot(g,'pair'),SIG)
        self.ku.put(dict(self.spec,implementation='pair@1',tests=[[[2,3],6]]))
        q = dict(scope=self.spec['scope'],signature=SIG,requires=[digest(snapshot(g,'inc'))])
        self.assertEqual(self.ku.search(q)['status'],'candidate')
        q['requires'].append(self.old['id'])
        self.assertEqual(self.ku.search(q)['status'],'none')

    def test_existing_db(self):
        saved = self.ku.put(self.spec)
        self.assertEqual(self.ku.lib.signature('bags@1')['id'],self.old['id'])
        self.assertEqual(len(self.ku.lib.history('')),1)
        self.assertEqual(saved['ref'],'packs@1')
        self.assertEqual(self.ku.show('packs')['id'],digest(self.ku.show(saved['id'])['unit']))
        self.assertEqual(self.ku.evidence('packs')[0]['passed'],3)
        self.assertEqual(self.ku.show('packs')['unit']['implementation']['signature'],SIG)

    def test_reopen(self):
        uid = self.ku.put(self.spec)['id']
        self.ku.close()
        reopened = Knowledge(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.invoke(uid,[21,10])['value'],3)
        self.assertEqual(reopened.show('packs@1')['id'],uid)

    def test_versions(self):
        old = self.ku.put(self.spec)
        new = self.ku.put(dict(self.spec,scope='other project'))
        self.assertNotEqual(old['id'],new['id'])
        self.assertEqual(new['ref'],'packs@2')
        self.assertFalse(self.ku.put(self.spec)['created'])
        self.assertEqual(self.ku.show('packs')['id'],new['id'])
        self.assertEqual(len(self.ku.history('packs')),2)
        self.assertEqual(len(self.ku.evidence('packs@1')),1)

    def test_frozen_implementation(self):
        self.ku.put(self.spec)
        self.ku.lib.save('bags',snapshot(build('def bags(n,s): return n//s'),'bags'),SIG)
        self.assertEqual(self.ku.invoke('packs',[11,10])['value'],2)
        with self.assertRaises(ValueError):
            self.ku.put(dict(self.spec,implementation='bags@2'))
        self.assertEqual(len(self.ku.history('packs')),1)
        self.assertEqual(len(self.ku.lib.history('bags')),2)

    def test_nested_dependencies(self):
        g = build('def inc(x): return x+1\ndef pair(x,y): return inc(x)+y')
        self.ku.lib.save('pair',snapshot(g,'pair'),SIG)
        spec = dict(self.spec,implementation='pair@1',tests=[[[2,3],6]])
        self.ku.put(spec)
        self.assertEqual(self.ku.show('packs')['unit']['dependencies'],
                         {'f1':digest(snapshot(g,'inc'))})
        self.assertEqual(self.ku.invoke('packs',[3,4])['value'],8)

    def test_invalid_references(self):
        self.ku.lib.save('untyped',self.ku.lib.get('bags'))
        for ref in ('bags','bags@01',self.old['id'],'untyped@1','bags@8'):
            with self.subTest(ref=ref),self.assertRaises((ValueError,KeyError)):
                self.ku.put(dict(self.spec,implementation=ref))
        self.assertFalse(self.ku.history('packs'))

    def test_malformed(self):
        for changes in (dict(ok=True),dict(provenance=' '),dict(scope=''),dict(name='x@1'),
                        dict(contract={}),dict(tests=[]),dict(tests=[[[1],1]]),
                        dict(tests=[[[1,1],1],[[1,1],1]]),dict(tests=[[[1,1],True]]),
                        dict(tests=[[[1,0],0]]),dict(tests=[[[1,1],1]]*65)):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                self.ku.put(dict(self.spec,**changes))
        for table in ('ku_units','ku_versions','ku_events'):
            self.assertEqual(self.ku.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)

    def test_check_blocks_only_exact_unit(self):
        uid = self.ku.put(self.spec)['id']
        self.ku.put(dict(self.spec,scope='independent'))
        result = self.ku.check(uid,[[[21,10],2]])
        self.assertFalse(result['ok'])
        self.assertEqual(result['failures'][0]['result']['value'],3)
        self.assertEqual(self.ku.check(uid)['status'],'review_required')
        self.assertEqual(self.ku.show('packs@1')['id'],uid)
        with self.assertRaises(ValueError):
            self.ku.invoke('packs@1',[11,10])
        self.assertEqual(self.ku.invoke('packs@2',[11,10])['value'],2)
        self.assertEqual(len(self.ku.evidence(uid)),3)

    def test_events(self):
        uid = self.ku.put(self.spec)['id']
        self.ku.invoke(uid,[1000,10])
        self.assertFalse(self.ku.invoke(uid,[1000,0])['ok'])
        run = self.ku.show(uid)['stats']['run']
        self.assertEqual((run['count'],run['success']),(2,1))
        self.assertGreaterEqual(run['elapsed_ns'],0)
        for detail, in self.ku.db.execute("SELECT detail FROM ku_events WHERE kind='run'"):
            self.assertEqual(list(json.loads(detail)),['error'])
        with self.assertRaises(ValueError):
            self.ku.invoke(uid,[1])

    def test_corruption(self):
        self.ku.put(self.spec)
        with self.ku.db:
            self.ku.db.execute("UPDATE ku_units SET payload='{}'")
        with self.assertRaises(ValueError):
            self.ku.show('packs')
        with self.assertRaises(ValueError):
            self.ku.put(self.spec)

    def test_cli(self):
        def cli(*args,code=0):
            p = subprocess.run([sys.executable,str(EXAMPLE.parents[1]/'knowledge.py'),
                                '--db',str(self.path),*args],text=True,capture_output=True)
            self.assertEqual(p.returncode,code,p.stdout+p.stderr)
            return json.loads(p.stdout)
        self.assertTrue(cli('put',str(EXAMPLE))['created'])
        self.assertEqual(cli('run','packs@1','[21,10]')['value'],3)
        self.assertFalse(cli('run','packs','[21,0]',code=2)['ok'])
        self.assertEqual(cli('check','packs')['status'],'tested')
        self.assertEqual(len(cli('evidence','packs')['evidence']),2)
        self.assertEqual(cli('history','packs')['history'][0]['ref'],'packs@1')
        self.assertFalse(cli('show','unknown',code=2)['ok'])
