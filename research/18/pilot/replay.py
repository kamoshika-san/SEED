"""Evaluate bounded, reviewed expression logs without executing arbitrary code."""
import ast
import hashlib
import json
import operator
from functools import lru_cache
from plan import HERE, MEM, ARMS, prompt
from oracle import PARAMS, cases

OPS = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
       ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod}
ORDER = ARMS+ARMS[::-1]


def up(x,y):
    return (x+y-1)//y


HELPERS = dict(up=up,machine=lambda t,r:up(t*r,60),price=lambda c,m:up(c*10000,10000-m),
               gross=lambda p,b:p+p*b//10000,min=lambda *xs:min(xs),max=lambda *xs:max(xs))


def evaluate(node,env):
    if isinstance(node,ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node,ast.Constant) and type(node.value) is int and node.value<=10**10:
        return node.value
    if isinstance(node,ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](evaluate(node.left,env),evaluate(node.right,env))
    if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.UAdd,ast.USub):
        return (1 if isinstance(node.op,ast.UAdd) else -1)*evaluate(node.operand,env)
    if (isinstance(node,ast.Call) and isinstance(node.func,ast.Name)
            and node.func.id in HELPERS and not node.keywords):
        return HELPERS[node.func.id](*(evaluate(n,env) for n in node.args))
    raise ValueError('unsupported expression')


@lru_cache(None)
def grade(k,source):
    try:
        expr = ast.parse(source.strip(),mode='eval').body
        if sum(1 for _ in ast.walk(expr))>256:
            raise ValueError('oversized')
        mistakes = 0
        for args,want in cases(k):
            try:
                actual = evaluate(expr,dict(zip(PARAMS[k],args,strict=True)))
                mistakes += type(actual) is not int or actual!=want
            except ArithmeticError:
                mistakes += 1
        return dict(passed=not mistakes,errors=mistakes)
    except (ValueError,SyntaxError,TypeError,RecursionError):
        return dict(passed=False,errors=None)


def verify():
    for line in (HERE/'frozen.sha256').read_text().splitlines():
        expected,path = line.split()
        if hashlib.sha256((HERE/path).read_bytes()).hexdigest()!=expected:
            raise ValueError('changed fixture '+path)
    for example in MEM['verified']:
        src,y = example.split('=')
        if evaluate(ast.parse(src,mode='eval').body,{})!=int(y):
            raise ValueError('incorrect legacy check')


def measure():
    import tiktoken
    verify()
    enc = tiktoken.get_encoding('o200k_base')
    result = {}
    raw_lines = (HERE/'replies.jsonl').read_text().splitlines()
    for arm,raw in zip(ORDER,raw_lines,strict=True):
        try:
            reply = json.loads(raw)
        except ValueError:
            reply = {}
        if not isinstance(reply,dict) or set(reply)!=set(PARAMS):
            reply = {}
        scores = {k:grade(k,v if isinstance(v:=reply.get(k),str) else '') for k in PARAMS}
        result.setdefault(arm,dict(runs=[]))['runs'].append(dict(
            input=len(enc.encode(prompt(arm))),output=len(enc.encode(raw)),scores=scores))
    for row in result.values():
        runs = row['runs']
        passed = sum(s['passed'] for r in runs for s in r['scores'].values())
        total = sum(r['input']+r['output'] for r in runs)
        row.update(passed=passed,total=total,per_pass=total/passed if passed else None)
    return result


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
