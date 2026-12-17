import unittest
from study import grid, SMOKE, errors, failed, start
from replay import grade,measure


class RoutingTests(unittest.TestCase):
    def test_no_leak(self):
        for k in SMOKE:
            self.assertNotIn(SMOKE[k],set(grid(k)))
        for batch in 'XY':
            self.assertEqual(start(batch+'A'),start(batch+'C'))

    def test_missed_old_rule(self):
        reply = {'A':'17+max(3,up(t,8))*r','B':'1+up(n+2,s)','C':'p+q+(p+q)//10'}
        self.assertEqual(failed('YC',reply),'')
        self.assertGreater(errors('YC','A',reply['A']),0)
        self.assertGreater(errors('YC','B',reply['B']),0)

    def test_invalid(self):
        self.assertEqual(errors('YA','A','x.__class__'),1070)
        self.assertEqual(errors('XA','C','1//0'),1070)
        with self.assertRaises(ValueError):
            grade('YD',['GET A'])

    def test_replay(self):
        results = measure()
        self.assertEqual(results['runs']['YD']['lookup'],'ABC')
        self.assertEqual(results['runs']['YC']['repair'],'AB')
        self.assertEqual(results['runs']['XD']['lookup'],'')
        for arm,r in results['totals'].items():
            self.assertEqual(r['passed'],4 if arm=='A' else 6)
            self.assertEqual(r['total'],r['input']+r['output'])
            self.assertEqual(r['resent']==r['total'],arm=='B')


if __name__=='__main__':
    unittest.main()
