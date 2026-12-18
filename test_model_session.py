import json
import unittest
import test_knowledge as base
from model_session import Session


class ModelTests(unittest.TestCase):
    setUp = base.KnowledgeTests.setUp

    def test_optional_search(self):
        self.ku.put(self.spec)
        query = dict(scope=self.spec["scope"], signature=base.SIG)
        def model(messages, cap):
            if len(messages) == 1:
                return dict(search=query, level=1), 10, 4
            result = json.loads(messages[-1]["content"])
            self.assertEqual(result["status"], "candidate")
            self.assertNotIn("tests", result["items"][0])
            self.assertEqual(cap, 6)
            return dict(answer=result["items"][0]["ref"]), 30, 5
        session = Session(model, lambda m: 10*len(m), 50, 20)
        result = session.run("袋数", self.ku.search)
        self.assertEqual((result["answer"],result["usage"]), ("packs@1",49))
        with self.assertRaises(RuntimeError):
            session.run("retry")

    def test_no_lookup(self):
        s = Session(lambda m,c: (dict(answer="ok"),2,1),lambda m:2,4,3)
        self.assertEqual(s.run("task",self.fail)["usage"],3)

    def test_budget(self):
        s = Session(self.fail,lambda m:5,5,3)
        self.assertEqual(s.run("task")["calls"],[])

    def test_denial(self):
        for callback, level in [(None,1),(self.fail,2),(self.fail,True)]:
            s = Session(lambda m,c:(dict(search={},level=level),1,1),lambda m:2,8,3)
            self.assertEqual(s.run("task",callback)["status"],"denied")

    def test_meter(self):
        for inp,out,status in [(None,1,"unmetered"),(True,1,"unmetered"),
                               (3,1,"bound_exceeded"),(1,4,"bound_exceeded")]:
            s = Session(lambda m,c: (dict(answer="ok"),inp,out),lambda m:2,5,3)
            r = s.run("task")
            self.assertEqual(r["status"],status)
            self.assertIsNone(r["answer"])

    def test_limit(self):
        model = lambda m,c:(dict(search={},level=1),1,1)
        s = Session(model,lambda m:2,8,3,turns=1)
        self.assertEqual(s.run("task",self.fail)["status"],"turn_limit")
        s = Session(model,lambda m:2,8,3)
        self.assertEqual(s.run("task",self.ku.search)["status"],"invalid_search")

    def test_adapter_error(self):
        def broken(m,c):
            raise TimeoutError()
        r = Session(broken,lambda m:2,8,3).run("task")
        self.assertEqual(r["status"],"adapter_error")
        self.assertIsNone(r["usage"])
