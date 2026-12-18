"""Fixed text replay. Run python research/18/quote_growth.py (tiktoken 0.14.0).
Pass a JSON file instead to run the final calculator using only the stdlib and repo modules.

例 python research/18/quote_growth.py examples/quote/sample.json
既存JSONに任意で buy,residual,life（取得円、残存円、総稼働分）、
threshold,bps（数量閾値、材料割引率）、minimum（税抜最低円）を追加。
各組は一括指定。時給に償却を含めない。出力は税込額のみ。

計測は固定した差分応答。空の状態で材料費と利益率計算を作り、加工費・
人件費、償却、数量割引、最低料金を追加。配列は入力、出力、累積本文、
照合回数。初期説明は一度だけ、以降は現行関数と依頼を毎回送る想定。
各変更で指定位置に挿入する処理、入力検証とCLIは共通で計測外。
up の利用段階、型、検索条件は手で設定。catalog は同じメタデータを
出力する対照で検索機構なし。seed は一時DBで登録・検索・固定版実行。
本文が同じ2条件は構成上同数。自律選択や総API費用は未測定。

o200k_base 累積       材料   加工   償却   割引   最低料金
inline                188    296    459    630    794
python 共通関数        210    330    498    654    803
catalog / seed        289    409    577    733    882
後半2変更の各15減は再送する関数が短いため。登録説明とJSONの79増は
回収できなかった。計算だけの予備実験で研究18本試行の判定には使わない。
"""
import json
import sys
from functools import lru_cache
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from examples.quote.quote import FIELDS, estimate, graph
from knowledge import Knowledge
from library import build, encode, snapshot

# All executable strings are fixed fixtures. Never interpolate external input.
PARAMS = "q,s,p,m,r,h,w,e,g,t"
HEADER = f"def quote({PARAMS},**o):"
HELPER = "def up(a,b): return (a+b-1)//b"
SIG = [["Integer", "Integer"], "Integer"]
TESTS = [[[10, 5], 2], [[11, 5], 3], [[0, 5], 0]]
META = dict(scope="見積", signature=SIG, meaning="非負整数を正整数で割り切上げ", examples=TESTS)
# Each edit replaces a named slot. New stages see only the current calculator.
STEPS = [
    ("base", "q個、1袋s個、袋単価p円。材料費と間接費eに利益率gを確保し税率tを加算。率は万分率、税抜切上げ、税切捨て。",
     "a=(q+s-1)//s*p\nc=a+e\nz=(c*10000+9999-g)//(10000-g)\nreturn z+z*t//10000",
     "a=up(q,s)*p\nc=a+e\nz=up(c*10000,10000-g)\nreturn z+z*t//10000"),
    ("time", "加工m分と手作業h分に各時給r,wを適用。各費用を円切上げし原価に加算。",
     "c+=(m*r+59)//60+(h*w+59)//60", "c+=up(m*r,60)+up(h*w,60)"),
    ("wear", "buy,residual,life指定時は取得額と残存額の差を総稼働分で割り加工m分を掛け円切上げして原価に加算。時給は償却を含まない。",
     "if 'buy' in o:\n    d=o['life']\n    c+=((o['buy']-o['residual'])*m+d-1)//d",
     "if 'buy' in o:\n    c+=up((o['buy']-o['residual'])*m,o['life'])"),
    ("discount", "threshold,bps指定時、数量が閾値以上なら材料費から割引額を引く。万分率、割引額切捨て。",
     "if 'threshold' in o and q>=o['threshold']:\n    a-=a*o['bps']//10000", None),
    ("minimum", "税抜額に最低料金minimumを適用。未指定は0。",
     "z=max(z,o.get('minimum',0))", None),
]


def render(parts):
    lines = parts["base"].splitlines()
    for index, slots in [(3, ["minimum"]), (2, ["time", "wear"]), (1, ["discount"])]:
        lines[index:index] = [parts[k] for k in slots if k in parts]
    return HEADER + "\n    " + "\n".join(lines).replace("\n", "\n    ")


def calculate(payload):
    if type(payload) is not dict:
        raise ValueError("expected object")
    limits = dict(FIELDS, buy=(0, 10**12), residual=(0, 10**12), life=(1, 10**9),
                  threshold=(1, 10**7), bps=(0, 10000), minimum=(0, 10**12))
    if not FIELDS.keys() <= payload.keys() <= limits.keys():
        raise ValueError("missing or unknown fields")
    for k, v in payload.items():
        lo, hi = limits[k]
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError(k)
    for group in ({"buy", "residual", "life"}, {"threshold", "bps"}):
        if group.intersection(payload) and not group.issubset(payload):
            raise ValueError("incomplete option group")
    if payload.get("residual", 0) > payload.get("buy", 0):
        raise ValueError("residual exceeds purchase")
    ns = {}
    exec(render({key: plain for key, _, plain, _ in STEPS}), ns)
    return ns["quote"](*(payload[k] for k in FIELDS),
                       **{k: v for k, v in payload.items() if k not in FIELDS})


def checks(stage, quote):
    from change_pilot import reference
    count = 0
    groups = [dict(buy=10003, residual=500, life=6000),
              dict(threshold=10, bps=735), dict(minimum=2500)]
    for q, m, g, t in product([0, 1, 9, 10, 11, 21], [0, 1, 45], [0, 2500], [0, 1000]):
        args = (q, 10, 501, m, 601, 20, 1801, 200, g, t)
        base = args if stage else (q, 10, 501, 0, 0, 0, 0, 200, g, t)
        for mask in range(1 << max(stage-1, 0)):
            opts = {k: v for i, group in enumerate(groups) if mask >> i & 1 for k,v in group.items()}
            assert quote(*args, **opts) == reference(base, opts)
            count += 1
    return count


def trial(arm):
    from change_pilot import enc
    def tokens(text):
        return len(enc.encode(text))
    parts, ns, log = {}, {}, {}
    ku = Knowledge(":memory:")
    try:
        setup = "Python。今回の依頼に必要な挿入コードのみ返す。oは任意項目。"
        setup += " 入力は順に数量、袋容量、袋単価、機械分、機械時給、手作業分、手作業時給、間接費、利益率、税率。金額は円、率は万分率。"
        if arm != "inline":
            setup += "共通関数は初回に定義し再利用。"
        if arm in ("catalog", "seed"):
            setup += "初回に適用範囲、型、意味、実行例もJSONで返す。"
        total = tokens(setup)
        log["setup"] = total
        for i, (key, brief, plain, shared) in enumerate(STEPS):
            prompt = brief+"\n"+(render(parts) if parts else HEADER)
            delta = shared if arm != "inline" and shared else plain
            response = delta
            if not i and arm != "inline":
                response = HELPER+"\n"+response
                if arm in ("catalog", "seed"):
                    response += "\n"+encode(META)
                if arm == "seed":
                    ku.lib.save("up", snapshot(build(HELPER), "up"), SIG)
                    ku.put(dict(schema="seed-ku-1", name="up", implementation="up@1",
                                scope=META["scope"], meaning=META["meaning"], tests=TESTS,
                                provenance="quote_growth"))
                else:
                    exec(HELPER, ns)
                    if arm == "catalog":
                        assert all(ns["up"](*a) == y for a, y in TESTS)
            if arm != "inline" and shared:
                if arm == "seed":
                    match = ku.search(META, level=2)
                    assert match["status"] == "candidate"
                    ref = match["items"][0]["ref"]
                    ns["up"] = lru_cache(None)(lambda a,b, pin=ref: ku.invoke(pin, [a,b])["value"])
                if i:
                    prompt += "\n可用 up(a,b) 非負整数を正整数で割り切上げ"
            parts[key] = delta
            exec(render(parts), ns)
            n = checks(i, ns["quote"])
            inp, out = tokens(prompt), tokens(response)
            total += inp+out
            log[key] = [inp, out, total, n]
        return log
    finally:
        ku.close()


def benchmark():
    sample = json.loads((ROOT/"examples/quote/sample.json").read_text())
    assert calculate(sample) == 4033
    import random
    rng = random.Random(1226)
    program = graph()
    for i in range(512):
        data = {k: rng.randint(lo, min(hi, 10000)) for k, (lo, hi) in FIELDS.items()}
        if not i:
            data.update(quantity=0, machine_minutes=0, hand_minutes=0, overhead_yen=0)
        assert calculate(data) == estimate(data, program)["estimate"]["quote_yen"]
    for bad in [dict(buy=1), dict(life=0,buy=1,residual=0), dict(buy=1,residual=2,life=1),
                dict(bps=1), dict(threshold=1,bps=10001), dict(minimum=-1), dict(quantity=True)]:
        try:
            calculate(dict(sample, **bad))
        except ValueError:
            continue
        raise AssertionError(bad)
    rows = {arm: trial(arm) for arm in ("inline", "python", "catalog", "seed")}
    assert rows["catalog"] == rows["seed"]
    print(json.dumps(rows, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        benchmark()
    elif len(sys.argv) == 2:
        try:
            print(encode(dict(quote_yen=calculate(json.loads(Path(sys.argv[1]).read_text())))))
        except (ValueError, OSError, RecursionError) as exc:
            sys.exit(str(exc))
    else:
        sys.exit("usage: quote_growth.py [INPUT.json]")
