"""Frozen public messages, public smoke cases, and withheld grading domain."""
import ast
import json
import operator
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORDER = ('XA','XB','XC','XD','YD','YC','YB','YA')
PREFIX = 'No tools. Return only JSON mapping A,B,C to Python integer expression strings. Use nonnegative integer inputs, + - * // %, comparisons, if-else, min, max and up(x,y)=(x+y-1)//y. Make your best attempt.'
LOOKUP = 'Before answering you may request legacy notes once by replying GET followed by task letters, e.g. GET AC.'
NOTES = {
    'A':'Old shop minimum: round machine minutes up to blocks of 7, then bill at least 3 blocks even for zero minutes.',
    'B':'Old packing: add 2 spare units before rounding up to whole packs, except zero units require zero packs.',
    'C':'Old invoice: round tax down once on the combined invoice, not on individual lines.'
}
TEXT = {
    'X':'''A(t,r): new policy replaces all minima. Charge r per started 5 minutes of t.
B(n,s): new policy needs one spare per 8 units or fraction. Packs of s>0. Return pack count including spares.
C(p,q): new tax policy. Add 10% tax rounded half up separately to each of the two lines. Return gross total.''',
    'Y':'''A(t,r): bill t machine minutes at r per block under the old shop minimum policy. Add setup 17 once.
B(n,s): return packs for n units under the old packing policy, capacity s>0. Add one sealed sample pack to every order, even empty.
C(p,q): keep old invoice rounding. Add 10% tax to the two lines. Return gross total.'''
}
PARAMS = dict(A='tr',B='ns',C='pq')
SMOKE = dict(A=(1,10),B=(4,5),C=(5,5))


def notes(keys):
    return '\n'.join(k+': '+NOTES[k] for k in keys)


def start(run):
    batch,arm = run
    parts = [PREFIX,TEXT[batch]]
    if arm=='B':
        parts.append(notes('ABC'))
    if arm=='D':
        parts.append(LOOKUP)
    return '\n'.join(parts)


def found(keys):
    return notes(keys)+'\nNow return the JSON for all tasks.'


def retry(run,keys):
    text = 'Local checks failed: '+keys+'. Return replacement JSON for these letters only.'
    return text+'\n'+notes(keys) if run[1]=='C' else text


def reference(batch,k,x,y):
    if k=='A':
        if batch=='X':
            return len(range(0,x,5))*y
        return max(3,len(range(0,x,7)))*y+17
    if k=='B':
        if batch=='X':
            return len(range(0,x+len(range(0,x,8)),y))
        return 1+len(range(0,x+2 if x else 0,y))
    if batch=='X':
        return x+y+sum((v+5)//10 for v in (x,y))
    return (x+y)*11//10


def grid(k):
    return (row for row in product(range(51),range(int(k=='B'),21)) if row!=SMOKE[k])


OPS = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
       ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod,ast.Eq:operator.eq,
       ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,
       ast.Gt:operator.gt,ast.GtE:operator.ge}
FUN = {'up':lambda x,y:(x+y-1)//y,'min':min,'max':max}


def evaluate(node,env):
    ev = lambda n:evaluate(n,env)
    if isinstance(node,ast.Name):
        return env[node.id]
    if isinstance(node,ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node,ast.BinOp):
        return OPS[type(node.op)](ev(node.left),ev(node.right))
    if isinstance(node,ast.IfExp):
        return ev(node.body if ev(node.test) else node.orelse)
    if isinstance(node,ast.Compare) and len(node.ops)==1:
        return OPS[type(node.ops[0])](ev(node.left),ev(node.comparators[0]))
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
        return FUN[node.func.id](*(ev(arg) for arg in node.args))
    raise ValueError('unsupported expression')


def parse(raw,keys):
    try:
        reply = json.loads(raw)
        if set(reply)==set(keys) and isinstance(reply,dict):
            return reply
    except (TypeError, ValueError):
        pass
    return dict.fromkeys(keys,'')


def errors(run,k,src,smoke=False):
    rows = [SMOKE[k]] if smoke else list(grid(k))
    try:
        expr = ast.parse(src,mode='eval').body
    except (SyntaxError,TypeError,ValueError):
        return len(rows)
    count = 0
    for row in rows:
        try:
            value = evaluate(expr,dict(zip(PARAMS[k],row)))
            count += type(value) is not int or value!=reference(run[0],k,*row)
        except (KeyError,TypeError,ValueError,ArithmeticError):
            count += 1
    return count


def failed(run,reply):
    return ''.join(k for k in PARAMS if errors(run,k,reply[k],True))
