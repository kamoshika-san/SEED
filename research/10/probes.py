"""New deterministic integration probes. Expected values are separate from the registry."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from library import Library, snapshot
from seed import build
from local_first import resolve

PARTS = [
    ('usable(w,m): return max(0,w-2*m)', ['Width','Margin'], 'Span'),
    ('fit(span,pitch): return span//pitch', ['Span','Pitch'], 'Count'),
    ('stock(h,r): return max(0,h-r)', ['OnHand','Reserved'], 'Available'),
    ('missing(t,a): return max(0,t-a)', ['Target','Available'], 'Short'),
    ('lots(x,s): return (x+s-1)//s', ['Short','LotSize'], 'Orders'),
    ('offset(t,z): return t+z', ['Minutes','Zone'], 'Adjusted'),
    ('clock(t): return t%1440', ['Adjusted'], 'Time'),
    ('base(n,p): return n*p', ['Qty','Price'], 'Charge'),
    ('rate(x): return x+ x//10', ['Charge'], 'Invoice'),
    ('days(x): return x//24', ['Hours'], 'Days'),
]
# First three cases are public examples, next two are independent checks.
def probes():
    for name, inputs, target, examples, oracle, grid in [
        ('layout','Width Margin Pitch','Count',[(12,2,3),(5,3,1),(33,1,10),(5,0,1),(30,3,4)],
         lambda w,m,p: len(range(2*m+p,w+1,p)), ((w,m,p) for w in range(40) for m in range(5) for p in range(1,6))),
        ('restock','Target OnHand Reserved LotSize','Orders',[(10,7,3,2),(4,8,2,3),(12,2,3,4),(1,0,0,1),(9,9,4,3)],
         lambda t,h,r,s:len(range(max(h-r,0),t,s)), ((t,h,r,s) for t in range(10) for h in range(8) for r in range(5) for s in range(1,5))),
        ('time','Minutes Zone','Time',[(0,-1),(1439,1),(90,300),(20,-40),(100,0)],
         lambda t,z:divmod(t+z,1440)[1], ((t,z) for t in range(0,1440,7) for z in (-720,-30,0,60,840))),
        ('minimum','Qty Price','Invoice',[(1,20),(3,100),(0,50),(2,10),(10,56)],
         lambda n,p:max(100,n*p)*11//10, ((n,5) for n in range(50))),
        ('overtime','Hours','Days',[(24,),(48,),(72,),(0,),(96,)],
         lambda h:(h+23)//24, ((h,) for h in range(121))),
    ]:
        suite = [[list(a),oracle(*a)] for a in examples]
        yield (dict(schema='seed-job-1',name=name,types=dict(inputs=inputs.split(),output=target),
                    examples=suite[:3],checks=suite[3:]),oracle,[a for a in grid if a not in examples])


def measure():
    lib = Library(':memory:')
    try:
        for source, args, out in PARTS:
            name = source.split('(')[0]
            lib.save(name,snapshot(build('def '+source),name),signature=[args,out])
        rows = []
        for job, oracle, grid in probes():
            for backend in ('seed','python'):
                report, fn = resolve(lib,job,backend=backend)
                errors = sum(fn(*a)!=oracle(*a) for a in grid) if fn else None
                rows.append(dict(task=job['name'],backend=backend,status=report['status'],
                                 held_out=len(grid) if fn else 0, errors=errors))
        return rows
    finally:
        lib.db.close()


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
