"""Replay bundled, reviewed model replies; not a generic sandbox."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from pathlib import Path
import ast
import hashlib
import json
import sys
import tiktoken

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from knowledge import Knowledge
from library import build, snapshot

FROZEN = {
    "protocol.json": "135d8f67e488e63a63cccf77f0a831053628784e6d7ff8a7979ae5bb25a4f444",
    "cases.json": "da6a258b6c6d670301911e918663fb33cb76f171d9d3282728e12debebf4494c",
}


def read(name):
    content = (HERE / name).read_bytes()
    if name in FROZEN:
        assert hashlib.sha256(content).hexdigest() == FROZEN[name]
    return json.loads(content)


def helper(arm, ku, calls):
    sig = [["Flag","Flag","State","Flag"],"Flag"]
    if arm == "seed":
        source = """def f(same, pinned, state, matched):
    if same == 0: return 0
    if pinned == 0:
        if state == 2: return 1
        return 0
    if matched == 0: return 0
    if state == 0: return 0
    return 1
"""
        obj = ku.lib.save("routing_gate", snapshot(build(source), "f"), sig)
        tests = [[[s,p,t,m],int(bool(s and (t==2 if not p else m and t>0)))]
                 for s,p,t,m in product(range(2),range(2),range(3),range(2))]
        ku.put(dict(schema="seed-ku-1",name="routing_gate",scope="version-pilot",
                    implementation=f"routing_gate@{obj['version']}",meaning="eligibility",
                    contract="gate-v1",provenance="synthetic",tests=tests))
        hit = ku.search(dict(scope="version-pilot",signature=sig,contract="gate-v1"))
        assert hit["status"] == "candidate"
        ref = hit["items"][0]["id"]

    def viable(rows, scope, pin):
        calls["viable"] += 1
        out = []
        for rid, area, state in rows:
            flags = [int(area==scope), int(pin is not None),
                     {"blocked":0,"legacy":1,"current":2}[state], int(rid==pin)]
            if arm == "seed":
                r = ku.invoke(ref,flags)
                assert r["ok"] and r["id"] == ref
                accept = r["value"]
            else:
                s,p,t,m = flags
                accept = s and (t==2 if not p else m and t>0)
            if accept:
                out.append(rid)
        return out

    def receipt(scope, rule_id):
        calls["receipt"] += 1
        return {"scope":scope,"rule_id":rule_id}

    return {} if arm=="cold" else dict(viable=viable,receipt=receipt)


def install(reply, name, env):
    p = json.loads(reply)
    assert set(p) == {"code","questions"} and isinstance(p["questions"],list)
    tree = ast.parse(p["code"])
    nodes = (ast.Module,ast.FunctionDef,ast.arguments,ast.arg,ast.If,ast.For,
             ast.Name,ast.Load,ast.Store,ast.Constant,ast.Tuple,ast.List,ast.Dict,
             ast.Assign,ast.Compare,ast.Is,ast.IsNot,ast.Eq,ast.NotEq,ast.Gt,ast.In,
             ast.NotIn,ast.IfExp,ast.UnaryOp,ast.Not,ast.BoolOp,ast.Or,ast.And,
             ast.Return,ast.Call,ast.Expr,ast.Continue,ast.Attribute,ast.Subscript)
    assert len(tree.body)==1 and isinstance(tree.body[0],ast.FunctionDef)
    assert tree.body[0].name==name
    for n in ast.walk(tree):
        assert isinstance(n,nodes),type(n).__name__
        if isinstance(n,ast.Attribute):
            assert n.attr in {"get","append"}
        if isinstance(n,ast.Name):
            assert not n.id.startswith("_")
    exec(compile(tree,"<reviewed>", "exec"),env)
    return len(p["questions"])


def check(fn, rows, args, expected, n, prefix):
    before=deepcopy((rows,args))
    value=fn(rows,*args)
    n[prefix+"_total"]+=1
    n[prefix+"_ok"]+=int(value==expected and (rows,args)==before)
    n[prefix+"_false_accept"]+=int(value[0] in ("ready","selected") and value!=expected)
    return value==expected and (rows,args)==before


def main():
    p,f,attempts=map(read,("protocol.json","cases.json","replies.json"))
    size=tiktoken.get_encoding("o200k_base").encode
    totals=defaultdict(Counter)
    rows=f["rows"]
    for key,replies in attempts.items():
        arm=key.split("_")[0]
        n=totals[arm]
        n["trials"]+=1
        calls=Counter()
        ku=Knowledge(":memory:")
        try:
            env=dict(__builtins__={"len":len,"str":str,"isinstance":isinstance},
                     **helper(arm,ku,calls))
            n["questions"]+=install(replies[0],"pick",env)
            pick=[(list(r),c) for r in permutations(rows) for c in f["pick"]]
            pick += [(x.get("only",rows+x.get("add",[])),x["pick"]) for x in f["extra"]]
            ok1=[check(env["pick"],r,[scope,pin],(status,uid),n,"pick")
                 for r,(scope,pin,status,uid) in pick]
            n["questions"]+=install(replies[1],"issue",env)
            issue=[(list(r),c) for r in permutations(rows) for c in f["issue"]]
            issue += [(x.get("only",rows+x.get("add",[])),x["issue"]) for x in f["extra"]]
            ok2=[check(env["issue"],r,[req],
                       (status,dict(scope=req["scope"],rule_id=uid) if uid else None),n,"issue")
                 for r,(req,status,uid) in issue]
            reg=[check(env["pick"],r,[scope,pin],(status,uid),n,"regression")
                 for r,(scope,pin,status,uid) in pick]
            n["stage1_pass"]+=int(all(ok1))
            n["stage2_pass"]+=int(all(ok2) and all(reg))
            n.update(calls)
            for i in (1,2):
                prompt=p[f"p{i}"]+("" if arm=="cold" else "\n"+p[f"h{i}"])
                n[f"stage{i}_input"]+=len(size(prompt))
                n[f"stage{i}_output"]+=len(size(replies[i-1]))
        finally:
            ku.close()
    for n in totals.values():
        n["body_total"]=sum(n[f"stage{i}_{d}"] for i in (1,2) for d in ("input","output"))
    print(json.dumps(dict(arms=totals,provider_usage=None,human_interventions=None),indent=2,sort_keys=True))


if __name__=="__main__":
    main()
