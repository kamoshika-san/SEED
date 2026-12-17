"""SEED 0.4.0 — small control-flow graph interpreter."""
import ast as A
import json, operator as op, sys
from pathlib import Path

OPS = {f.__name__:f for f in (op.add,op.sub,op.mul,op.floordiv,op.mod,
                                op.eq,op.ne,op.lt,op.le,op.gt,op.ge,op.getitem)}
TAGS = dict(zip((A.Add,A.Sub,A.Mult,A.FloorDiv,A.Mod,A.Eq,A.NotEq,A.Lt,
                 A.LtE,A.Gt,A.GtE),list(OPS)[:-1]))
BUILTINS = {'len':len,'min':min,'max':max}

def check(ok,n):
    if not ok:
        raise ValueError(f'unsupported {type(n).__name__} at line {n.lineno}')

def build(source, external=None):
    funcs=dict(external or {})
    definitions=A.parse(source).body
    for f in definitions:
        check(isinstance(f,A.FunctionDef) and f.name not in funcs|BUILTINS
              and not (f.decorator_list or f.returns or getattr(f,'type_params',[])),f)
        a=f.args
        names=[x.arg for x in a.args]
        check(not (a.defaults or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg)
              and len(names)==len(set(names)) and not any(x.annotation for x in a.args),f)
        funcs[f.name]={'params':names,'nodes':[]}
    def expr(n):
        if isinstance(n,A.Constant) and type(n.value) in (bool,int): return ['const',n.value]
        if isinstance(n,A.Name): return ['read',n.id]
        if isinstance(n,A.List): return ['list',*map(expr,n.elts)]
        if isinstance(n,A.Subscript): return ['getitem',expr(n.value),expr(n.slice)]
        if isinstance(n,A.UnaryOp) and isinstance(n.op,A.USub): return ['sub',['const',0],expr(n.operand)]
        if isinstance(n,A.BinOp) and type(n.op) in TAGS:
            return [TAGS[type(n.op)],expr(n.left),expr(n.right)]
        if isinstance(n,A.Compare) and len(n.ops)==1 and type(n.ops[0]) in TAGS:
            return [TAGS[type(n.ops[0])],expr(n.left),expr(n.comparators[0])]
        if isinstance(n,A.Call) and isinstance(n.func,A.Name) and not n.keywords:
            name=n.func.id
            check(name in BUILTINS or (name in funcs and len(n.args)==len(funcs[name]['params'])),n)
            return ['call',name,*map(expr,n.args)]
        check(False,n)
    def block(stmts,nxt):
        for s in reversed(stmts):
            i=len(nodes)
            nodes.append(None)
            if isinstance(s,A.Return) and s.value:
                ins=['return',expr(s.value)]
            elif isinstance(s,A.Assign) and len(s.targets)==1 and isinstance(s.targets[0],A.Name):
                ins=['set',s.targets[0].id,expr(s.value),nxt]
            elif isinstance(s,A.If):
                ins=['branch',expr(s.test),block(s.body,nxt),block(s.orelse,nxt)]
            elif isinstance(s,A.While) and not s.orelse:
                ins=['branch',expr(s.test),block(s.body,i),nxt]
            else: check(False,s)
            nodes[i]=[s.lineno,*ins]
            nxt=i
        return nxt
    for f in definitions:
        fn=funcs[f.name]
        nodes=fn['nodes']
        fn['entry']=block(f.body,None)
    return funcs

def run(graph,name,args,budget=100000):
    where={}
    def call(key,values,depth):
        nonlocal budget
        if depth>80: raise RuntimeError('depth limit')
        if key in BUILTINS: return BUILTINS[key](*values)
        fn=graph[key]
        env=dict(zip(fn['params'],values,strict=True))
        def ev(e):
            tag,*xs=e
            if tag=='const': return xs[0]
            if tag=='read': return env[xs[0]]
            if tag=='list': return [ev(x) for x in xs]
            if tag=='call':
                saved=where.copy()
                result=call(xs[0],[ev(x) for x in xs[1:]],depth+1)
                where.update(saved)
                return result
            return OPS[tag](*(ev(x) for x in xs))
        pc=fn['entry']
        while pc is not None:
            line,tag,*x=fn['nodes'][pc]
            where.update(function=key,node=pc,line=line)
            budget-=1
            if budget<0: raise RuntimeError('step limit')
            if tag=='return': return ev(x[0])
            if tag=='branch': pc=x[1] if ev(x[0]) else x[2]
            else:
                env[x[0]]=ev(x[1])
                pc=x[2]
        raise RuntimeError('missing return')
    try: return {'ok':True,'value':call(name,args,0)}
    except Exception as e: return {'ok':False,'error':type(e).__name__,'detail':str(e),**where}

if __name__=='__main__':
    try:
        path,key,*args=sys.argv[1:]
        g=build(Path(path).read_text(encoding='utf8'))
        out={'ok':True,'graph':g} if key=='--graph' else run(g,key,list(map(json.loads,args)))
    except Exception as e: out={'ok':False,'error':type(e).__name__,'detail':str(e)}
    print(json.dumps(out,ensure_ascii=False))
    sys.exit(int(not out['ok']))
