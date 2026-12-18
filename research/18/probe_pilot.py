"""python research/18/probe_pilot.py (tiktoken 0.14.0 via selection_pilot).

有限個の信頼済み部品から、最悪時の追加質問数が最小になる入力を選ぶ。
対象は金額100〜119円。正解ラベル、部品名、意味、採点用の1〜80円は
質問の選択に使わない。旧版は仮説に含めるが採用しない。小規模な
全探索で、候補数に対し指数的に増え得る。実運用の検索機能には未接続。

同一の Python / SEED 部品を各80回評価し、出力表を作る。初期例は
100円だけ、または100,101,109円。登録4仕様を各1回、順列の水増しなし。
skip は質問なし、unknown は回答不能、oracle は仕様関数が回答。
通常時、3例で skip/unknown は2正解2保留。oracle は計2問で4正解。
1例ではまず105円を選び、次に106円または101円。各2問で全問正解。
更新失敗時はどちらの oracle 条件も3正解、旧版しか合わない1件は保留。
body は追加質問と回答のみの o200k_base 本文量。実AIの使用量や人の
介入回数は未測定。外部から期待値が得られるかどうかは別の課題。

3例で未登録の五捨六入を要求すると偶数丸めを誤採用。結果を見た後で
試した shift は最後の質問を10円ずらし、115円で不一致を検出し保留。
通常4仕様の質問は計2→4問、本文20→40。10円周期は人が指定しており、
未知の仕様全般への有効性は未検証。両系統の選択結果と質問列は同じ。
"""
from collections import Counter, defaultdict
from functools import lru_cache

from selection_pilot import Knowledge, RULES, SIG, catalog, encode, expected, size

DOMAIN = range(100, 120)


def plan(values):
    """Return (worst depth, next input). None depth means indistinguishable."""
    @lru_cache(None)
    def solve(pool):
        if len(pool) <= 1:
            return (0, None)
        choices = []
        for n in sorted(values[pool[0]]):
            groups = defaultdict(list)
            for r in pool:
                groups[values[r][n]].append(r)
            if len(groups) < 2:
                continue
            costs = [solve(tuple(group))[0] for group in groups.values()]
            if None not in costs:
                choices.append((1 + max(costs), n))
        return min(choices, default=(None, None))
    return solve


def choose(active, values, solve, examples, ask, budget):
    pool = tuple(sorted(r for r, row in values.items()
                        if all(row[n] == y for n, y in examples.items())))
    questions = []
    while pool and active.keys() & set(pool):
        if len(pool) == 1:
            return pool[0], questions
        _, n = solve(pool)
        if n is None or len(questions) >= budget:
            break
        y = ask(n)
        questions.append((n, y))
        if y is None:
            break
        pool = tuple(r for r in pool if values[r][n] == y)
    return None, questions


def experiment(active, values, initial, mode, rules):
    solve = plan(values)
    counts = Counter()
    traces = []
    for rule in rules:
        def target(n):
            return (n + 4) // 10 if rule == "五捨六入" else expected(rule, n)

        examples = {n: target(n) for n in initial}
        ask = target if mode != "unknown" else lambda n: None
        ref, questions = choose(active, values, solve, examples, ask,
                                0 if mode == "skip" else 3)
        # Exploratory follow-up after observing the missing-rule failure.
        # Shift the last diagnostic input by one 10-yen period if possible.
        if ref is not None and mode == "shift" and questions:
            n = questions[-1][0] + 10
            if n in DOMAIN and n not in examples and n not in dict(questions):
                y = ask(n)
                questions.append((n, y))
                if y is None or values[ref][n] != y:
                    ref = None
        if ref is None:
            outcome = "defer"
        else:
            assert ref in active
            outcome = "pass" if all(active[ref](n) == target(n) for n in range(1, 81)) else "wrong"
        counts[outcome] += 1
        counts["questions"] += len(questions)
        counts["max"] = max(counts["max"], len(questions))
        for n, y in questions:
            counts["body"] += size(f"{n}円の10%は何円？") + size("不明" if y is None else str(y))
        traces.append((rule, questions, ref, outcome))
    return counts, traces


def run(blocked):
    ku = Knowledge(":memory:")
    try:
        active, old, history = catalog(ku, blocked)
        found = ku.search(dict(scope="見積", signature=SIG))
        assert found["status"] != "incomplete"
        ids = {item["ref"] for item in found["items"]}
        assert ids == set(active) and ids.isdisjoint(old)
        py = {r: {n: history[r](n) for n in DOMAIN} for r in sorted(ids.union(old))}
        seed = {r: {n: ku.invoke(r, [n])["value"] for n in DOMAIN} for r in py}
        assert py == seed
        assert plan(seed)(tuple(sorted(seed))) == (2, 105)
        functions = {r: (lambda n, r=r: ku.invoke(r, [n])["value"]) for r in ids}
        for initial in ((100, 101, 109), (100,)):
            for mode in ("skip", "unknown", "oracle"):
                args = initial, mode, RULES
                c, traces = experiment(functions, seed, *args)
                assert (c, traces) == experiment(active, py, *args)
                print(blocked, len(initial), mode, encode(c), [q for _, q, _, _ in traces])
                assert c["wrong"] == 0
                if mode == "oracle":
                    assert c["pass"] == 4 - int(blocked)
                    assert c["questions"] == (2 if len(initial) == 3 else 8)
                else:
                    assert c["pass"] == (2 if len(initial) == 3 else 0)
        args = (100, 101, 109), "oracle", ["五捨六入"]
        c, traces = experiment(functions, seed, *args)
        assert (c, traces) == experiment(active, py, *args)
        print(blocked, "outside", traces)
        assert c["wrong"] == 1
        for rules in (RULES, ["五捨六入"]):
            args = (100, 101, 109), "shift", rules
            c, traces = experiment(functions, seed, *args)
            assert (c, traces) == experiment(active, py, *args)
            print(blocked, "shift", encode(c), traces)
            assert not c["wrong"]
            assert c["pass"] == (4 - int(blocked) if rules is RULES else 0)
    finally:
        ku.close()


def checks():
    rows = {"a": {1: 0}, "b": {1: 0}}
    assert plan(rows)(("a", "b")) == (None, None)
    assert choose({"a": None}, rows, plan(rows), {}, None, 1) == (None, [])
    rows["b"][1] = 1
    for answer in (1, 2, None):  # retired only, no match, unavailable
        assert choose({"a": None}, rows, plan(rows), {}, lambda n: answer, 1)[0] is None
    assert choose({"a": None}, rows, plan(rows), {}, None, 0) == (None, [])
    assert choose({"a": None}, rows, plan(rows), {1: 1}, None, 1) == (None, [])


if __name__ == "__main__":
    checks()
    run(False)
    run(True)
