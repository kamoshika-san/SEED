import unittest
from request_context import prepare


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(name='quote',examples=[[[4],6]],checks=[[[20],22]],
                        types=dict(inputs=['A'],output='C'))
        self.catalog = {
            'inc@1': ([['A'],'B'],'increment'),
            'step@1': ([['B'],'C'],'step'),
            'noise@1': ([['Z'],'C'],'unreachable'),
        }
        self.report = dict(name='quote',status='need_implementation',route='request')

    def test_scope(self):
        result = prepare(self.job,self.report,self.catalog)
        self.assertEqual(result,dict(name='quote',kind='implementation',examples=[[[4],6]],
                                     helpers={'inc@1':'increment','step@1':'step'}))
        result['examples'][0][0][0] = -1
        self.assertEqual(self.job['examples'][0][0],[4])

    def test_bound_and_pins(self):
        for changes in [dict(limits=dict(calls=1)),dict(use=['step@1']),
                        dict(types=dict(self.job['types'],functions={'step@1':[['B'],'C']}))]:
            result = prepare(dict(self.job,**changes),self.report,self.catalog)
            self.assertEqual(result['helpers'],{})

    def test_mismatched_signature(self):
        self.job['types']['functions'] = {'step@1':[['A'],'C']}
        with self.assertRaises(ValueError):
            prepare(self.job,self.report,self.catalog)

    def test_question(self):
        r = dict(name='quote',status='need_example',route='stop',
                 question=dict(args=[8],outputs=[9,10]))
        self.assertEqual(prepare(self.job,r,self.catalog),
                         dict(name='quote',kind='question',examples=[[[4],6]],args=[8],helpers={}))

    def test_local(self):
        r = dict(name='quote',status='candidate',route='local')
        self.assertIsNone(prepare(self.job,r,self.catalog))

    def test_failure(self):
        for status in ('ambiguous','incomplete','unsupported','rejected'):
            with self.assertRaises(ValueError):
                prepare(self.job,dict(name='quote',route='stop',status=status),self.catalog)

    def test_mismatch(self):
        with self.assertRaises(ValueError):
            prepare(self.job,dict(self.report,name='another'),self.catalog)
