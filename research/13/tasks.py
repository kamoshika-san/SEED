"""Public batch, frozen library, and SEED routing for the pilot."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from library import Library, snapshot
from seed import build
from local_first import resolve

PREFIX = 'No tools. Return only a JSON object, at most 900 characters. For each task give a Python integer expression as a string using its parameters, integer constants, + - * // % comparisons, if-else expressions, min, max or listed helpers. All inputs are nonnegative integers.'
PARTS = [
    ('full(x): return x//15','Minutes','Blocks'),
    ('started(x): return (x+14)//15','Minutes','Blocks'),
    ('excess(x,f): return max(0,x-f)','Usage Free','Extra'),
    ('bill(x,p): return x*p','Extra Price','Charge'),
    ('net(x,d): return x-x*d//100','Amount Percent','Total'),
    ('pairs(x): return x//2','Units','Pairs'),
]
# description, parameter names, type signature, bounds, public examples, validation
TASKS = {
    'A': ('A(m) counts started 15-minute intervals in m minutes.',
          'm','Minutes','Blocks',[[0,120]],[[[0],0],[[30],2],[[60],4]],[[[90],6]]),
    'B': ('B(x,f,p) charges p per unit of usage x above free allowance f.',
          'x f p','Usage Free Price','Charge',[[0,30],[0,10],[0,20]],
          [[[3,5,6],0],[[9,3,7],42],[[6,0,2],12]],[[[4,4,1],0]]),
    'C': ('C(x,d) applies a d percent discount rounded down in yen to amount x only if x is at least 300, then adds 7 yen if the discounted or unchanged amount is positive. d<=100.',
          'x d','Amount Percent','Total',[[0,600],[0,100]],
          [[[0,10],0],[[299,50],306],[[315,10],291]],[[[300,100],0]]),
    'D': ('D(n,p) sells n items at p yen each. Every third item costs half price rounded down per such item. Cap the final bill at 500.',
          'n p','Units Price','Sale',[[0,20],[0,200]],
          [[[3,5],12],[[2,9],18],[[10,100],500]],[[[6,7],34]]),
}


def route(answer=None):
    lib = Library(':memory:')
    try:
        for source, inputs, output in PARTS:
            name = source.split('(')[0]
            lib.save(name,snapshot(build('def '+source),name),signature=[inputs.split(),output])
        routes = {}
        for k, (_,_,inputs,target,bounds,examples,checks) in TASKS.items():
            if k=='A' and answer is not None:
                examples = examples + [[[1],answer]]
            job = dict(schema='seed-job-1',name='solve'+k,types=dict(inputs=inputs.split(),output=target),
                       boundary=bounds,question_policy='information',examples=examples,checks=checks)
            routes[k] = resolve(lib,job)
        return routes
    finally:
        lib.db.close()


if __name__=='__main__':
    for k,(r,_) in route().items():
        print(k,r['status'],r.get('question'))


def prompt(arm):
    lines = [PREFIX]
    if arm!='plain':
        lines.append('Callable helpers: '+'; '.join(src for src,_,_ in PARTS))
    for k,(description,_,_,_,_,examples,_) in TASKS.items():
        if arm=='seed' and k=='B':
            continue
        if arm=='seed' and k=='A':
            lines.append(description+' For A only, give the integer result for m=1 instead of code.')
        else:
            lines.append(description)
        lines.append(' '.join(','.join(map(str,x))+'->'+str(y) for x,y in examples))
    return '\n'.join(lines)
