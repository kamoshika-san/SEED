"""Controlled, nested libraries and a fixed task suite. No model calls."""
import sys
from pathlib import Path
from time import perf_counter_ns
from statistics import median
from itertools import product

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from library import Library, snapshot
from seed import build
from local_first import resolve
from request_context import prepare

# Description, arguments, nominal types, inclusive maxima, examples then checks.
SUITE = {
 'A': ('A(n,w) total length of n pieces of width w with 2 units between neighbors.',
       'n w','Pieces Width','Length',[20,30],[(0,6),(1,3),(4,5),(2,0),(5,9)]),
 'B': ('B(x) whole minutes remaining after removing the first 12 seconds from x seconds, minimum zero.',
       'x','Seconds','Minutes',[500],[(0,),(72,),(140,),(71,),(132,)]),
 'C': ('C(n,s) crates needed for n items plus one spare per 5 items or fraction, capacity s>=1.',
       'n s','Items Capacity','Crates',[50,10],[(0,4),(6,3),(10,6),(11,5),(1,1)]),
 'D': ('D(x) weekday index x days after Friday, Monday is 0.',
       'x','Days','Weekday',[365],[(0,),(3,),(9,),(6,),(15,)]),
 'E': ('E(x,p) charge p for each complete block of 4 visits out of x, then discount the total by 20%, rounding the final charge down.',
       'x p','Visits Rate','Due',[40,30],[(0,4),(4,7),(11,9),(3,5),(19,11)]),
 'F': ('F(x) award 3 points per visit up to a total cap of 90.',
       'x','Visits','Points',[60],[(0,),(5,),(15,),(20,),(30,)]),
 'G': ('G(n,p) cost for n tickets at p each. For n>=7 subtract 12 once from the total, minimum zero.',
       'n p','Tickets Price','Cost',[15,30],[(0,5),(6,8),(7,8),(8,1),(11,7)]),
}
# One accumulated stream. The control replaces later additions with unrelated functions.
PARTS = {
 1: ('span(n,w): return n*w','Pieces Width','Solid'),
 2: ('gaps(n): return max(0,n-1)*2','Pieces','Gap'),
 3: ('join(x,y): return x+y','Solid Gap','Length'),
 4: ('trim(x): return max(0,x-12)','Seconds','Remaining'),
 5: ('whole(x): return x//60','Remaining','Minutes'),
 11: ('extra(n): return n+(n+4)//5','Items','Packed'),
 12: ('load(n,s): return (n+s-1)//s','Packed Capacity','Crates'),
 13: ('friday(x): return x+4','Days','Offset'),
 14: ('week(x): return x%7','Offset','Weekday'),
 15: ('triple(x): return 3*x','Visits','Points'),
 101: ('blocks(x): return x//4','Visits','Blocks'),
 102: ('amount(x,p): return x*p','Blocks Rate','Gross'),
 103: ('reduce_fee(x): return x*4//5','Gross','Due'),
}
SIZES = (0,10,100,1000)


def oracle(k,x,y=None):
    if k=='A': return sum(y+2*(i>0) for i in range(x))
    if k=='B': return len(range(72,x+1,60))
    if k=='C': return len(range(0,x+len(range(0,x,5)),y))
    if k=='D': return (4,5,6,0,1,2,3)[x%7]
    if k=='E': return divmod(len(range(4,x+1,4))*y*80,100)[0]
    if k=='F': return min(30,x)*3
    if k=='G': return max(0,x*y-12*(x>=7))
    raise KeyError(k)


def job(k,size):
    _,_,types,out,maxima,rows = SUITE[k]
    bounds = [[0,m] for m in maxima]
    if k=='C':
        bounds[1][0] = 1
    cases = [[list(a),oracle(k,*a)] for a in rows]
    data = dict(schema='seed-job-1',name='task'+k,examples=cases[:3],checks=cases[3:],
                boundary=bounds,question_policy='information',types=dict(inputs=types.split(),output=out))
    if size==0:
        data['use'] = []
    return data


def populate(lib, catalog, size, control):
    for i in range(len(catalog)+1,size+1):
        part = PARTS.get(i) if not control or i<=10 else None
        src,inputs,out = part or (f'noise{i}(x): return x+{1000+i}','Other','Unused')
        name = src.split('(')[0]
        signature = [inputs.split(),out]
        saved = lib.save(name,snapshot(build('def '+src),name),signature=signature)
        assert not saved['reused']
        catalog[name+'@1'] = (signature,src)
    assert len(lib.latest_catalog())==size


def stages(control=False,repeats=5,extra=False):
    lib, catalog = Library(':memory:'), {}
    try:
        for size in SIZES:
            populate(lib,catalog,size,control)
            jobs = {k:job(k,size) for k in SUITE}
            if extra:
                jobs["F"]["examples"].append([[31],oracle("F",31)])
            times = []
            for i in range(repeats+1):
                start = perf_counter_ns()
                routes = {k:resolve(lib,j) for k,j in jobs.items()}
                elapsed = perf_counter_ns()-start
                if i:
                    times.append(elapsed)
            pending,local = {},{}
            for k,(report,fn) in routes.items():
                req = prepare(jobs[k],report,catalog)
                if req is None:
                    local[k] = fn
                else:
                    assert req['kind']=='implementation'
                    pending[k] = req
            yield size,local,pending,round(median(times)/1e6,3)
    finally:
        lib.db.close()


def prompt(pending):
    lines = ['No tools. Return only a JSON object mapping each task letter to a Python integer expression string. Use parameters, integers, + - * // % comparisons, if-else expressions, min, max. Inputs are nonnegative integers.']
    for src in sorted({s for r in pending.values() for s in r['helpers'].values()}):
        lines.append('Callable helper: '+src)
    for k,r in pending.items():
        lines.append(SUITE[k][0])
        lines.append(' '.join(','.join(map(str,x))+'->'+str(y) for x,y in r['examples']))
    return '\n'.join(lines) if pending else ''


def errors(k,fn):
    ranges = [range(a,b+1) for a,b in job(k,0)['boundary']]
    failed = 0
    for args in product(*ranges):
        try:
            actual = fn(*args)
            failed += type(actual) is not int or actual!=oracle(k,*args)
        except (ArithmeticError,ValueError,TypeError,NameError):
            failed += 1
    return failed


if __name__=='__main__':
    for size,local,pending,ms in stages():
        print(size,ms,{k:errors(k,f) for k,f in local.items()})
        print(prompt(pending))
