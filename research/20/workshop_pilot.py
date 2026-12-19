"""β1 offline behavior probe; no model, customer records, or production writes."""
from collections import Counter
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from knowledge import Knowledge
from library import build, snapshot

SIG = [["Units", "Units", "UnitYen", "UnitYen"], "Yen"]
PUBLIC = [[[3, 0, 2100, 1800], 6300], [[2, 0, 4000, 0], 8000]]
TARGET = "split-v1"
# Identical source and metadata for all retrieval controls.
RULES = [
    ("quote_whole", "quote", "whole-order", "if k > 0:\n    return q*d\nreturn q*p"),
    ("quote_split", "quote", TARGET, "(q-k)*p+k*d"),
    ("sales_legacy", "sales", "legacy-uniform", "q*p"),
    ("sales_whole", "sales", "whole-order", "if k > 0:\n    return q*d\nreturn q*p"),
    ("sales_split", "sales", TARGET, "(q-k)*p+k*d"),
    ("sales_failed", "sales", TARGET, "q*p"),
]


class Ledger:
    """Common application host. All input prices are sale-time snapshots."""
    def __init__(self, price):
        self.price = price
        self.stock = {"standard": 8, "framed": 5}
        self.rows = {}

    def add(self, raw, _tab_label):
        r = deepcopy(raw)
        try:
            day = date.fromisoformat(r.get("date", ""))
        except (TypeError, ValueError):
            return "unassigned"
        if day.isoformat() != r["date"]:
            return "unassigned"
        if r.get("scope") != "product":
            return "out_of_scope"
        q, k, p = r["units"], r.get("discounted", 0), r["price"]
        d, cost = r.get("discount"), r.get("cost")
        sku, ident = r["sku"], r["id"]
        if (any(type(x) is not int or x < 0 for x in (q, k, p))
                or q == 0 or k > q or (k > 0 and d is None)
                or any(x is not None and (type(x) is not int or x < 0) for x in (d, cost))
                or sku not in self.stock or not isinstance(ident, str) or not ident):
            return "invalid"
        # The tab label is not the date; explicit data is authoritative.
        record = (day.isoformat(), sku, q, k, p, d, cost)
        if ident in self.rows:
            return "duplicate" if self.rows[ident][0] == record else "conflict"
        if q > self.stock[sku]:
            return "insufficient"
        revenue = self.price(q, k, p, d or 0)
        self.rows[ident] = (record, revenue, None if cost is None else revenue - cost*q)
        self.stock[sku] -= q
        return "inserted"

    def totals(self):
        revenue = sum(v[1] for v in self.rows.values())
        profits = [v[2] for v in self.rows.values()]
        return revenue, None if None in profits else sum(profits)


def evaluate_host(price):
    a = dict(id="A", sku="standard", scope="product", date="2030-04-24",
             units=3, discounted=1, price=2100, discount=1800, cost=800)
    b = dict(id="B", sku="framed", scope="product", date="2030-04-24", units=2, price=4000)
    l = Ledger(price)
    result = {}
    result["legacy"] = l.add(b, "2029") == "inserted" and l.totals() == (8000, None)
    result["mixed"] = l.add(a, "2029") == "inserted" and l.rows["A"][1:] == (6000, 3600)
    result["stock"] = l.stock == {"standard": 5, "framed": 3}
    result["totals"] = l.totals() == (14000, None)
    result["explicit_date"] = l.rows["A"][0][0] == "2030-04-24"
    result["duplicate"] = l.add(dict(a), "2031") == "duplicate"
    result["conflict"] = l.add(dict(a, discount=1700), "2030") == "conflict"
    result["invalid_count"] = l.add(dict(a, id="C", discounted=4), "2030") == "invalid"
    result["missing_discount"] = l.add(dict(a, id="C", discount=None), "2030") == "invalid"
    result["missing_date"] = l.add(dict(a, id="C", date=None), "2030") == "unassigned"
    result["scope"] = l.add(dict(a, id="C", scope="booth"), "2030") == "out_of_scope"
    result["excess_stock"] = l.add(dict(b, id="C", units=4), "2030") == "insufficient"
    result["unchanged"] = l.stock == {"standard": 5, "framed": 3} and len(l.rows) == 2
    result["new_price"] = l.add(dict(a, id="C", price=2300), "2030") == "inserted" and l.rows["C"][1:] == (6400, 4000)
    result["historical_price"] = l.rows["A"][1:] == (6000, 3600)
    result["zero_discount"] = price(3, 0, 2100, 1800) == 6300
    result["all_discount"] = price(3, 3, 2100, 1800) == 5400
    return result


def source(body):
    if not body.startswith("if "):
        body = "return " + body
    return "def f(q,k,p,d):\n" + "\n".join("    " + line for line in body.splitlines())


def fn_for(expr):
    # Source is exclusively the fixture above; never compile untrusted input.
    namespace = {}
    exec(source(expr), {}, namespace)
    return namespace["f"]


def query(scope, contract, pin=None):
    q = dict(scope=scope, contract=contract, signature=SIG, examples=PUBLIC)
    if pin is not None:
        q["pin"] = pin
    return q


def got_one(ku, q):
    out = ku.search(q, level=1)
    assert out["status"] == "candidate", out
    return out["items"][0]


def exercise(path):
    ku = Knowledge(path)
    parts = []
    try:
        for name, scope, contract, expr in RULES:
            if name == "sales_split":
                assert ku.search(query("sales", TARGET))["status"] == "none"
            fn = fn_for(expr)
            obj = ku.lib.save(name, snapshot(build(source(expr)), "f"), SIG)
            unit = ku.put(dict(schema="seed-ku-1", name=name,
                               implementation=f"{name}@{obj['version']}", scope=scope,
                               contract=contract, meaning=name, tests=PUBLIC, provenance="synthetic-β1"))
            failed = name == "sales_failed"
            if failed:
                assert not ku.check(unit["id"], [[[3, 1, 2100, 1800], 6000]])["ok"]
            parts.append(dict(name=name, scope=scope, contract=contract, fn=fn, tested=not failed, **unit))
    finally:
        ku.close()

    ku = Knowledge(path)
    try:
        def eligible(scope, contract):
            return [p for p in parts if p["scope"] == scope and p["contract"] == contract
                    and p["tested"] and all(p["fn"](*args) == y for args, y in PUBLIC)]
        baseline, = eligible("sales", TARGET)
        selected = got_one(ku, query("sales", TARGET))
        earlier = got_one(ku, query("quote", TARGET))
        assert selected["id"] == baseline["id"]
        assert ku.show(earlier["id"])["unit"]["implementation"]["id"] == ku.show(selected["id"])["unit"]["implementation"]["id"]
        assert ku.search(query("sales", TARGET, "sales_failed@1"))["status"] == "none"
        assert ku.search(query("sales", TARGET, "quote_split@1"))["status"] == "none"
        assert ku.search(query("sales", "missing"))["status"] == "none"
        def seed_price(*args):
            return ku.invoke(selected["id"], list(args))["value"]
        # Deterministic differential check, not held-out model development.
        price_rng = random.Random(701)
        for _ in range(128):
            q = price_rng.randint(1, 20)
            k = price_rng.randint(0, q)
            p = price_rng.randint(1, 9000)
            d = price_rng.randint(0, p)
            expected = sum(d if i < k else p for i in range(q))
            assert seed_price(q,k,p,d) == baseline["fn"](q,k,p,d) == expected
        # Ordinary Python with the same filter/evidence; same shared ledger.
        outcomes = {"python_direct": evaluate_host(lambda q,k,p,d: sum([p]*(q-k)+[d]*k)),
                    "python_filtered": evaluate_host(baseline["fn"]),
                    "seed": evaluate_host(seed_price)}
        assert all(len(v) == 17 and all(v.values()) for v in outcomes.values()), outcomes
        # Diagnostic only: synthetic candidate-order perturbations. These are
        # not model choices or independent statistical observations.
        weak = Counter()
        for seed in range(60):
            offered = parts.copy()
            random.Random(seed).shuffle(offered)
            first = next(p for p in offered if all(p["fn"](*args) == y for args, y in PUBLIC))
            weak["wrong_id"] += first["id"] != baseline["id"]
            weak["wrong_money"] += first["fn"](3, 1, 2100, 1800) != 6000
        return dict(host_checks={k: sum(v.values()) for k,v in outcomes.items()},
                    selected_ref=selected["ref"], shared_implementation=True,
                    differential_inputs=128,
                    rejected_queries=3, weak_first_match=dict(weak, orders=60),
                    provider_usage=None, human_interventions=None)
    finally:
        ku.close()


def main():
    with TemporaryDirectory() as t:
        print(json.dumps(exercise(Path(t)/"fixture.db"), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
