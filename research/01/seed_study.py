"""SEED 0.1 • Python 3.12, pip install tiktoken==0.14.0
Run python seed_study.py. Only run trusted built-in examples.
A: Python expression, B: RPN, C: straight-line DAG, D: Python expression -> DAG.
Measures body tokens only. No model calls. Fixed nonnegative integers.
"""
import ast, operator, random, tiktoken
from collections import Counter
enc=tiktoken.get_encoding('o200k_base')
def count(s): return len(enc.encode(s))
ops={'+':operator.add,'-':operator.sub,'*':operator.mul,'//':operator.floordiv,
     '%':operator.mod,'min':min,'max':max,'cd':lambda a,b:(a+b-1)//b}
symbols={ast.Add:'+',ast.Sub:'-',ast.Mult:'*',ast.FloorDiv:'//',ast.Mod:'%'}
def tree(s):
    def parse(n):
        if isinstance(n,ast.Name): return n.id
        if isinstance(n,ast.Constant): return str(n.value)
        if isinstance(n,ast.BinOp): return symbols[type(n.op)],parse(n.left),parse(n.right)
        if isinstance(n,ast.Call) and len(n.args)==2: return n.func.id,*map(parse,n.args)
        raise ValueError(n)
    return parse(ast.parse(s,mode='eval').body)
def dag(t):
    lines=[]; ids={}
    def emit(t):
        if isinstance(t,str): return t
        if t not in ids:
            op,l,r=t
            lines.append(f'{op} {emit(l)} {emit(r)}')
            ids[t]='@'+str(len(lines)-1)
        return ids[t]
    emit(t)
    return '\n'.join(lines)
def postfix(t):
    if isinstance(t,str): return t
    op,l,r=t
    return f'{postfix(l)} {postfix(r)} {op}'
def stack_run(s,env):
    stack=[]
    for w in s.split():
        if w in ops:
            b=stack.pop(); stack.append(ops[w](stack.pop(),b))
        else: stack.append(int(w) if w.isdigit() else env[w])
    assert len(stack)==1
    return stack[0]
def graph_run(s,env):
    env=env.copy()
    def val(w): return int(w) if w.isdigit() else env[w]
    for i,line in enumerate(s.splitlines()):
        op,a,b=line.split()
        env['@'+str(i)]=result=ops[op](val(a),val(b))
    return result
def write(t):
    if isinstance(t,str): return t
    op,l,r=t
    if op.isalpha(): return f'{op}({write(l)},{write(r)})'
    return '('+write(l)+op+write(r)+')'
# Extract a shared exact subtree, then substitute cd(a,b). No parameter inference.
def subs(t,target):
    if t==target: return ('cd','a','b')
    if isinstance(t,str): return t
    return t[0],subs(t[1],target),subs(t[2],target)
def nodes(t):
    if isinstance(t,tuple):
        yield t
        yield from nodes(t[1]); yield from nodes(t[2])
def batches(a,b): return divmod(a,b)[0]+bool(a%b)
cases=[
 ('area','a*b',lambda a,b,c:a*b),
 ('tax','a+a*b//100',lambda a,b,c:a*(100+b)//100),
 ('clamp','min(max(a,b),c)',lambda a,b,c:b if a<b else c if a>c else a),
 ('square','(a+b)*(a+b)',lambda a,b,c:(a+b)**2),
 ('share','(a+b)*c+(a+b)//2',lambda a,b,c:(a+b)*(2*c+1)//2),
 ('remainder','a%b+c',lambda a,b,c:a-b*(a//b)+c),
 ('packs','(a+b-1)//b',lambda a,b,c:batches(a,b)),
 ('cost','((a+b-1)//b)*c',lambda a,b,c:batches(a,b)*c),
 ('spare','((a+b-1)//b)*b-a',lambda a,b,c:batches(a,b)*b-a),
 ('limit','min((a+b-1)//b,c)',lambda a,b,c:min(batches(a,b),c)),
 ('extra','(a+b-1)//b+c',lambda a,b,c:batches(a,b)+c),
 ('double','((a+b-1)//b)*2',lambda a,b,c:2*batches(a,b))]
freq=Counter(n for _,s,_ in cases[6:9] for n in set(nodes(tree(s))))
target=max((n for n,k in freq.items() if k==3),key=lambda n:len(list(nodes(n))))
assert target==tree('(a+b-1)//b')
rng=random.Random(42)
inputs=[(0,1,1),(8,4,4),(9,4,5),(7,4,10)]+[(rng.randrange(10001),rng.randrange(1,101),rng.randrange(101,1001)) for _ in range(96)]
for reuse in [False,True]:
    totals=[0]*4; held=[0]*4
    print('reuse',reuse,' A B C D')
    for i,(name,s,ref) in enumerate(cases):
        t=tree(s)
        if reuse and i>=6:
            t=subs(t,target)
            s=write(t)
            if s.startswith('('): s=s[1:-1]
        p=postfix(t); g=dag(t); h=dag(tree(s))
        assert h==g
        sizes=list(map(count,[s,p,g,s]))
        for j,k in enumerate(sizes):
            totals[j]+=k
            if i>=9: held[j]+=k
        print(name,*sizes, '|',s,'|',p,'|',g.replace('\n','; '))
        code=compile(s,'<fixed>','eval')
        for a,b,c in inputs:
            env=dict(a=a,b=b,c=c)
            x=eval(code,{'__builtins__':{},**ops},env)
            assert ref(a,b,c)==x==stack_run(p,env)==graph_run(g,env)==graph_run(h,env)
    print('Total',totals,'held out',held)
print('All tests passed')
# Replace the multiplier in a fixed position. Assume full target address is known.
# Whole-body mode versus two local edit protocols, both available to every format.
print('depth, full Python/RPN/DAG, edit old->new, edit replacement only')
for depth in (1,4,16,64):
    old='a*b'; new='a*c'
    for j in range(depth):
        old=f'min({old}+b,c)'; new=f'min({new}+b,c)'
    for fn in (lambda x:x,lambda x:postfix(tree(x)),lambda x:dag(tree(x))):
        assert fn(old).replace(fn('a*b'),fn('a*c'),1)==fn(new)
    print(depth,[count(new),count(postfix(tree(new))),count(dag(tree(new)))], count('b->c'),count('c'))
print('Example one-time description',count('cd(a,b) = (a+b-1)//b for a>=0,b>0'))
