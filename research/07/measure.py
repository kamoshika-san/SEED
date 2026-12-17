"""Compare mixed-mode search with the all-or-nothing value optimization."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import statistics
import sys
from time import perf_counter
import tracemalloc

ROOT=Path(__file__).resolve().parents[2]
spec=spec_from_file_location('scale',ROOT/'research'/'05'/'scale.py')
scale=module_from_spec(spec)
spec.loader.exec_module(scale)
sys.path.insert(0,str(ROOT))
from library import Library, encode, snapshot
from seed import build, run
from workflow import brief, develop

SCENARIOS=(('middle',1),('tail',1),('mixed',10),('mixed',100),('nonmonotonic',1),
           ('middle',100))


def changed(which,n):
    source,types=scale.dataset(1000,997)
    pattern=re.compile(r'd(\d{4})@1\Z')
    refs=[r for r in types['functions'] if pattern.fullmatch(r)]
    mids=[r for r in refs if int(pattern.fullmatch(r)[1])%3==1]
    tails=[r for r in refs if int(pattern.fullmatch(r)[1])%3==2]
    replacements={}
    if which in ('middle','mixed'):
        for i,ref in enumerate(mids[:n if which=='middle' else n//2]):
            replacements[ref.split('@')[0]]=f'def {ref.split("@")[0]}(n,s): return n*s*2+{i}'
    if which in ('tail','mixed','nonmonotonic'):
        for i,ref in enumerate(tails[:n if which!='mixed' else n-n//2]):
            body=f'n%17+{i}' if which=='nonmonotonic' else f'n*11//10+{i+3}'
            replacements[ref.split('@')[0]]=f'def {ref.split("@")[0]}(n): return {body}'
    rows=[]
    for line in source.splitlines():
        if line.startswith('def '):
            name=line[4:line.index('(')]
            line=replacements.get(name,line)
        rows.append(line)
    assert len(replacements)==n
    return '\n'.join(rows)+'\n',types


def profile_job(lib,job):
    times=[]
    for _ in range(3):
        start=perf_counter()
        develop(lib,job)
        times.append(perf_counter()-start)
    tracemalloc.start()
    try:
        develop(lib,job)
        _,peak=tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return dict(median_ms=round(1000*statistics.median(times),2),python_peak_bytes=peak)


def run_case(which,count,profile=False):
    source,types=changed(which,count)
    lib=Library(':memory:')
    try:
        g=build(source)
        for name in g:
            lib.save(name,snapshot(g,name))
        job=dict(schema='seed-job-1',name='price',types=types,canonical_mul=True,
                 value_join=True,
                 examples=json.loads((ROOT/'materials.json').read_text()),
                 checks=json.loads((ROOT/'check_materials.json').read_text()))
        result=dict(case=which,replacements=count)
        for partial,label in [(False,'previous'),(True,'hybrid')]:
            req=dict(job,partial_join=partial)
            out=develop(lib,req)
            step=next(x for x in out['trace'] if x['stage']=='synth')
            row=dict(status=out['status'],verified_on_examples=len(step['candidates']),
                     approval_plan='plan' in out,enumerated=step.get('enumerated'),
                     evaluated=step.get('tried'),join=step['value_join'],
                     job_bytes=len(encode(req).encode()),
                     brief_bytes=len(encode(brief(out)).encode()))
            if profile:
                row['profile']=profile_job(lib,req)
            result[label]=row
        assert not lib.history('price')
        if out['status']=='candidate':
            saved=develop(lib,req,out['plan'])
            g=lib.get(saved['saved']['id'])['graph']
            suite=[(n,s,p) for n in (0,1,9,10,11,28,101,999)
                   for s in (1,7,11,60) for p in (0,9,101,120,501)]
            result['hybrid']['held_out_passed']=sum(
                run(g,'f0',list(a))==dict(ok=True,value=scale.expected(a)) for a in suite)
            result['hybrid']['held_out_total']=len(suite)
        return result
    finally:
        lib.db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',action='store_true')
    args=parser.parse_args()
    print(json.dumps([run_case(which,n,args.profile) for which,n in SCENARIOS],indent=2))
