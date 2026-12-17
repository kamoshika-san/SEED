"""Replay one persisted failure and compare probe orders on five target tasks."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from library import Library,snapshot
from points_contract import remember_failure
from seed import build
from transfer import Transition,audit,priorities

# Target-specific truth is independent of the ranking and of the source outputs.
TASKS = {
    'parking': (Transition(120,0,1000,'above'),lambda x: 120*x if x<=8 else 1000,
                'min(120*x,1000)','120*x',8),
    'shipping': (Transition(45,0,300,'below'),lambda x: 300 if x<7 else 45*x,
                 'max(300,45*x)','45*x',7),
    'coupon': (Transition(3,0,70,'above'),lambda x: 3*x if x<24 else 70,
               'min(70,x*3)','x*3',23),
    'inventory': (Transition(-1,20,0,'below'),lambda x: 0 if x>=20 else 20-x,
                  'max(0,20-x)','20-x',20),
    'overtime': (Transition(1,0,8,'above'),lambda x: 100*x if x<=8 else 800+125*(x-8),
                 '100*x+25*max(0,x-8)','100*x',8),
}


def candidates(correct,missing,edge):
    for name,expr in [('clean',correct),('missing',missing),
                      ('edge',f'({correct})+(x=={edge})'),('far',f'({correct})+(x==2)')]:
        yield name,snapshot(build('def f(x): return '+expr),'f')['graph']


def compare(before,after,budget):
    rows = {}
    for task,(transition,ref,correct,missing,edge) in TASKS.items():
        d = transition.direction
        orders = dict(cold=before,plus_one=(d,0,-d),outward=(1,0,-1),learned=after)
        for mode,order in orders.items():
            summary = rows.setdefault(mode,dict(detected=0,false_rejections=0,incomplete=0,
                                                runs=0,by_task={}))
            found = []
            for kind,graph in candidates(correct,missing,edge):
                result = audit(graph,ref,transition,(0,40),order,budget)
                summary['runs'] += len(result['probes'])
                if result['status']=='rejected':
                    if kind=='clean':
                        summary['false_rejections'] += 1
                    else:
                        summary['detected'] += 1
                        found.append(kind)
                elif result['status']=='incomplete':
                    summary['incomplete'] += 1
                else:
                    assert kind=='clean' and len(result['probes'])==41
            summary['by_task'][task] = found
    return rows


def measure():
    source = json.loads((ROOT/'examples/points-job.json').read_text())
    with TemporaryDirectory() as directory:
        path = Path(directory)/'personal.db'
        lib = Library(path)
        try:
            lib.save('triple',snapshot(build('def triple(x): return x*3'),'triple'))
            before = priorities(lib,source)
            failure = remember_failure(lib,source)
        finally:
            lib.db.close()
        lib = Library(path)
        try:
            after = priorities(lib,source)
        finally:
            lib.db.close()
    return dict(source=failure,cold=before,learned=after,
                budgets={n:compare(before,after,n) for n in (1,3,41)})


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
