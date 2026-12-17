"""Replay reviewed pilot responses. Never load arbitrary submissions as code."""
import ast
import json
from pathlib import Path
import sys
import tiktoken
from tasks import PARTS, TASKS, prompt, route
from oracle13 import domain, reference

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'09'))
from replay import safe_python

ARMS = ('plain','library','seed')


def expression(source, names, helpers):
    tree = ast.parse(source,mode='eval')
    # Research 09 already restricts operators. Flag logical connectives separately.
    strict = not any(isinstance(n,(ast.BoolOp,ast.Not)) for n in ast.walk(tree))
    fn = safe_python(f"def answer({','.join(names)}): return {source}",helpers,names,True)
    return fn['answer'],strict


def trial(arm, raw):
    reply = json.loads(raw)
    if len(raw)>900 or set(reply)!=set('ACD' if arm=='seed' else 'ABCD'):
        raise ValueError('unexpected recorded batch')
    helpers = {}
    if arm!='plain':
        helpers = safe_python('\n'.join('def '+s for s,_,_ in PARTS),{},())
    if arm=='seed':
        first = route()
        assert first['A'][0]['question']['args']==[1]
        assert first['B'][0]['route']=='local'
        assert all(first[k][0]['route']=='request' for k in 'CD')
        assert type(reply['A']) is int
        resolved = route(reply['A'])
    rows = {}
    for k,(_,params,_,_,bounds,_,_) in TASKS.items():
        if arm=='seed' and k in 'AB':
            fn = (resolved if k=='A' else first)[k][1]
            strict = True
        else:
            fn,strict = expression(reply[k],params.split(),helpers)
        failures = total = 0
        for args in domain(bounds):
            total += 1
            try:
                value = fn(*args)
                failures += type(value) is not int or value!=reference(k,args)
            except (ArithmeticError,NameError,TypeError,ValueError):
                failures += 1
        rows[k] = dict(inputs=total,errors=failures,syntax_ok=strict)
    return rows


def measure():
    encoding = tiktoken.get_encoding('o200k_base')
    lines = (HERE/'replies.jsonl').read_text().splitlines()
    if len(lines)!=6:
        raise ValueError('need all six replies')
    results = {}
    for i,arm in enumerate(ARMS):
        runs = []
        for raw in lines[2*i:2*i+2]:
            runs.append(dict(input=len(encoding.encode(prompt(arm))),
                             output=len(encoding.encode(raw)),scores=trial(arm,raw)))
        total = sum(r['input']+r['output'] for r in runs)
        passed = [s for r in runs for s in r['scores'].values() if not s['errors']]
        strict = sum(s['syntax_ok'] for s in passed)
        results[arm] = dict(body_tokens=total,strict=strict,functional=len(passed),
                            per_strict=total/strict if strict else None,
                            per_functional=total/len(passed) if passed else None,runs=runs)
    return results


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
