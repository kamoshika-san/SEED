import unittest
from itertools import permutations
from policies import Adaptive, fixed, similarity, prompt
from measure import study,predict,metrics


class NeedTests(unittest.TestCase):
    def test_labels(self):
        cases,rows = study()
        self.assertEqual(len(rows),24)
        self.assertEqual(sum(r['label'] for r in rows),12)
        self.assertEqual(len(set(t for k,y,t in cases)),24)

    def test_fixed(self):
        self.assertFalse(fixed('従来のルールを廃止'))
        self.assertTrue(fixed('従来通り'))

    def test_concepts(self):
        self.assertEqual(similarity('運賃','配送料'),1)
        self.assertEqual(similarity('運賃','引当'),0)
        self.assertEqual(similarity('',''),0)

    def test_updates(self):
        learner = Adaptive()
        self.assertEqual(learner.predict((0,1)),0)
        learner.update((0,1),1)
        self.assertEqual(learner.predict((0,1)),1)
        learner.update((0,1),0)
        self.assertEqual(learner.predict((0,1)),0)

    def test_no_future(self):
        _,rows = study()
        original = predict(rows,range(4))
        for end in range(1,5):
            changed = [dict(r,label=1-r['label']) if i>=(end-1)*6 else r
                       for i,r in enumerate(rows)]
            self.assertEqual(original[:6*end],predict(changed,range(4))[:6*end])

    def test_prior_feedback_only(self):
        rows = [dict(pair=(0,1),label=1)]*24
        self.assertEqual(predict(rows,range(4)),[0]*6+[1]*18)

    def test_confusion(self):
        _,rows = study()
        for order in permutations(range(4)):
            r = metrics(rows,predict(rows,order))
            self.assertEqual(r['requests'],12-len(r['missed'])+len(r['extra']))
            self.assertEqual(r['correct']+r['loss']['1'],24)


if __name__=='__main__':
    unittest.main()
