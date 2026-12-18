"""Fixed response replay for changes to an existing quote calculation.
Run python research/18/change_pilot.py from the repo root with tiktoken.
Only trusted, hard-coded fixtures are executed. Never pass model output to exec.

既存の計算関数に減価償却、最低料金、数量割引を順次追加。各段階で
現行関数全体を入力に含め、回答形式だけを全文または行挿入に変更する。
小さな最低料金変更には検索説明を付けない。部品ありの両条件には同じ
既存部品と同じ短い説明を与える。SEEDは実際に一時DBで型と例から
検索し固定版を実行。Pythonは同じ関数を直接使う。ルーティングは手動で
事前指定し、必要な部品が既にあると仮定。検索性能を比較する試験ではない。

o200k_base (tiktoken 0.14.0) で入力本文+出力本文のみを集計。
                         全文             行挿入
Python 直接              635+490=1125    668+127=795
Python 部品あり          645+442=1087    678+109=787
SEED 部品あり            645+442=1087    678+109=787
各条件の照合は145+289+577=1011回。旧仕様の再検査を含む。
stages の配列は入力、出力、照合数。計算のみ、正常入力限定。
同じ本文を送った2条件は構成上同数。初期実装、部品準備、型付け、
検索条件の作成、推論、再試行、API費用を含まない。固定例の通信量の
比較であり、研究18本試行の合格率・20%削減判定には使用しない。
"""
import json
from fractions import Fraction
from itertools import product
from math import ceil
from pathlib import Path
import sys
import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from knowledge import Knowledge
from library import build, snapshot, encode

enc = tiktoken.get_encoding("o200k_base")
start = """def quote(q,size,price,m,rate,h,wage,extra,margin,tax,**opts):
    packs = (q+size-1)//size
    material = packs*price
    machine = (m*rate+59)//60
    hand = (h*wage+59)//60
    total = material+machine+hand+extra
    net = (total*10000+9999-margin)//(10000-margin)
    return net+net*tax//10000"""
# All amounts are nonnegative integers. Valid inputs only. New optional keys
# are supplied as complete groups. A line edit replaces a unique target.
steps = [
    ("machine","mは加工分。optsにbuy, residual, lifeが揃えば取得額と残存額の差を総稼働分で割り、加工分を掛けて円切上げ。既存の機械費に加算。未指定は従来通り。",
     "    machine =", """    if 'buy' in opts:
        amount = (opts['buy']-opts['residual'])*m
        machine += (amount+opts['life']-1)//opts['life']""",
     "    machine += depreciation(m,opts['buy'],opts['residual'],opts['life'])",
     "def depreciation(m,b,r,l): return ((b-r)*m+l-1)//l",
     [["Minutes","Yen","Yen","Minutes"],"Yen"], [[[1,100,5,10],10],[[0,100,5,10],0]]),
    ("minimum","税抜金額netに最低料金opts['minimum']を適用。省略時は0。税額は調整後に計算。",
     "    net =", "    net = max(net,opts.get('minimum',0))",
     None,None,None,None),
    ("discount","qは数量。optsにthreshold,bpsがあれば数量が閾値以上のとき材料費から割引額を引く。割引額は材料費×bps÷10000の円未満切捨て。未指定は割引なし。",
     "    material =", """    if 'threshold' in opts and q>=opts['threshold']:
        material -= material*opts['bps']//10000""",
     "    material = discounted(material,q,opts['threshold'],opts['bps'])",
     "def discounted(a,q,t,b):\n    if q>=t:\n        return a-a*b//10000\n    return a",
     [["Yen","Quantity","Quantity","Bps"],"Yen"], [[[101,9,10,500],101],[[101,10,10,500],96]])]


def reference(args, opts):
    q,s,p,m,r,h,w,e,g,t = args
    a = ceil(Fraction(q,s))*p
    if q >= opts.get("threshold",q+1):
        a -= int(Fraction(a*opts["bps"],10000))
    cost = a+ceil(Fraction(m*r,60))+ceil(Fraction(h*w,60))+e
    if "buy" in opts:
        cost += ceil(Fraction(m*(opts["buy"]-opts["residual"]),opts["life"]))
    net = max(opts.get("minimum",0),ceil(Fraction(cost*10000,10000-g)))
    return int(Fraction(net*(10000+t),10000))


def cases(stage):
    groups = [dict(buy=10003,residual=500,life=6000),dict(minimum=2500),
              dict(threshold=10,bps=735)]
    for q,m,g,t in product([0,1,9,10,11,21],[0,1,45],[0,2500],[0,1000]):
        args = (q,10,501,m,601,20,1801,200,g,t)
        for mask in range(1<<stage):
            opts = {k:v for i,d in enumerate(groups) if mask>>i&1 for k,v in d.items()}
            yield args,opts


def route(ku, arm, ns, step):
    key,brief,_,plain,call,src,sig,tests = step
    if not src or arm=="direct":
        return plain,""
    name = src.split('(')[0].split()[1]
    if arm=="seed":
        ku.lib.save(name,snapshot(build(src),name),sig)
        ku.put(dict(schema="seed-ku-1",name=name,implementation=name+"@1",meaning=brief,
                    scope="見積",tests=tests,provenance="change_pilot"))
        match = ku.search(dict(scope="見積",signature=sig,examples=tests),level=2)
        assert match["status"]=="candidate"
        ref = match["items"][0]["ref"]
        assert ref==name+"@1"
        ns[name] = lambda *a: ku.invoke(ref,list(a))["value"]
    else:
        exec(src,ns)
    guard = "buy" if key=="machine" else "threshold"
    insert = f"    if '{guard}' in opts:\n    "+call
    return insert," 可用関数 "+src.split(":")[0]+" はこの追加計算を行う。"


def trial(arm, mode):
    ku = Knowledge(":memory:")
    ns = {}
    code = start
    totals = [0,0,0]
    rows = {}
    try:
        for stage,step in enumerate(steps,1):
            key,brief,prefix = step[:3]
            insert,card = route(ku,arm,ns,step)
            target, = [line for line in code.splitlines() if line.startswith(prefix)]
            next_code = code.replace(target,target+"\n"+insert,1)
            prompt = brief+card+" 既存の引数と他の動作は維持。\n"+code
            if mode=="full":
                prompt += "\n関数全体を返す。"
                answer = next_code
                code = answer
            else:
                prompt += "\n挿入位置の元の行と追加行をJSON配列で返す。"
                answer = encode([target,insert])
                at,delta = json.loads(answer)
                code = code.replace(at,at+"\n"+delta,1)
            assert code==next_code
            exec(code,ns)
            checks = 0
            for args,opts in cases(stage):
                assert ns["quote"](*args,**opts)==reference(args,opts)
                checks += 1
            assert ns["quote"](21,10,500,45,600,20,1800,200,2500,1000)==4033
            row = [len(enc.encode(prompt)),len(enc.encode(answer)),checks+1]
            totals = [a+b for a,b in zip(totals,row)]
            rows[key] = row
        return dict(stages=rows,input=totals[0],output=totals[1],
                    body=sum(totals[:2]),checks=totals[2])
    finally:
        ku.close()


if __name__=="__main__":
    for mode in ("full","edit"):
        for arm in ("direct","library","seed"):
            print(mode,arm,encode(trial(arm,mode)))
