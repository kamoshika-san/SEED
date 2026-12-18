from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from alpha4 import resolve, SIG
from knowledge import Knowledge
from library import build, snapshot


class CycleTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"cycle.db"
        self.ku = Knowledge(self.path)
        self.addCleanup(lambda: self.ku.close())

    def solve(self, t, scope="A", **opts):
        return resolve(self.ku, scope, 8, {80:10,81:10,87:11},
                       lambda n: n//8+int(n%8>=t), **opts)

    def test_history_survives_restart_without_poisoning(self):
        a = self.solve(2)
        b = self.solve(7)
        self.assertEqual(b["rejected"], 1)
        self.ku.close()
        self.ku = Knowledge(self.path)
        for original, t in [(a,2),(b,7)]:
            result = self.solve(t)
            self.assertEqual(result["action"], "reuse")
            self.assertEqual(result["id"], original["id"])
            self.assertEqual(result["history_probes"], 1)
            self.assertEqual(result["questions"][0], [82, 10+int(t==2)])
        self.assertEqual(self.solve(2, scope="B")["action"], "generated")

    def test_unknown_budget_and_contradiction(self):
        self.assertEqual(self.solve(2, budget=0)["reason"], "budget")
        for answer, reason in [(None,"unknown"), (True,"invalid"), (99,"inconsistent")]:
            row = resolve(self.ku, "A", 8, {80:10}, lambda n: answer)
            self.assertEqual(row["reason"], reason)
        self.assertEqual(self.ku.search(dict(scope="A", signature=SIG))["status"], "none")

    def test_failed_version_not_replaced(self):
        uid = self.solve(2)["id"]
        self.assertFalse(self.ku.check(uid, [[[82],10]])["ok"])
        self.assertEqual(self.solve(2)["reason"], "review")

    def test_matching_examples_are_insufficient(self):
        # Correct on the observed decade only. Even the contract string matches.
        src = "def trap(n):\n    if n>=80:\n        return (n+6)//8\n    return 0"
        self.ku.lib.save("trap",snapshot(build(src),"trap"),SIG)
        self.ku.put(dict(schema="seed-ku-1",name="trap",implementation="trap@1",
                         scope="A",contract="alpha4/threshold/8",meaning="test",
                         tests=[[[80],10]],provenance="fixture"))
        result = self.solve(2)
        self.assertEqual(result["action"], "generated")
        self.assertEqual(self.ku.invoke(result["id"],[2])["value"], 1)

    def test_all_thresholds(self):
        for t in range(1,9):
            result = resolve(self.ku, "A", 8, {80:10}, lambda n: (n+8-t)//8)
            self.assertEqual(result["status"], "candidate")
            for n in range(16):
                self.assertEqual(self.ku.invoke(result["id"],[n])["value"], (n+8-t)//8)

    def test_invalid(self):
        for d in (True,1,65):
            with self.assertRaises(ValueError):
                resolve(self.ku, "A", d, {80:10}, None)
