import unittest
import test_knowledge as base
from ku_search import search


class SearchTests(unittest.TestCase):
    setUp = base.KnowledgeTests.setUp

    def test_levels(self):
        self.ku.put(self.spec)
        self.assertEqual(search(self.ku, base.SIG, level=0), [])
        rows = [search(self.ku, base.SIG, level=i)[0] for i in range(1,5)]
        self.assertEqual(set(rows[0]), {"ref","id","status","signature"})
        for i,key in enumerate(("meaning","graph","evidence"),1):
            self.assertNotIn(key,rows[i-1])
            self.assertIn(key,rows[i])
        self.assertEqual(len(self.ku.evidence("packs")),1)

    def test_scope_and_types(self):
        self.ku.put(self.spec)
        self.assertFalse(search(self.ku, [["PackSize","Quantity"],"Packs"]))
        self.assertFalse(search(self.ku, base.SIG, scope="袋"))
        self.assertTrue(search(self.ku, base.SIG, scope=self.spec["scope"]))

    def test_versions(self):
        old = self.ku.put(self.spec)
        self.ku.put(dict(self.spec, scope="new"))
        self.assertEqual(search(self.ku, base.SIG)[0]["ref"], "packs@2")
        self.assertEqual(search(self.ku, base.SIG, ref=old["id"])[0]["ref"], "packs@1")

    def test_review(self):
        self.ku.put(self.spec)
        self.ku.check("packs", [[[11,10],3]])
        self.assertFalse(search(self.ku, base.SIG))
        self.assertEqual(search(self.ku, base.SIG, include_review=True)[0]["status"], "review_required")

    def test_dependencies(self):
        graph = base.build("def plus(a,b): return a+b\ndef calc(n,s): return (plus(n,s)-1)//s")
        self.ku.lib.save("calc", base.snapshot(graph,"calc"),base.SIG)
        self.ku.put(dict(self.spec,implementation="calc@1"))
        dep = self.ku.show("packs")["unit"]["dependencies"]["f1"]
        self.assertTrue(search(self.ku, base.SIG, dependencies=[dep]))
        self.assertFalse(search(self.ku, base.SIG, dependencies=[dep,"sha256:"+"0"*64]))

    def test_limit(self):
        for name in ("z","a"):
            self.ku.put(dict(self.spec,name=name))
        self.assertEqual([r["ref"] for r in search(self.ku,base.SIG,limit=1)],["a@1"])
        for opts in (dict(level=5),dict(limit=0),dict(scope="")):
            with self.assertRaises(ValueError):
                search(self.ku,base.SIG,**opts)
