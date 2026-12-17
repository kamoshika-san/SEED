import unittest, tempfile, json, subprocess, sys
from pathlib import Path

class Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name)
        self.bundle=str(self.dir/'one.json')
    def cli(self,*args,fail=False,db='a'):
        p=subprocess.run([sys.executable,'library.py','--db',str(self.dir/db),*args],
                         capture_output=True,text=True)
        self.assertEqual(p.returncode,int(fail),p.stderr+p.stdout)
        reply=json.loads(p.stdout)
        self.assertEqual(reply['ok'],not fail)
        return reply
    def add(self):
        return self.cli('add','demo.seed','packs')
    def order(self,ref='packs'):
        return self.cli('add','order.seed','order','--use','boxes='+ref)
    def value(self,key,expected,*args,db='a'):
        self.assertEqual(self.cli('run',key,*args,db=db)['value'],expected)
    def test_versions(self):
        a=self.add()
        old=self.order()
        self.cli('add','reserve.seed','packs')
        self.value('order',1500,'21')
        self.value('packs',4,'21','10')
        self.value(a['id'],3,'21','10')
        self.assertNotEqual(old['id'],self.order()['id'])
        self.value('order@1',1500,'21')
        self.value('order',2000,'21')
        self.assertEqual(self.order('packs@1')['version'],3)
        self.value('order',1500,'21')
    def test_normalization(self):
        x=self.add()
        f=self.dir/'copy.seed'
        f.write_text('# copy\n\ndef renamed(n,size): return (n + size - 1) // size\n')
        y=self.cli('add',str(f),'renamed')
        self.assertEqual(y['id'],x['id'])
        self.assertTrue(y['reused'])
        self.assertEqual(self.add()['version'],1)
        self.assertEqual(len(self.cli('list','pack')['versions']),1)
    def test_move(self):
        self.add()
        uid=self.order()['id']
        self.cli('export','order',self.bundle)
        self.assertEqual(self.cli('import',self.bundle,'saved',db='b')['id'],uid)
        self.value('saved',1500,'21',db='b')
        self.cli('export','order',self.bundle,fail=True)
    def test_modified(self):
        self.add()
        self.cli('export','packs',self.bundle)
        f=Path(self.bundle)
        f.write_text(f.read_text().replace('floordiv','mul'))
        self.assertEqual(self.cli('import',self.bundle,'bad',fail=True)['detail'],'content ID mismatch')
    def test_recursive(self):
        self.cli('add','demo.seed','fib')
        self.value('fib',55,'10')
    def test_cycle(self):
        f=self.dir/'pair.seed'
        f.write_text('def even(n):\n if n==0: return True\n return odd(n-1)\ndef odd(n):\n if n==0: return False\n return even(n-1)')
        self.cli('add',str(f),'even')
        self.value('even',False,'7')
        self.value('even',True,'8')
    def test_missing(self):
        self.cli('add','order.seed','order',fail=True)
        self.cli('run','packs@7','1','1',fail=True)
        self.assertFalse(self.cli('list')['versions'])
    def test_link(self):
        self.add()
        self.assertEqual(self.cli('exec','order.seed','order','21','--use','boxes=packs@1')['value'],1500)
        self.cli('exec','order.seed','order','21','--use','order=packs',fail=True)
    def test_diagnostics(self):
        self.add()
        self.assertEqual(self.cli('run','packs','1','0',fail=True)['error'],'ZeroDivisionError')
        self.cli('run','packs','1',fail=True)

if __name__=='__main__': unittest.main(verbosity=2)
