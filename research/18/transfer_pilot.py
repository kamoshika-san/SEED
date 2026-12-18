"""Run python research/18/transfer_pilot.py (tiktoken 0.14.0).

料金 n/d 円を丸める。過去の誤採用の検査記録から追加質問の位置と
対象部品を学ぶ小規模な模擬実験。d は既知。規則の形式、部品の種類、
学習・評価用の仕様は人が指定。LLM・本番DB・実課金は使わない。

学習は d=10,6。公開3例に加え probe_pilot の識別質問を行い、その
最後の入力から、監査で不一致が見つかる最寄りの入力までの差を記録。
部品別に差=a*d+bを当てはめる。2点では直線の妥当性まで検証できない。
初回は五捨六入の失敗から偶数丸めに対して+dを得た。TESTの5分母で
登録4仕様、未登録2仕様を各1回評価。共通の識別質問は合計20回。

条件                     正解  誤採用  保留  追加質問  追加本文
なし                       20     10     0      0        0
一律+10                    20     10     0     20      240
一律+d                     20      5     5     20      240
偶数丸めのみ+d（手動）     20      5     5     10      120
履歴2件                    20      5     5     10      120
履歴4件（探索的追試）      20      0    10     20      240

追試では early の見逃しを見て左右両方向への探索を許し、TRAINで
四捨五入に対する-1を学習。別の4分母でも同じ6仕様で再確認した。
質問の回答は仕様関数から取得。判定は部品名に対応する数学的仕様で行う。
PythonとSEEDの候補出力表の一致を確認し共通の選択器を使用。追加本文は
質問・答えのみ(o200k_base)。過去の監査、登録、推論、保留後の費用は
含まない。課題は同族で、未知の種類の失敗への一般化は未検証。
"""
from collections import Counter
from fractions import Fraction

from probe_pilot import choose, plan
from selection_pilot import Knowledge, SIG, encode, size
from library import build, snapshot

TRAIN = (10, 6)
TEST = (8, 12, 16, 20, 24)
RECHECK = (14, 18, 22, 26)
NAMES = ("floor", "ceil", "up", "even")
# A control outside the training family starts rounding up one unit early.
TASKS = (*NAMES, "down", "early")


def oracle(d, task, n):
    q, r = divmod(n, d)
    return q + int({"floor": False, "ceil": r > 0, "up": 2*r >= d,
                    "even": 2*r > d or (2*r == d and q % 2 == 1),
                    "down": 2*r > d, "early": 2*r >= d-2}[task])


def table(d):
    domain = range(10*d, 12*d)
    expressions = ("n", f"n+{d-1}", f"n+{d//2}", f"n+{d//2-1}+n//{d}%2")
    ku = Knowledge(":memory:")
    try:
        python, seed = {}, {}
        for name, expr in zip(NAMES, expressions):
            src = f"def {name}(n): return ({expr})//{d}"
            ns = {}
            exec(src, ns)  # local integer constants and trusted fixtures only
            ku.lib.save(name, snapshot(build(src), name), SIG)
            unit = ku.put(dict(schema="seed-ku-1", name=name, implementation=name+"@1",
                               meaning=name, scope="見積", tests=[[[10*d], 10]],
                               provenance="transfer_pilot"))
            python[name] = {n: ns[name](n) for n in domain}
            seed[name] = {n: ku.invoke(unit["ref"], [n])["value"] for n in domain}
        assert python == seed
        return seed
    finally:
        ku.close()


def select(rows, d, task):
    initial = {n: oracle(d, task, n) for n in (10*d, 10*d+1, 11*d-1)}
    return choose(rows, rows, plan(rows), initial, lambda n: oracle(d, task, n), 3)


def history(task="down"):
    for d in TRAIN:
        rows = table(d)
        ref, questions = select(rows, d, task)
        anchor = questions[-1][0]
        # A prior audit supplies the nearest counterexample, if any.
        for n in sorted(rows[ref], key=lambda x: (abs(x-anchor), x)):
            if n == anchor:
                continue
            if rows[ref][n] != oracle(d, task, n):
                yield ref, d, n-anchor
                break


def fit(records):
    # Fit offset = slope * d + intercept per component, exact integer data.
    model = {}
    for name in sorted({r[0] for r in records}):
        points = sorted((d, gap) for ref, d, gap in records if ref == name)
        x, y = points[0]
        if len(set(d for d, _ in points)) < 2:
            continue
        z, w = points[-1]
        slope = Fraction(w-y, z-x)
        bias = y-slope*x
        if all(slope*d+bias == gap for d, gap in points):
            model[name] = (slope, bias)
    return model


def probe(policy, model, ref, questions, d):
    if not questions or policy == "none":
        return None
    anchor = questions[-1][0]
    if policy == "fixed":
        return anchor+10
    if policy == "period":
        return anchor+d
    if policy == "manual":
        return anchor+d if ref == "even" else None
    if policy == "learned" and ref in model:
        a, b = model[ref]
        offset = a*d+b
        if offset.denominator == 1 and offset != 0:
            return anchor+int(offset)
    return None


def evaluate(policy, model, cases):
    totals = Counter()
    for d, task, rows, ref, questions in cases:
        n = probe(policy, model, ref, questions, d)
        if n is not None:
            assert n in rows[ref] and n not in (10*d, 10*d+1, 11*d-1)
            y = oracle(d, task, n)
            totals["extra"] += 1
            totals["extra_body"] += size(f"{n}円を{d}で割ると何円？") + size(str(y))
            if rows[ref][n] != y:
                ref = None
        # Held-out inputs are scored only after the decision. No retry.
        if ref is None:
            totals["defer"] += 1
        elif all(oracle(d, ref, k) == oracle(d, task, k) for k in range(1, 8*d+1)):
            totals["pass"] += 1
        else:
            totals["wrong"] += 1
            totals["miss_"+task] += 1
    return totals


def main():
    assert set(TRAIN).isdisjoint(TEST)
    records = list(history())
    model = fit(records)
    print("audit", records, "model", model)
    assert fit(records[:1]) == {}
    assert fit(records + [("even", 14, 11)]) == {}
    cases = []
    for d in TEST:
        rows = table(d)
        for task in TASKS:
            cases.append((d, task, rows, *select(rows, d, task)))
    print("common questions", sum(len(case[-1]) for case in cases))
    results = {}
    for policy in ("none", "fixed", "period", "manual", "learned"):
        results[policy] = evaluate(policy, model, cases)
        print(policy, encode(results[policy]))
    # Exploratory second round after seeing the early misses. Reuse only
    # TRAIN denominators for fitting. TEST is no longer a fresh evaluation.
    more = list(history("early"))
    updated = fit(records + more)
    followup = evaluate("learned", updated, cases)
    print("follow-up", more, encode(followup))
    assert followup["wrong"] == 0 and followup["defer"] == 2*len(TEST)
    assert followup["pass"] == len(TEST)*len(NAMES)
    assert not set(RECHECK).intersection(TRAIN + TEST)
    fresh = []
    for d in RECHECK:
        rows = table(d)
        for task in TASKS:
            fresh.append((d, task, rows, *select(rows, d, task)))
    for stage, fitted in (("before", model), ("after", updated)):
        check = evaluate("learned", fitted, fresh)
        print("new denominators", stage, encode(check))
        assert check["wrong"] == (len(RECHECK) if stage == "before" else 0)
        assert check["pass"] == len(RECHECK)*len(NAMES)
    assert results["manual"] == results["learned"]
    assert results["learned"]["miss_early"] == len(TEST)
    assert results["learned"]["miss_down"] == 0
    assert all(c["pass"] == len(TEST)*len(NAMES) for c in results.values())


if __name__ == "__main__":
    main()
