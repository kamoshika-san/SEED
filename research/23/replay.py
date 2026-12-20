"""Replay bundled, manually reviewed code only. Not an arbitrary code sandbox."""
import ast
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import sys
import tiktoken

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from knowledge import Knowledge
from library import build,snapshot

FROZEN={
    "protocol.json":"853e9d84f7a8cee691c9b2dc72a1a62d5e926406785716327c5f052a6f93f606",
    "cases.json":"bc428e5fc858cac31131f22e051fb510b10e8d05cdb94f46a5c2959889d7b54d",
}

def read(name):
    data=(HERE/name).read_bytes()
    if name in FROZEN:
        assert hashlib.sha256(data).hexdigest()==FROZEN[name]
    return json.loads(data)

def setup():
    return {"__builtins__":{f.__name__:f for f in (isinstance,str,int,bool,any,dict)}}

def packet(raw):
    p=json.loads(raw)
    assert set(p)=={"code","question"}
    return p

def reviewed(raw,name,env):
    code=ast.parse(packet(raw)["code"])
    assert (len(code.body)==1 and isinstance(code.body[0],ast.FunctionDef)
            and code.body[0].name==name)
    for node in ast.walk(code):
        assert not isinstance(node,(ast.Import,ast.ImportFrom,ast.While,ast.With,
                                    ast.Global,ast.Nonlocal,ast.ClassDef))
        if isinstance(node,ast.Attribute):
            assert node.attr in {"isascii","isdigit","strip","lower","lstrip"}
        if isinstance(node,ast.Name):
            assert not node.id.startswith("_")
    exec(compile(code,"<bundled>","exec"),env)

from knowledge import Knowledge
from library import build,snapshot
eqsrc="def f(a,b):\n if a == b: return 1\n return 0"
scope="numeric-wholesale"
contract="receipt-identity-v2"
sig=[["RefInt","RefInt"],"Flag"]
def note_from(ku, note):
    obj=ku.lib.save("numeric_identity_check",snapshot(build(eqsrc),"f"),sig)
    ku.put(dict(schema="seed-ku-1",name="numeric_identity_check",implementation=f"numeric_identity_check@{obj['version']}",scope=scope,contract=contract,meaning=note,provenance="reviewed migration counterexample",tests=[[[7,7],1],[[7,8],0]]))
    result=ku.search(dict(scope=scope,contract=contract,signature=sig),level=2)
    assert result["status"]=="candidate"
    return result["items"][0]["meaning"]

def source_check(replies):
    env=setup()
    reviewed(replies[0],"key",env)
    old=env["key"](" A "," 0007 ")
    assert old==("a","0007") and old!=("a","7")
    reviewed(replies[1],"numeric_key",env)
    assert env["key"](" A "," 0007 ")==old
    assert env["numeric_key"](" A "," 0007 ")==("a","7")
    assert env["numeric_key"]("a","000")==("a","0")
    assert env["numeric_key"]("a","０００") is None
    assert env["numeric_key"](" B ","1x") is None
    return {"old_on_migration":list(old),"new_on_migration":["a","7"],
            "legacy_unchanged":True}

def correctness(raw,cases):
    env=setup()
    reviewed(raw,"post",env)
    n=0
    for origin,ref,cents,entries,status,*extra in cases:
        book={(o,k):v for o,k,v in entries}
        final=deepcopy(book)
        if status=="posted":
            final[tuple(extra)]=cents
        before=deepcopy(book)
        n+=int(env["post"](book,origin,ref,cents)==(status,final) and book==before)
    return n

def main():
    protocol,cases,replies=map(read,("protocol.json","cases.json","replies.json"))
    result=source_check(replies.pop("source"))
    enc=tiktoken.get_encoding("o200k_base")
    size=lambda x:len(enc.encode(x))
    source=json.loads((HERE/"replies.json").read_text())["source"]
    result["previous_development_body_tokens"]=sum(map(size,[protocol["source1"],protocol["fix"],*source]))
    # Same manually curated note available through a plain Python keyed library
    # and through the built-in SEED knowledge index.
    library={(scope,contract):protocol["note"]}
    ku=Knowledge(":memory:")
    try:
        notes={"lib":library[(scope,contract)],"seed":note_from(ku,protocol["note"])}
    finally:
        ku.close()
    assert notes["lib"]==notes["seed"]==protocol["note"]
    measures=defaultdict(Counter)
    for name,packets in replies.items():
        arm=name.split("_")[0]
        row=measures[arm]
        row["sessions"]+=1
        first=packet(packets[0])
        if arm=="cold":
            assert len(packets)==2 and not first["code"] and first["question"]
            row["clarification_replies"]+=1
            prompt=[protocol["core"],protocol["answer"]]
        else:
            assert len(packets)==1 and first["code"] and first["question"] is None
            prompt=[protocol["core"]+"\n"+notes[arm]]
        row["initial_solutions"]+=int(bool(first["code"]))
        row["cases_ok"]+=correctness(packets[-1],cases)
        row["cases_total"]+=len(cases)
        row["input_body"]+=sum(map(size,prompt))
        row["output_body"]+=sum(map(size,packets))
        row["clarification_replies"]+=0
        row["body_total"]=row["input_body"]+row["output_body"]
    print(json.dumps(dict(previous=result,arms=measures,provider_usage=None,
                          human_intervention_time=None,note_creation_cost=None),
                     indent=2,sort_keys=True))


if __name__=="__main__":
    main()
