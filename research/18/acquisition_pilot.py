"""Run python research/18/acquisition_pilot.py with tiktoken 0.14.0.

transfer_pilot の保留10件を、非負整数 n、既知の分母 d、商に依存しない
単一の切上げ境界 t (1..d) という追加前提の下で解く。前提は人が指定。
初回の観測を引き継ぎ、2回目は入力を2dずらして同じ仕様を再依頼。
追加質問だけを数える。期待値は仕様関数が返す。実AI・人間の介入、
初期例、前段の検出、登録、検索、実行、保留後のコストは集計外。

初回→再依頼の追加質問数（各群10件）。全条件で各回10正解。
                      前回の保留群   探索的追試（端の境界）
二分探索                  27→27           37→37
中央に近い順              10→10           70→70
記憶＋二分探索            27→10           42→20
記憶＋中央に近い順        10→10           75→20

記憶ありは同じ一時DBを開き直し、2回目は各10件を再利用。
毎回生成する条件も同じ登録と実行検証を通し検索を省く。追試は
t=2,d-1 の順で各分母を処理。最初の3例が同じで、初回は先に
登録した部品が次の仕様に合わず計5問増えた。再依頼時は追加回答
ごとに再検索して曖昧さを解消。追試の記憶＋二分探索は通算62問、
二分探索は74問。bodyは質問と回答の本文のみ（o200k_base）。
全て生成元が既知の閉じたDBで実施。異なる関数族や初見仕様での
成功、SEED固有の効果、API総使用量の削減は示していない。
"""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from transfer_pilot import (Knowledge, SIG, TEST, build, encode, fit, history,
                            oracle, probe, select, size, snapshot, table)


def deferred_cases():
    model = fit(list(history()) + list(history("early")))
    for d in TEST:
        rows = table(d)
        for task in ("down", "early"):
            ref, questions = select(rows, d, task)
            n = probe("learned", model, ref, questions, d)
            assert n is not None and rows[ref][n] != oracle(d, task, n)
            inputs = [10*d, 10*d+1, 11*d-1, *(x for x, _ in questions), n]
            yield d, task, inputs


def predict(d, t, n):
    return (n+d-t)//d


def acquire(ku, d, observed, ask, policy, stats):
    # Neither the target name nor the scoring function enters this search.
    possible = [t for t in range(1, d+1)
                if all(predict(d, t, n) == y for n, y in observed.items())]
    if not possible:
        return None
    tests = [[[n], y] for n, y in observed.items()]
    scope = f"見積/d{d}"
    base = min(observed)//d*d
    while True:
        hit = None
        if policy in ("memory", "hybrid"):
            result = ku.search(dict(scope=scope, signature=SIG, examples=tests))
            if result["status"] == "candidate":
                hit = result["items"][0]["ref"]
        if len(possible) == 1:
            break
        lo, hi = possible[0], possible[-1]
        if hit:
            # Try a boundary of the retrieved function, never trust its ID.
            r = next((i for i in range(lo, hi)
                      if ku.invoke(hit, [base+i])["value"] > base//d), hi)
            r = min(r, hi-1)
        elif policy in ("near", "hybrid"):
            r = min(range(lo, hi), key=lambda x: abs(x-d//2))
        else:
            r = (lo+hi)//2
        n = base+r
        y = ask(n)
        stats["questions"] += 1
        stats["body"] += size(f"{n}円を{d}で割ると何円？") + size(str(y))
        if y is None:
            return None
        tests.append([[n], y])
        possible = [t for t in possible if predict(d, t, n) == y]
        if not possible:
            return None
    t, = possible
    if hit:
        stats["reuse"] += 1
        return hit
    name = f"round_{d}_{t}"
    src = f"def {name}(n): return (n+{d-t})//{d}"
    ku.lib.save(name, snapshot(build(src), name), SIG)
    unit = ku.put(dict(schema="seed-ku-1", name=name, implementation=name+"@1",
                       scope=scope, meaning=f"余り{t}以上で切上げ", tests=tests,
                       provenance="acquisition_pilot"))
    stats["generated"] += 1
    return unit["ref"]


def run(cases, path, policy, shift):
    stats = Counter()
    db = Knowledge(path)
    try:
        for d, task, inputs in cases:
            def answer(n):
                return oracle(d, task, n) if isinstance(task, str) else n//d + int(n%d >= task)
            seen = {n+shift*d: answer(n+shift*d) for n in inputs}
            ref = acquire(db, d, seen, answer, policy, stats)
            if ref is None:
                stats["defer"] += 1
            else:
                # Holdout, never used for generation or feedback.
                ok = all(db.invoke(ref, [n])["value"] == answer(n) for n in range(8*d))
                stats["pass" if ok else "wrong"] += 1
    finally:
        db.close()
    return stats


def checks():
    db = Knowledge(":memory:")
    try:
        # No response or contradictory evidence must not produce a KU.
        stats = Counter()
        assert acquire(db, 8, {80: 10}, lambda n: None, "memory", stats) is None
        assert acquire(db, 8, {81: 11, 82: 10}, None, "memory", stats) is None
        assert db.search(dict(signature=SIG, scope="見積/d8"))["status"] == "none"
        # A stored threshold matching the initial examples may still be wrong.
        for t in (5, 6):
            ref = acquire(db, 8, {80: 10, 84: 10, 87: 11},
                          lambda n: predict(8, t, n), "memory", stats)
            assert db.invoke(ref, [85])["value"] == predict(8, t, 85)
        assert stats["generated"] == 2 and not stats["reuse"]
    finally:
        db.close()


def main():
    checks()
    cases = list(deferred_cases())
    assert len(cases) == 10
    # Exploratory stress test; deliberately different initial evidence.
    far = [(d, t, [10*d, 10*d+1, 11*d-1]) for d in TEST for t in (2, d-1)]
    for label, batch in (("original", cases), ("far", far)):
        for policy in ("binary", "near", "memory", "hybrid"):
            with TemporaryDirectory() as tmp:
                persist = policy in ("memory", "hybrid")
                for shift in (0, 2):
                    path = str(Path(tmp)/"ku.db") if persist else ":memory:"
                    row = run(batch, path, policy, shift)
                    print(label, policy, shift, encode(row))
                    assert row["pass"] == 10
                    assert row["reuse"] == (10 if shift and persist else 0)


if __name__ == "__main__":
    main()
