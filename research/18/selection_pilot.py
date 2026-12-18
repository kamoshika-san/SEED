"""Run python research/18/selection_pilot.py with tiktoken 0.14.0.

見積金額 n 円の 10% を請求する部品の選択。固定応答の再生であり、
AI の正答率や API 使用量を測る実験ではない。各仕様で同じ候補を
全順列で提示する。first は意図的なストレス条件。次の候補を試す
たびに公開テストの失敗と会話全文を再送。unique は一意でなければ
保留。filter は同じ公開テストをローカルで先に実行し一意なら回答。
adaptive は候補が複数、または候補と同じ公開例に合う旧版がある
場合に限り、事前に用意した105円の例を追加して再検索する。
候補なしも保留。非公開採点は選択後のみで再試行には使わない。
入力・回答の本文だけを合計。事前登録、例の作成、推論、ローカル
実行、保留後の対応は含まない。成功数が異なる条件の総量に注意。

両系統で同じ結果。4仕様×24順列、更新失敗時は4仕様×6順列。
順列は独立した開発課題ではない。要求は例だけで示し、意味名は伏せた。
                           正解 / 誤採用 / 保留   初回 + 修正
通常 3例 filter              48      0     48    4944 + 0
通常 4例 first               96      0      0    6720 + 16224
通常 4例 filter              96      0      0    5280 + 0
通常 3例 adaptive            96      0      0    5040 + 0
更新失敗 3例 filter          18      6      0    1200 + 0
更新失敗 4例 filter          18      0      6    1284 + 0
更新失敗 3例 adaptive        18      0      6    1224 + 0

四捨五入の最新版を除外すると偶数丸めが一意に残り得る。旧版は
曖昧さの検知だけに使い、採用しない。追加例は各群の半数で使用。
105円は手選定。旧版のない欠落や未知の丸め規則に対する保証はない。
例を人に尋ねる必要があれば、この節約に追加費用と介入が生じる。
"""
from collections import Counter
from itertools import permutations
from pathlib import Path
import sys
import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from knowledge import Knowledge
from library import build, encode, snapshot

ENC = tiktoken.get_encoding("o200k_base")
SIG = [["Yen"], "Yen"]
# round half to even: use the parity of the integer part on ties.
RULES = {
    "切捨て": "n//10",
    "切上げ": "(n+9)//10",
    "四捨五入": "(n+5)//10",
    "偶数丸め": "(n+4+n//10%2)//10",
}


def expected(rule, n):
    q, r = divmod(n, 10)
    return q + int({"切捨て": False, "切上げ": r > 0, "四捨五入": r >= 5,
                    "偶数丸め": r > 5 or (r == 5 and q % 2 == 1)}[rule])


def catalog(ku, blocked):
    functions, latest, failed = {}, {}, set()
    for i, (rule, expr) in enumerate(RULES.items()):
        name = f"fee{i}"
        # When blocked, a bad update supersedes a correct version.
        for v, body in enumerate([expr] + (["n//10"] if blocked and i == 2 else []), 1):
            src = f"def {name}(n): return {body}"
            ns = {}
            exec(src, ns)  # only the hard-coded expressions above
            ref = f"{name}@{v}"
            functions[ref] = ns[name]
            latest[name] = ref
            ku.lib.save(name, snapshot(build(src), name), SIG)
            unit = ku.put(dict(schema="seed-ku-1", name=name, implementation=ref,
                               scope="見積", meaning=rule, tests=[[[100], 10]],
                               provenance="selection_pilot"))
            assert unit["ref"] == ref
            if v == 2:
                assert functions[ref](105) != 11 and not ku.check(ref, [[[105], 11]])["ok"]
                failed.add(ref)
    return ({r: functions[r] for r in latest.values() if r not in failed},
            sorted(set(functions) - set(latest.values())), functions)


def size(body):
    return len(ENC.encode(body))


def replay(order, tests, values, policy, rule):
    prompt = "10%の料金。公開例に合う候補IDを一つ返す。不明なら保留。" + encode([tests, order])
    counts = Counter(trials=1)
    for i, ref in enumerate(order or [None]):
        if policy != "first" and len(order) != 1:
            ref = None
        answer = ref or "保留"
        counts["repair" if i else "initial"] += size(prompt) + size(answer)
        if ref is None:
            break
        bad = next(([n, values[ref][n], y] for [n], y in tests if values[ref][n] != y), None)
        if bad:
            counts["rejected"] += 1
            if i == 0:
                counts["first_rejected"] += 1
            prompt += "\n" + answer + "\n入力・実際・期待=" + encode(bad) + "。次の候補は？"
            continue
        # No oracle feedback. Check both sides of ties across multiple decades.
        ok = all(values[ref][n] == expected(rule, n) for n in range(1, 81))
        counts["passed" if ok else "wrong"] += 1
        return counts
    counts["deferred"] += 1
    return counts


def run(blocked):
    ku = Knowledge(":memory:")
    try:
        py, retired, history = catalog(ku, blocked)
        base = dict(scope="見積", signature=SIG)
        refs = sorted(py)
        assert sorted(x["ref"] for x in ku.search(base)["items"]) == refs
        rows = {}
        for system in ("python", "seed"):
            values = {r: {n: py[r](n) if system == "python" else ku.invoke(r, [n])["value"]
                          for n in [*range(1, 81), 100, 101, 105, 109]} for r in refs}
            for probes in ([100, 101, 109], [100, 101, 109, 105]):
                for policy in (["first", "unique", "filter"] + (["adaptive"] if len(probes) == 3 else [])):
                    total = Counter()
                    for rule in RULES:
                        tests = [[[n], expected(rule, n)] for n in probes]
                        keep = set(refs)
                        def matches(pin=None):
                            if system == "python":
                                pool = [pin] if pin else refs
                                return {r for r in pool if all(history[r](n) == y for [n], y in tests)}
                            query = dict(base, examples=tests)
                            if pin:
                                query["pin"] = pin
                            result = ku.search(query)
                            assert result["status"] != "incomplete"
                            return {x["ref"] for x in result["items"]}

                        if policy in ("filter", "adaptive"):
                            keep = matches()
                        extra = (policy == "adaptive" and bool(keep) and
                                 (len(keep) > 1 or any(matches(r) for r in retired)))
                        if extra:
                            tests.append([[105], expected(rule, 105)])
                            keep = matches()
                        for perm in permutations(refs):
                            order = [r for r in perm if r in keep]
                            if extra:
                                total["extra_example"] += 1
                            total.update(replay(order, tests, values, policy, rule))
                    assert total["trials"] == sum(total[k] for k in ("passed", "wrong", "deferred"))
                    key = (len(probes), policy)
                    if system == "python":
                        rows[key] = total
                    else:
                        assert rows[key] == total
                        print("blocked" if blocked else "normal", *key, encode(total))
        assert rows[3, "filter"]["deferred" if not blocked else "wrong"] > 0
        for metric in ("passed", "wrong", "deferred"):
            assert rows[3, "adaptive"][metric] == rows[4, "filter"][metric]
        assert rows[4, "filter"]["wrong"] == 0
        assert rows[4, "filter"]["deferred"] == (6 if blocked else 0)
    finally:
        ku.close()


if __name__ == "__main__":
    run(False)
    run(True)
