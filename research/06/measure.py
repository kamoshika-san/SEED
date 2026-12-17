"""Compare value joins against identical same-typed stress catalogs."""
from importlib.util import spec_from_file_location, module_from_spec
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
spec=spec_from_file_location('scale',ROOT/'research'/'05'/'scale.py')
scale=module_from_spec(spec)
spec.loader.exec_module(scale)
sys.path.insert(0,str(ROOT))
from library import Library, snapshot
from seed import build, run
from workflow import develop


def compare(size,same):
    source,types=scale.dataset(size,same)
    lib=Library(':memory:')
    try:
        g=build(source)
        for name in g:
            lib.save(name,snapshot(g,name))
        job=dict(schema='seed-job-1',name='price',types=types,
                 examples=json.loads((ROOT/'materials.json').read_text()),
                 checks=json.loads((ROOT/'check_materials.json').read_text()),
                 canonical_mul=True)
        runs={}
        for flag,label in ((False,'typed'),(True,'value')):
            spec=dict(job,value_join=flag)
            out=develop(lib,spec)
            search=next(e for e in out['trace'] if e['stage']=='synth')
            row=dict(status=out['status'],evaluated=search['tried'],
                     enumerated=search.get('enumerated'),candidates=len(search['candidates']))
            if flag:
                row['join']=search['value_join']
            runs[label]=row
        assert not lib.history('price')
        if out['status']=='candidate':
            saved=develop(lib,spec,out['plan'])
            obj=lib.get(saved['saved']['id'])['graph']
            rows=[(n,s,p) for n in (0,1,9,10,11,28,101,999) for s in (1,7,11,60)
                  for p in (0,9,101,120,501)]
            runs['value']['hidden_passed']=sum(
                run(obj,'f0',list(a))==dict(ok=True,value=scale.expected(a)) for a in rows)
            runs['value']['hidden_total']=len(rows)
        return dict(size=size,same_nominal_decoys=same,**runs)
    finally:
        lib.db.close()


if __name__=='__main__':
    print(json.dumps(dict(same_nominal_only=[compare(n,n-3) for n in (10,100,1000)],
                          mixed_control=compare(1000,12)),indent=2))
