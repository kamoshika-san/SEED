import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest

from library import Library, snapshot
from seed import build
from workflow import brief, develop


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.spec = dict(schema='seed-job-1', name='answer',
                         examples=[[[2], 4], [[4], 8]], checks=[[[7], 14]])

    def add(self, source):
        graph = build(source)
        for name in graph:
            self.lib.save(name, snapshot(graph, name))

    def test_reuse_approve_and_repeat(self):
        self.add('def twice(x): return x*2')
        found = develop(self.lib, self.spec)
        self.assertEqual(found['status'], 'candidate')
        self.assertFalse(self.lib.history('answer'))
        self.assertNotIn('trace', brief(found))
        self.assertEqual(brief(found)['plan'], found['plan'])
        self.assertEqual(develop(self.lib, self.spec, found['plan'])['status'], 'registered')
        self.assertTrue(develop(self.lib, self.spec, found['plan'])['saved']['existing'])

    def test_stale_approval(self):
        self.add('def twice(x): return x*2')
        found = develop(self.lib, self.spec)
        result = develop(self.lib, dict(self.spec, checks=[[[9],18]]), found['plan'])
        self.assertEqual(result['status'], 'approval_mismatch')
        self.assertFalse(self.lib.history('answer'))

    def test_no_overwrite(self):
        self.add('def twice(x): return x*2\ndef answer(x): return 71')
        found = develop(self.lib, self.spec)
        self.assertEqual(develop(self.lib, self.spec, found['plan'])['status'], 'name_conflict')
        self.assertEqual(len(self.lib.history('answer')),1)

    def test_synthesis(self):
        self.add('def twice(x): return 2*x\ndef plus(x): return x+1')
        spec = dict(self.spec, examples=[[[0],1],[[4],9]], checks=[[[7],15]])
        result = develop(self.lib, spec)
        self.assertEqual(result['status'], 'candidate')
        self.assertEqual([s['stage'] for s in result['trace']], ['find','synth','check'])
        self.assertEqual(develop(self.lib, spec, result['plan'])['status'], 'registered')

    def test_repair(self):
        self.add('def boxes(n,s): return (n+s+1)//s')
        spec = dict(self.spec, repair='boxes', examples=[[[21,10],3],[[30,10],3],[[31,10],4]],
                    checks=[[[20,10],2],[[1,1],1],[[0,3],0]])
        result = develop(self.lib, spec)
        self.assertEqual(result['status'], 'candidate')
        self.assertEqual(develop(self.lib, spec, result['plan'])['status'], 'registered')
        self.assertEqual(len(self.lib.history('boxes')),1)

    def test_checks_not_used_to_break_ties(self):
        self.add('def twice(x): return x*2\ndef square(x): return x*x')
        spec = dict(self.spec, examples=[[[2],4]])
        result = develop(self.lib, spec)
        self.assertEqual(result['status'], 'ambiguous')
        uid = self.lib.resolve('square')
        self.assertEqual(develop(self.lib, dict(spec, select=uid))['status'], 'rejected')

    def test_need_implementation_and_limit(self):
        self.assertEqual(develop(self.lib, self.spec)['status'], 'need_implementation')
        self.add('def busy(x):\n while True: x=0')
        self.assertEqual(develop(self.lib, dict(self.spec, limits={'steps':5}))['status'],
                         'incomplete')

    def test_validate_independent_suites(self):
        with self.assertRaises(ValueError):
            develop(self.lib, dict(self.spec, checks=[[[2],4]]))
        with self.assertRaises(ValueError):
            develop(self.lib, dict(self.spec, use=[5]))

    def test_cli_and_read_only_plan(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            db = p/'db.sqlite'
            subprocess.run(
                [sys.executable, 'library.py', '--db', str(db), 'add', 'materials.seed', 'bags'],
                check=True, capture_output=True)
            job = p/'job.json'
            job.write_text(json.dumps(dict(schema='seed-job-1', name='count',
                examples=[[[12,5],3],[[15,5],3]], checks=[[[0,10],0],[[11,5],3]])))
            cmd = [sys.executable, 'workflow.py', str(job), '--db', str(db)]
            output = json.loads(subprocess.check_output(cmd))
            self.assertEqual(output['status'], 'candidate')
            self.assertEqual(json.loads(subprocess.check_output(cmd+['--approve', output['plan']]))
                             ['status'], 'registered')
