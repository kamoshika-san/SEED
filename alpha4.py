"""Local alpha 4 cycle for a trusted, single-writer Knowledge database.

Contract: nonnegative integer n, known divisor d, increment the quotient
exactly when the remainder reaches a fixed threshold in 1..d. The caller
must establish this assumption. A returned candidate still needs approval.
"""
from functools import lru_cache
from library import build, snapshot, encode, digest

SIG = [["Yen"], "Yen"]


@lru_cache(maxsize=256)
def _graph(d, t):
    return snapshot(build(f"def f(n): return (n+{d-t})//{d}"), "f")


def _value(n, d, t):
    q, r = divmod(n, d)
    return q + int(r >= t)


def resolve(ku, scope, d, observations, ask, *, budget=8, mode="cycle"):
    """ask(n) returns an independently specified integer or None. No network here.

    binary never searches, memory searches without conflict history, cycle
    also uses prior mismatches to select probes. Edge tries the lowest boundary. Reserve the a4_ namespace.
    """
    if (not isinstance(scope, str) or not scope.strip() or len(scope)>200
            or type(d) is not int or not 2 <= d <= 64
            or type(budget) is not int or not 0 <= budget <= 32
            or mode not in ("binary", "memory", "edge", "cycle")
            or not isinstance(observations, dict) or not 1 <= len(observations) <= 32
            or any(type(v) is not int or v < 0 for pair in observations.items() for v in pair)):
        raise ValueError("invalid threshold request")
    contract = f"alpha4/threshold/{d}"
    key = digest([scope, contract])
    db = ku.db
    db.execute("""CREATE TABLE IF NOT EXISTS a4_conflicts(
        domain TEXT, candidate TEXT, residue INTEGER,
        PRIMARY KEY(domain,candidate,residue))""")
    tests = [[[n], y] for n, y in sorted(observations.items())]
    base = min(observations)//d*d
    possible = [t for t in range(1, d+1)
                if all(_value(n,d,t)==y for n,y in observations.items())]
    log = dict(questions=[], searches=0, history_probes=0, rejected=0)

    def stop(reason):
        return dict(status="deferred", reason=reason, **log)

    if not possible:
        return stop("inconsistent")
    # Only admit exact known graphs. Matching examples alone is insufficient.
    shapes = {encode(_graph(d,t)["graph"]): t for t in possible}
    while True:
        hits = {}
        if mode != "binary":
            result = ku.search(dict(scope=scope, contract=contract, signature=SIG,
                                    examples=tests), level=3, limit=20)
            log["searches"] += 1
            if result["status"] == "incomplete":
                return stop("incomplete")
            for item in result["items"]:
                t = shapes.get(encode(item["graph"]))
                if t in possible:
                    hits[item["id"]] = t
        if len(possible) == 1:
            break
        if len(log["questions"]) >= budget:
            return stop("budget")
        lo, hi = possible[0], possible[-1]
        r = (lo+hi)//2
        if len(hits) == 1:
            t = next(iter(hits.values()))
            r = min(t, hi-1)
        elif mode == "edge" and len(set(hits.values())) > 1:
            r = min(hits.values())
        elif mode == "cycle" and len(set(hits.values())) > 1:
            # Replay the location only, never a past expected output.
            prior = {residue for uid, residue in db.execute(
                "SELECT candidate,residue FROM a4_conflicts WHERE domain=?", (key,))
                if uid in hits and min(hits.values()) <= residue < max(hits.values())}
            if prior:
                r = min(prior, key=lambda i: (abs(i-r), i))
                log["history_probes"] += 1
        n = base+r
        y = ask(n)
        log["questions"].append([n,y])
        if y is None:
            return stop("unknown")
        if type(y) is not int or y < 0:
            return stop("invalid")
        possible = [t for t in possible if _value(n,d,t)==y]
        if not possible:
            return stop("inconsistent")
        tests.append([[n],y])
        rejected = [uid for uid, t in hits.items() if t not in possible]
        log["rejected"] += len(rejected)
        if mode == "cycle" and rejected:
            with db:
                db.executemany("INSERT OR IGNORE INTO a4_conflicts VALUES(?,?,?)",
                               [(key,uid,r) for uid in rejected])

    t, = possible
    if hits:
        uid = min(hits)
        if not ku.check(uid)["ok"]:
            return stop("regression")
        action = "reuse"
    else:
        name = f"a4_{key[7:31]}_{t}"
        if ku.history(name):
            return stop("review")
        saved = ku.lib.save(name, _graph(d,t), SIG)
        unit = ku.put(dict(schema="seed-ku-1", name=name,
                           implementation=f"{name}@{saved['version']}", scope=scope,
                           contract=contract, meaning=f"余り{t}以上で切上げ",
                           tests=tests, provenance="alpha4:threshold"))
        uid, action = unit["id"], "generated"
    return dict(status="candidate", id=uid, action=action, **log)
