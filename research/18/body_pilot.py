"""Run from root: python research/18/body_pilot.py (requires tiktoken).

Fixed transcript replay, NOT a model trial or provider usage. Each independent
request returns a Python function. Count every message body per call (including
replayed history), compact JSON actions and Session's actual tool serialization.
Exclude roles, API envelopes, reasoning, setup and local routing. Oracle filtering
assumes a local caller knows the relevant function. No model gets future tasks.

Observed body tokens (tiktoken 0.14.0, o200k_base), input/output/total:
python 169/42/211, library_all 463/40/503, library_one 275/40/315,
seed_local 275/40/315, seed_search 1115/128/1243, seed_skip 320/42/362.
The local and filtered arms deliberately send identical cards. Search prompts
supply the exact signature, so this does not test query inference. The fixed
answers do not measure model quality. These tiny tasks do not establish the
cost of an app or qualify for the research 18 decision threshold.
"""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import tiktoken

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from knowledge import Knowledge
from library import build, snapshot, encode
from model_session import Session

enc = tiktoken.get_encoding("o200k_base")
scope = "レーザー加工見積もり"
# name, signature, brief, input/output checks
tasks = [
    ("bags", [["Quantity","PackSize"],"Packs"], "必要個数xを1袋y個で買う最小袋数。xは0以上、yは正。",
     [[[0,10],0],[[10,10],1],[[21,10],3]]),
    ("cost", [["Quantity","Yen"],"Yen"], "数量xと単価y円から材料費を求める。両方0以上。",
     [[[0,50],0],[[7,0],0],[[3,120],360]]),
    ("tax", [["Yen"],"Yen"], "税抜x円に10%の税を加える。税額は円未満切り捨て。xは0以上。",
     [[[0],0],[[19],20],[[100],110]])]
inline = ["(x+y-1)//y", "x*y", "x+x//10"]


def tokens(s):
    return len(enc.encode(s))


def replay(prompt, answer, query=None, search=None):
    def count(messages):
        return sum(tokens(m["content"]) for m in messages)
    def adapter(messages, cap):
        if query and len(messages)==1:
            action = dict(search=query,level=2)
        else:
            if query:
                result = json.loads(messages[-1]["content"])
                assert result["status"]=="candidate"
                assert result["items"][0]["ref"]==answer.split("return ")[1].split("(")[0]+"@1"
            action = dict(answer=answer)
        return action,count(messages),tokens(encode(action))
    r = Session(adapter,count,4096,512).run(prompt,search,max_level=2)
    assert r["status"]=="answered"
    ins = sum(c["input"] for c in r["calls"])
    outs = sum(c["output"] for c in r["calls"])
    assert r["usage"]==ins+outs
    return [ins,outs,ins+outs]


def run(ku):
    src = (ROOT/"materials.seed").read_text(encoding="utf8")
    graph = build(src)
    lib = {}
    exec(src,lib)
    cards = []
    for name,sig,brief,tests in tasks:
        ku.lib.save(name,snapshot(graph,name),sig)
        ku.put(dict(schema="seed-ku-1",name=name,implementation=name+"@1",
                    meaning=brief,scope=scope,provenance="materials.seed",tests=tests))
        cards.append(name+("(x,y)" if len(sig[0])==2 else "(x)")+" "+brief)
    results = {}
    for i,(name,sig,brief,tests) in enumerate(tasks):
        args = "(x,y)" if len(sig[0])==2 else "(x)"
        prompt = scope+"。整数入力。Pythonでdef f"+args+"を実装。"+brief+' {"answer":"コード"}で返す。'
        prefix = "def f"+args+": return "
        plain, reuse = prefix+inline[i],prefix+name+args
        for code in (plain,reuse):
            ns = lib.copy()
            exec(code,ns)
            assert all(ns["f"](*a)==v for a,v in tests)
        q = dict(scope=scope,signature=sig)
        match = ku.search(q,level=2)
        assert match["status"]=="candidate"
        card = match["items"][0]
        assert card["ref"]==name+"@1" and card["meaning"]==brief
        intro = " 可用関数："
        lookup = (' 関数を探すには{"search":{"scope":"レーザー加工見積もり","signature":'
                  +encode(sig)+'},"level":2}を返す。refの@より前が関数名。')
        results[name] = dict(
            python=replay(prompt,plain),
            library_all=replay(prompt+intro+" / ".join(cards),reuse),
            library_one=replay(prompt+intro+cards[i],reuse),
            seed_local=replay(prompt+intro+card["ref"].split("@")[0]+args+" "+card["meaning"],reuse),
            seed_search=replay(prompt+lookup,reuse,q,ku.search),
            seed_skip=replay(prompt+lookup,plain))
    totals = {arm:[sum(row[arm][j] for row in results.values()) for j in range(3)]
              for arm in results["bags"]}
    return dict(meter="body",encoding=enc.name,columns=["input","output","total"],
                tasks=results,totals=totals)


if __name__=="__main__":
    with TemporaryDirectory() as tmp:
        ku = Knowledge(Path(tmp)/"pilot.db")
        try:
            print(encode(run(ku)))
        finally:
            ku.close()
