"""Regression checks and a post-hoc compact-library ablation."""
import unittest
from unittest.mock import patch
import growth
from measure import measure


class GrowthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data,_ = measure()

    def test_controls(self):
        base = self.data['growth'][10]
        for size in (10,100,1000):
            self.assertEqual(self.data['control'][size],base)

    def test_cap(self):
        for size in (100,1000):
            original = self.data['growth'][size]
            self.assertEqual(original['errors']['F'],30)
            self.assertEqual(original['false_accepts'],1)
            self.assertEqual(original['passed'],6)
            fixed = self.data['extra'][size]
            self.assertEqual(fixed['passed'],7)
            self.assertEqual(fixed['false_accepts'],0)
            self.assertIn('F',fixed['requested'])
            self.assertEqual(fixed['autonomous'],original['autonomous'])

    def test_compact(self):
        parts = dict(enumerate(growth.PARTS.values(),1))
        with patch.object(growth,'PARTS',parts), patch.object(growth,'SIZES',(13,)):
            _,local,pending,_ = next(growth.stages(repeats=1))
        _,full,requests,_ = list(growth.stages(repeats=1))[-1]
        self.assertEqual(growth.prompt(pending),growth.prompt(requests))
        self.assertEqual(list(local),list(full))
        for k in local:
            self.assertEqual(growth.errors(k,local[k]),growth.errors(k,full[k]))

    def test_empty(self):
        base = self.data['growth'][0]
        self.assertIsNone(base['false_rate'])
        self.assertEqual(base['passed'],7)
        self.assertEqual(base['requested'],list(growth.SUITE))


if __name__=='__main__':
    unittest.main()
