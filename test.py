from seed import build,run,Path,json
from random import Random
g=json.loads(json.dumps(build(Path('demo.seed').read_text())))
def verify(name,args,y):
    r=run(g,name,args)
    assert r=={'ok':True,'value':y} and type(r['value'])==type(y),r
for n in range(-2,501):
    verify('prime',[n],n>=2 and all(n%i for i in range(2,n)))
a,b=0,1
for n in range(16):
    verify('fib',[n],a)
    a,b=b,a+b
rng=Random(42)
for _ in range(100):
    q=[rng.randrange(100) for i in range(rng.randrange(12))]
    s=rng.randrange(1,16)
    p=rng.randrange(1001)
    verify('quote',[q,s,p],sum(len(range(0,x,s))*p for x in q))
r=run(g,'quote',[[1],0,100])
assert r['error']=='ZeroDivisionError' and r['function']=='packs'
assert run(build('def f():\n while True: x=0'),'f',[],20)['detail']=='step limit'
assert run(g,'fib',[100])['detail']=='depth limit'
try: build('def f(): return unknown(1)')
except ValueError: pass
else: raise AssertionError()
print('PASS prime 503 | fib 16 | quote 100 | diagnostics 4')
