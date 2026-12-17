import unittest
from library import Library, build, snapshot
from local_first import resolve


class LocalFirst(unittest.TestCase):
    def setUp(self):
        self.lib = Library(':memory:')
        self.addCleanup(self.lib.db.close)
        self.job = dict(schema='seed-job-1', name='answer', examples=[[[1],2],[[3],4]], checks=[[[9],10]])

    def add(self, src):
        for name in (g := build(src)):
            self.lib.save(name, snapshot(g,name))

    def test_local_never_requests_or_writes(self):
        self.add('def inc(x): return x+1')
        for mode in ('seed','python'):
            report, fn = resolve(self.lib,self.job,backend=mode,fallback=self.fail)
            self.assertEqual(report['requests'],0)
            self.assertEqual(fn(12),13)
        self.assertFalse(self.lib.history('answer'))

    def test_one_request_without_checks(self):
        seen = []
        def fallback(req):
            seen.append(req)
            return lambda x:x+1
        report, fn = resolve(self.lib,self.job,fallback=fallback)
        self.assertEqual(report['requests'],1)
        self.assertEqual(seen,[dict(name='answer',examples=self.job['examples'])])
        self.assertEqual(fn(10),11)

    def test_failed_callback_result(self):
        report, fn = resolve(self.lib,self.job,fallback=lambda req:lambda x: x+1 if x!=9 else 0)
        self.assertEqual(report['status'],'rejected')
        self.assertIsNone(fn)

    def test_ambiguous(self):
        self.add('def a(x): return x+1\ndef b(x): return 1+x')
        report, fn = resolve(self.lib,self.job,fallback=self.fail)
        self.assertEqual(report['status'],'ambiguous')
        self.assertIsNone(fn)

    def test_boundary_counterexample(self):
        self.add('def days(h): return h//24')
        job = dict(self.job,examples=[[[24],1],[[48],2]],checks=[[[0],0],[[25],2]])
        report, fn = resolve(self.lib,job,fallback=self.fail)
        self.assertEqual(report['status'],'rejected')
        self.assertIsNone(fn)

    def test_budget(self):
        self.add('def f(x):\n while True: x=x+1')
        report, fn = resolve(self.lib,dict(self.job,limits={'steps':5}),fallback=self.fail)
        self.assertEqual(report['status'],'incomplete')
        self.assertIsNone(fn)

    def test_unsupported_native(self):
        self.add('def inc(x):\n y=x+1\n return y')
        report, fn = resolve(self.lib,self.job,backend='python',fallback=self.fail)
        self.assertEqual(report['status'],'unsupported')
        self.assertIsNone(fn)

    def test_pin(self):
        self.add('def inc(x): return x+1')
        _, fn = resolve(self.lib,self.job,backend='python')
        self.add('def inc(x): return x+2')
        self.assertEqual(fn(7),8)

    def test_strict_bool(self):
        job = dict(self.job,examples=[[[0],1]])
        report,fn = resolve(self.lib,job,fallback=lambda req:lambda x:True)
        self.assertEqual(report['status'],'rejected')
        self.assertIsNone(fn)
