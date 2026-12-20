"""Replay reviewed, bundled submissions only. Not a sandbox for arbitrary code."""
import ast
from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path
import sys
import tiktoken

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from knowledge import Knowledge
from library import build, snapshot

ARMS = ("cold", "lib", "seed")
BUILTINS = {f.__name__: f for f in (all, any, bool, dict, int, isinstance, len, str)}


def install(ku, name, source, sig, tests):
    obj = ku.lib.save(name, snapshot(build(source), "f"), sig)
    ku.put(dict(schema="seed-ku-1", name=name, implementation=f"{name}@{obj['version']}",
                scope="research21", meaning=name, contract=name, provenance="synthetic",
                tests=tests))
    found = ku.search(dict(scope="research21", signature=sig, contract=name))
    assert found["status"] == "candidate"
    return found["items"][0]["id"]


def runtime(arm, ku, calls):
    env = {"__builtins__": BUILTINS.copy()}
    if arm == "cold":
        return env
    if arm == "seed":
        price = install(ku, "split_value", "def f(q,p,k,d): return (q-k)*p+k*d",
                        [["Qty","Yen","Qty","Yen"],"Yen"], [[[3,300,1,200],800]])
        status = install(ku, "duplicate_code", "def f(found,same):\n if found == 0: return 0\n if same == 1: return 1\n return 2",
                         [["Flag","Flag"],"Code"], [[[0,0],0],[[1,1],1],[[1,0],2]])

    def invoke(uid, inputs):
        result = ku.invoke(uid, inputs)
        assert result["ok"] and result["id"] == uid
        return result["value"]

    def split_value(q,p,k,d):
        calls["split_value"] += 1
        return invoke(price,[q,p,k,d]) if arm == "seed" else (q-k)*p+k*d

    def duplicate_status(previous, candidate):
        calls["duplicate_status"] += 1
        seen, same = int(previous is not None), int(previous == candidate)
        i = invoke(status,[seen,same]) if arm == "seed" else (0 if not seen else 1 if same else 2)
        return ("new","duplicate","conflict")[i]

    return dict(env, split_value=split_value, duplicate_status=duplicate_status)


def load_function(reply, env, name):
    packet = json.loads(reply)
    code = ast.parse(packet["code"])
    assert len(code.body) == 1 and isinstance(code.body[0], ast.FunctionDef)
    assert code.body[0].name == name
    for n in ast.walk(code):
        assert not isinstance(n, (ast.Import,ast.ImportFrom,ast.While,ast.ClassDef,
                                  ast.Global,ast.Nonlocal,ast.With))
        if isinstance(n, ast.Attribute):
            assert n.attr in ("get","append","strip")
        if isinstance(n, ast.Name):
            assert not n.id.startswith("_")
    exec(compile(code,"<reviewed_submission>","exec"),env)
    return len(packet["questions"])


def line_checks(fn):
    b = dict(qty=4,normal=700)
    tests = [(b,(4,2800,None)),(dict(b,discounted=2,sale=400,cost=100),(4,2200,1800)),
             (dict(b,discounted=4,sale=0,cost=800),(4,0,-3200)),
             (dict(b,discounted=0,sale=0,cost=0),(4,2800,2800)),
             (dict(b,qty=True),None),(dict(b,normal=False),None),(dict(b,discounted=False),None),
             (dict(b,cost=True),None),(dict(b,sale=False),None),(dict(b,qty=0),None),
             (dict(b,normal=None),None),(dict(b,cost=-1),None),(dict(b,sale=-1),None),
             (dict(b,discounted=5,sale=0),None),(dict(b,discounted=1),None),
             (dict(b,discounted=-1),None),(dict(b,normal=2.0),None)]
    results = []
    for row, expected in tests:
        before = deepcopy(row)
        results.append(fn(row) == expected and row == before)
    return results


def receive_checks(fn):
    b = dict(source=" s ",number=" 1 ",sku=" x ",scope="product",day="20300608",
             qty=4,normal=700,discounted=2,sale=400,tab="2024")
    initial = {"x":6}
    stock = {"x":2}
    record = ("x","20300608",4,700,2,400,None)
    rows = {("s","1"):record}
    tests = [
        (initial,{},b,("recorded",stock,rows)),
        (stock,rows,dict(b,source="s",tab="else"),("duplicate",stock,rows)),
        (stock,rows,dict(b,sale=350),("conflict",stock,rows)),
        (stock,rows,dict(b,day="20300609"),("conflict",stock,rows)),
        (stock,rows,dict(b,scope="booth",day=None),("out_of_scope",stock,rows)),
        (stock,rows,dict(b,day=None),("no_date",stock,rows)),
        (stock,rows,dict(b,day="２０３００６０８"),("no_date",stock,rows)),
        (stock,rows,dict(b,day="2030-06-08"),("no_date",stock,rows)),
        (stock,rows,dict(b,sku=" "),("invalid",stock,rows)),
        (stock,rows,dict(b,number=1),("invalid",stock,rows)),
        (stock,rows,dict(b,discounted=5),("invalid",stock,rows)),
        (stock,rows,dict(b,source="other"),("insufficient",stock,rows)),
        (initial,rows,dict(b,source="other"),("recorded",stock,dict(rows,**{}) | {("other","1"):record})),
        (initial,{},dict(b,sku="unknown"),("insufficient",initial,{})),
        (stock,rows,dict(b,number="2",qty=2,discounted=0,sale=None,cost=800),
         ("recorded",{"x":0},rows | {("s","2"):("x","20300608",2,700,0,None,800)})),
    ]
    results = []
    for a, c, row, expected in tests:
        args = deepcopy((a,c,row))
        results.append(fn(*args) == expected and args == (a,c,row))
    return results


def main():
    batches = json.loads((HERE/"trials.json").read_text())
    enc = tiktoken.get_encoding("o200k_base")
    size = lambda s: len(enc.encode(s))
    totals = defaultdict(Counter)
    for trial in batches:
        name = trial["id"]
        arm = name.split("_")[0]
        assert arm in ARMS
        ku = Knowledge(":memory:")
        try:
            calls = Counter()
            env = runtime(arm,ku,calls)
            one,two = trial["replies"]
            q1 = load_function(one,env,"line")
            stage1 = line_checks(env["line"])
            q2 = load_function(two,env,"receive")
            stage2 = receive_checks(env["receive"])
            regressions = line_checks(env["line"])
            n = totals[arm]
            for k,v in dict(stages_passed=int(all(stage1))+int(all(stage2) and all(regressions)),
                            stages=2,line_pass=sum(stage1),line_total=len(stage1),
                            receive_pass=sum(stage2),receive_total=len(stage2),
                            regression_pass=sum(regressions),regression_total=len(regressions),
                            questions=q1+q2,stage1_input=size(trial["prompts"][0]),
                            stage2_input=size(trial["prompts"][1]),stage1_output=size(one),
                            stage2_output=size(two),split_calls=calls["split_value"],
                            duplicate_calls=calls["duplicate_status"]).items():
                n[k]+=v
        finally:
            ku.close()
    for n in totals.values():
        n["body_total"] = sum(n[k] for k in ("stage1_input","stage2_input","stage1_output","stage2_output"))
    print(json.dumps(dict(arms=totals,provider_usage=None,human_interventions=None),sort_keys=True,indent=2))


if __name__ == "__main__":
    main()
