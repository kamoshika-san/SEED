"""Synthetic legacy helper mutations. No generated responses or model calls."""
import ast
import json
from itertools import product
from fractions import Fraction
from collections import Counter
import tiktoken
from plan import ARMS,MEM,prompt
from replay import evaluate,verify

# Candidate implementations deliberately include a case missed by both records.
MUTANTS = {
    'machine': ('t*r//60','t*((r+59)//60)','(t*r+59)//60+t//120'),
    'price': ('c*10000//(10000-m)','(c*(10000+m)+9999)//10000','up(c*10000,10000-m)+c//500'),
    'gross': ('p+up(p*b,10000)','p+p*b//10000+p//500','p+p*(b//10000)')
}
DOMAIN = {
    'machine': ([1,2,3,60,120],[0,1,60,61,601]),
    'price': ([1,100,101,500],[0,2500,9999]),
    'gross': ([1,19,100,500],[0,1000,10000])
}
NAMES = dict(machine='tr',price='cm',gross='pb')
CORRECT = dict(machine='up(t*r,60)',price='up(c*10000,10000-m)',gross='p+p*b//10000')
FAILURE_CASES = dict(machine=((2,61),3),price=((100,2500),134),gross=((19,1000),20))


def measure():
    verify()
    enc = tiktoken.get_encoding('o200k_base')
    checks = {}
    for item in MEM['verified']:
        call,want = item.split('=')
        node = ast.parse(call,mode='eval').body
        checks[node.func.id] = (tuple(x.value for x in node.args),int(want))
    result = {}
    alternatives = {}
    for arm in ARMS:
        passed,missed,detected = [],[],[]
        for helper,names in NAMES.items():
            tests = [] if arm=='code' else [checks[helper]]
            if arm=='failures':
                tests.append(FAILURE_CASES[helper])
            pool = [a for a in product(*DOMAIN[helper]) if a!=checks[helper][0]]
            hits = dict.fromkeys(pool,0)
            for i,src in enumerate((CORRECT[helper],)+MUTANTS[helper]):
                expr = ast.parse(src,mode='eval').body
                def actual(args):
                    return evaluate(expr,dict(zip(names,args,strict=True)))
                ref = ast.parse(helper+'('+','.join(names)+')',mode='eval').body
                wrong = any(actual(args)!=evaluate(ref,dict(zip(names,args,strict=True)))
                            for args in product(*DOMAIN[helper]))
                blocked = any(actual(args)!=expected for args,expected in tests)
                key = f'{helper}-{i}'
                if arm=='verified':
                    for args in pool:
                        if blocked or actual(args)!=evaluate(ref,dict(zip(names,args,strict=True))):
                            hits[args] += 1
                if blocked and not wrong:
                    raise ValueError('blocked a clean helper')
                (detected if blocked else missed if wrong else passed).append(key)
            if arm=='verified':
                alternatives[helper] = list(hits.values())
        result[arm] = dict(prompt_tokens=len(enc.encode(prompt(arm))),
                           detected=detected,missed=missed,clean=passed)
    counts = Counter(sum(t) for t in product(*alternatives.values()))
    n = sum(counts.values())
    result['equal_count_control'] = dict(combinations=n,distribution=dict(sorted(counts.items())),
        mean_detected=str(Fraction(sum(k*v for k,v in counts.items()),n)))
    return result


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
