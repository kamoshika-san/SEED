"""Reproduce the 1,000-command workload without carrying its type map per job."""
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
spec=spec_from_file_location('mixed',ROOT/'research'/'07'/'measure.py')
mixed=module_from_spec(spec)
spec.loader.exec_module(mixed)
sys.path.insert(0,str(ROOT))
from library import Library, encode, snapshot
from seed import build, run
from workflow import develop


def size(payload):
    return len(encode(payload).encode())


def report():
    source,catalog=mixed.changed('mixed',100)
    with tempfile.TemporaryDirectory() as d:
        db=Path(d)/'catalog.db'
        lib=Library(db)
        try:
            graph=build(source)
            for name in graph:
                lib.save(name,snapshot(graph,name),signature=catalog['functions'][name+'@1'])
        finally:
            lib.db.close()
        lib=Library(db)
        try:
            job=dict(schema='seed-job-1',name='price',types=catalog,canonical_mul=True,
                     value_join=True,partial_join=True,
                     examples=json.loads((ROOT/'materials.json').read_text()),
                     checks=json.loads((ROOT/'check_materials.json').read_text()))
            short=dict(job,types={k:v for k,v in catalog.items() if k!='functions'})
            a,b=develop(lib,job),develop(lib,short)
            same=a.get('candidate')==b.get('candidate') and b['status']=='candidate'
            assert same
            selected=next(x for x in b['trace'] if x['stage']=='types')
            assert not lib.history('price')
            saved=develop(lib,short,b['plan'])
            assert saved['status']=='registered'
            assert develop(lib,short,b['plan'])['saved']['existing']
            graph=lib.get('price')['graph']
            checks=[(n,s,p) for n in (0,1,9,10,11,28,101,999)
                    for s in (1,7,11,60) for p in (0,9,101,120,501)]
            count=sum(run(graph,'f0',list(args))==dict(ok=True,value=mixed.scale.expected(args))
                      for args in checks)
            return dict(
                persisted_functions=len(catalog['functions']),
                database_reopened=True,
                full_job_bytes=size(job),registry_job_bytes=size(short),
                omitted_mapping_bytes=size(catalog['functions']),
                match=same,scoped_functions=selected['scope'],
                saved_signature=lib.signature('price')['signature'],
                held_out_passed=count,held_out_total=len(checks),ai_calls=0)
        finally:
            lib.db.close()


if __name__=='__main__':
    print(json.dumps(report(),indent=2))
