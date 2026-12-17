from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from library import Library, snapshot
from seed import build, run
from workflow import develop


def obj(source,name='f'):
    return snapshot(build(source),name)


INC=obj('def f(x): return x+1')
INC_TWO=obj('def f(x): return x+2')
SIG=[['Count'],'Next']
OTHER=[['Yen'],'Gross']


class PersistentTypeTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path=Path(work.name)/'catalog.db'
        self.lib=Library(self.path)
        self.addCleanup(self.lib.db.close)

    def spec(self,**extra):
        return dict(schema='seed-job-1',name='answer',examples=[[[1],2],[[3],4]],
                    checks=[[[9],10]],types=dict(inputs=['Count'],output='Next'),**extra)

    def test_signatures_are_on_named_versions_not_content_ids(self):
        a=self.lib.save('count',INC,signature=SIG)
        b=self.lib.save('money',INC,signature=OTHER)
        self.assertEqual(a['id'],b['id'])
        self.assertEqual(self.lib.signature('count')['signature'],SIG)
        self.assertEqual(self.lib.signature('money@1')['signature'],OTHER)
        with self.assertRaises(ValueError):
            self.lib.signature(a['id'])
        with self.assertRaises(ValueError):
            self.lib.set_signature('count',OTHER)
        with self.assertRaises(ValueError):
            self.lib.set_signature('count@1',OTHER)
        self.assertEqual(self.lib.set_signature('count@1',SIG)['signature'],SIG)

    def test_atomic_invalid_signature(self):
        with self.assertRaises(ValueError):
            self.lib.save('wrong',INC,signature=[[],'Count'])
        self.assertFalse(self.lib.history('wrong'))
        self.lib.save('count',INC,signature=SIG)
        with self.assertRaises(ValueError):
            self.lib.save('count',INC_TWO,signature=[[],'Next'])
        self.assertEqual(len(self.lib.history('count')),1)
        self.assertEqual(self.lib.signature('count')['signature'],SIG)

    def test_new_untyped_version_not_backfilled_and_can_pin_old(self):
        self.lib.save('count',INC,signature=SIG)
        self.lib.save('count',INC_TWO)
        self.assertIsNone(self.lib.signature('count')['signature'])
        self.assertEqual(self.lib.signature('count@1')['signature'],SIG)
        self.assertEqual(develop(self.lib,self.spec())['status'],'need_signatures')
        with self.assertRaisesRegex(ValueError,'no saved signature'):
            develop(self.lib,self.spec(use=['count']))
        before=develop(self.lib,self.spec(use=['count@1']))
        self.assertEqual(before['status'],'candidate')
        self.assertEqual(run(self.lib.get('count@1')['graph'],'f0',[5])['value'],6)

    def test_reopen_existing_database_without_metadata_table(self):
        self.lib.save('count',INC)
        self.lib.db.execute('DROP TABLE signatures')
        self.lib.db.commit()
        other=Library(self.path)
        self.addCleanup(other.db.close)
        self.assertEqual(other.signature('count')['signature'],None)
        other.set_signature('count@1',SIG)
        self.assertEqual(other.signature('count')['signature'],SIG)

    def test_published_approval_ignores_own_saved_name_and_reuses_output_signature(self):
        self.lib.save('count',INC,signature=SIG)
        job=self.spec()
        plan=develop(self.lib,job)
        other=Library(self.path)
        self.addCleanup(other.db.close)
        self.assertEqual(develop(other,job,plan['plan'])['status'],'registered')
        self.assertEqual(develop(other,job,plan['plan'])['status'],'registered')
        self.assertEqual(other.signature('answer@1')['signature'],SIG)
        relaunch=develop(other,dict(job,name='next_job',use=['answer']))
        self.assertEqual(relaunch['status'],'candidate')

    def test_approval_rejects_changed_catalog_but_exact_pins_keep_working(self):
        self.lib.save('count',INC,signature=SIG)
        broad=develop(self.lib,self.spec())
        pinned=develop(self.lib,self.spec(use=['count@1']))
        self.lib.save('unrelated',INC,signature=OTHER)
        self.assertEqual(develop(self.lib,self.spec(),broad['plan'])['status'],'approval_mismatch')
        self.assertEqual(develop(self.lib,self.spec(use=['count@1']),pinned['plan'])['status'],
                         'registered')

    def test_signature_persists_when_registered_using_explicit_catalog(self):
        self.lib.save('count',INC)
        job=self.spec()
        job['types']['functions']={'count@1':SIG}
        plan=develop(self.lib,job)
        self.assertEqual(develop(self.lib,job,plan['plan'])['status'],'registered')
        self.assertEqual(self.lib.signature('answer@1')['signature'],SIG)
        self.assertIsNone(self.lib.signature('count@1')['signature'])

    def test_cli_export_import_and_tampering(self):
        work=self.path.parent
        bundle=work/'file.json'
        imported=work/'other.db'
        src=work/'functions.seed'
        src.write_text('def f(x): return x+1',encoding='utf8')
        def cli(db,*args,expect=True):
            p=subprocess.run([sys.executable,'library.py','--db',str(db),*map(str,args)],
                             capture_output=True,text=True)
            self.assertEqual(p.returncode,0 if expect else 1)
            return json.loads(p.stdout)
        cli(self.path,'add',src,'f','--signature',json.dumps(SIG))
        cli(self.path,'export','f@1',bundle)
        cli(imported,'import',bundle,'new')
        self.assertEqual(cli(imported,'signature','new')['signature'],SIG)
        payload=json.loads(bundle.read_text(encoding='utf8'))
        payload['signature']=OTHER
        bundle.write_text(json.dumps(payload),encoding='utf8')
        self.assertFalse(cli(imported,'import',bundle,'bad',expect=False)['ok'])

    def test_legacy_or_hash_export_does_not_invent_signatures(self):
        self.lib.save('count',INC,signature=SIG)
        uid=self.lib.resolve('count')
        bundle=self.path.parent/'by-id.json'
        subprocess.run([sys.executable,'library.py','--db',str(self.path),'export',uid,str(bundle)],
                       check=True,capture_output=True)
        data=json.loads(bundle.read_text(encoding='utf8'))
        self.assertNotIn('signature',data)
        self.assertEqual(set(data),{'id','object'})


if __name__=='__main__':
    unittest.main()
