import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from library import Library, snapshot
from seed import build, run
from synthesis import synth
from workflow import develop, instruction_job


class TuningTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.cases = json.loads(Path('materials.json').read_text())
        self.checks = json.loads(Path('check_materials.json').read_text())

    def register(self, source):
        g = build(source)
        for n in g:
            self.lib.save(n,snapshot(g,n))

    def test_opt_in_and_no_choice_for_product(self):
        self.register(Path('materials.seed').read_text())
        old = synth(self.lib,self.cases,self.checks,refs=['bags','cost','tax'])
        new = synth(self.lib,self.cases,self.checks,refs=['bags','cost','tax'],
                    canonical_mul=True,apply_as='price')
        self.assertEqual(old['status'],'ambiguous')
        self.assertEqual(new['status'],'registered')
        self.assertEqual(len(new['candidates']),1)
        self.assertEqual(new['candidates'][0]['expression'],'tax(cost(bags(p0,p1),p2))')
        self.assertLess(new['tried'],old['tried'])
        self.assertEqual(new['tried']+new['deduplicated'],new['enumerated'])
        graph = self.lib.get('price')['graph']
        for n in range(41):
            for s in range(1,11):
                for p in (0,1,9,11,101,145):
                    amount = len(range(0,n,s))*p
                    self.assertEqual(run(graph,'f0',[n,s,p]),dict(ok=True,value=amount+amount//10))

    def test_not_deduced_from_examples_or_function_name(self):
        self.register('def cost(x,y): return x//y')
        r = synth(self.lib, [[[2,2],1],[[9,9],1]], refs=['cost'], canonical_mul=True)
        labels = [c['expression'] for c in r['candidates']]
        self.assertIn('cost(p0,p1)',labels)
        self.assertIn('cost(p1,p0)',labels)
        self.assertEqual(r['deduplicated'],0)
        self.assertEqual(r['status'],'ambiguous')

    def test_two_nested_calls_are_not_reordered(self):
        self.register('def mul(x,y): return x*y\ndef inc(x): return x+1\ndef sub(x): return x-1')
        r = synth(self.lib, [[[2,5],12],[[3,2],4],[[4,4],15],[[5,7],36],[[1,8],14]],refs=['mul','inc','sub'],
                  canonical_mul=True)
        labels = [c['expression'] for c in r['candidates']]
        self.assertIn('mul(inc(p0),sub(p1))',labels)
        self.assertIn('mul(sub(p1),inc(p0))',labels)
        self.assertEqual(r['status'],'ambiguous')

    def test_trial_limits_active_even_with_dedup(self):
        self.register(Path('materials.seed').read_text())
        r = synth(self.lib,self.cases,self.checks,canonical_mul=True,limit=15)
        self.assertEqual(r['status'],'incomplete')
        self.assertEqual(r['enumerated'],15)

    def test_instruction_cannot_change_checks_or_name(self):
        base=dict(schema='seed-job-1',name='price',examples=self.cases,checks=self.checks)
        for req in ({'use':['bags'],'checks':self.cases}, {'repair':None},
                    {'select':'invalid'}, {'use':['bags'],'name':'elsewhere'}):
            with self.assertRaises(ValueError):
                instruction_job(base,req)
        out=instruction_job(base,{'use':['bags','cost','tax']})
        self.assertTrue(out['canonical_mul'])
        self.assertEqual(out['checks'],self.checks)
        self.assertEqual(out['name'],'price')

    def test_new_tax_version_does_not_change_saved_quote(self):
        self.register(Path('materials.seed').read_text())
        base=dict(schema='seed-job-1',name='quote_old',
                  examples=self.cases,checks=self.checks)
        old=instruction_job(base,{'use':['bags@1','cost@1','tax@1']})
        first=develop(self.lib,old)
        self.assertEqual(develop(self.lib,old,first['plan'])['status'],'registered')
        self.register('def tax(amount): return amount+amount//5')
        changed=dict(base,name='quote_new')
        def revised(suite):
            out=[]
            for args,_ in suite:
                n,s,p=args
                base=len(range(0,n,s))*p
                out.append([args,base+base//5])
            return out
        changed.update(examples=revised(self.cases),checks=revised(self.checks))
        new=instruction_job(changed,{'use':['bags@1','cost@1','tax@2']})
        candidate=develop(self.lib,new)
        self.assertEqual(develop(self.lib,new,candidate['plan'])['status'],'registered')
        for name,amount in [('quote_old',957),('quote_new',1044)]:
            g=self.lib.get(name)['graph']
            self.assertEqual(run(g,'f0',[46,9,145]),dict(ok=True,value=amount))

    def test_cli_instruction_file(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'test.db'
            job=Path(d)/'job.json'
            inst=Path(d)/'instruction.json'
            for n in ('bags','cost','tax'):
                subprocess.run([sys.executable,'library.py','--db',str(db),
                                'add','materials.seed',n],capture_output=True,check=True)
            job.write_text(json.dumps(dict(schema='seed-job-1',name='price',
                                           examples=self.cases,checks=self.checks)))
            inst.write_text('{"use":["bags","cost","tax"]}')
            cmd=[sys.executable,'workflow.py',str(job),'--db',str(db),'--instruction',str(inst)]
            summary=json.loads(subprocess.check_output(cmd+['--brief']))
            saved=json.loads(subprocess.check_output(cmd+['--approve',summary['plan']]))
            self.assertEqual(saved['status'],'registered')
