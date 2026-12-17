import unittest
from plan import ARMS, prompt
from replay import grade, verify, HELPERS, up
from oracle import cases


class PilotTests(unittest.TestCase):
    def test_fixtures(self):
        verify()
        self.assertEqual([len(list(cases(k))) for k in 'ABCD'],[1512,4032,648,2268])
        for arm in ARMS:
            common = [line for line in prompt(arm).splitlines()
                      if not line.startswith(('Legacy checks:', 'Legacy failures:'))]
            self.assertEqual(common,prompt('code').splitlines())

    def test_examples_of_prior_failures(self):
        self.assertEqual((up(61,60)*2,HELPERS['machine'](2,61)),(4,3))
        self.assertEqual((100*125//100,HELPERS['price'](100,2500)),(125,134))
        self.assertEqual((19+up(19*1000,10000),HELPERS['gross'](19,1000)),(21,20))

    def test_correct(self):
        for k,src in dict(A='machine(t,r)+up(t*(a-s),l)',
                          B='gross(price(c,m)-min(90,price(c,m)*d//10000),b)',
                          C='p+q+(p*b+5000)//10000+(q*b+5000)//10000',
                          D='up((n*u+f)*(10000+m),10000)').items():
            self.assertTrue(grade(k,src)['passed'])

    def test_rejects(self):
        for k,src in dict(A='machine(t,r)+t*up(a-s,l)',
                          B='gross(price(c,m)-price(c,m)*d//10000,b)',
                          C='gross(p+q,b)',D='price(n*u+f,m)').items():
            self.assertGreater(grade(k,src)['errors'],0)
        self.assertIsNone(grade('A','t.real')['errors'])
        self.assertIsNone(grade('B','price(c,m) if c else 0')['errors'])
        self.assertEqual(grade('C','1//0')['errors'],648)


if __name__=='__main__':
    unittest.main()
