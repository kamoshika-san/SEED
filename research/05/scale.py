"""Measure exact typed synthesis as unrelated instructions are added."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from library import Library, encode, snapshot
from seed import build, run
from synthesis import synth
from workflow import develop

SIZES=(10,100,1000)
PORTS=[
    [['Quantity','PackSize'],'Packs'],
    [['Packs','UnitYen'],'NetYen'],
    [['NetYen'],'GrossYen'],
]


def dataset(size,same_type):
    funcs={'bags@1':PORTS[0],'cost@1':PORTS[1],'tax@1':PORTS[2]}
    source=(ROOT/'materials.seed').read_text(encoding='utf8')
    for i in range(size-3):
        ref=f'd{i:04}'
        shift=i+1
        if i < same_type:
            stage=i%3
            if stage==0:
                expr='(n+s-1)//s'
            elif stage==1:
                expr='n*s'
            else:
                expr='n+n//10'
            args='n,s' if stage!=2 else 'n'
            body=f'({expr})+{shift}'
            sig=PORTS[stage]
        elif i%2:
            args='n'
            body=f'n+{shift}'
            sig=[['Minutes'],'AdjustedMinutes']
        else:
            args='xs'
            body=f'xs[0]+{shift}'
            sig=[['List'],'Element']
        source+=f'\ndef {ref}({args}): return {body}'
        funcs[ref+'@1']=sig
    return source,dict(inputs=['Quantity','PackSize','UnitYen'],output='GrossYen',functions=funcs)


def expected(args):
    n,s,p=args
    subtotal=len(range(0,n,s))*p
    return subtotal+subtotal//10


def evaluate(size,same_type,comparison=True):
    source,types=dataset(size,same_type)
    lib=Library(':memory:')
    try:
        graph=build(source)
        for name in graph:
            lib.save(name,snapshot(graph,name))
        examples=json.loads((ROOT/'materials.json').read_text())
        checks=json.loads((ROOT/'check_materials.json').read_text())
        job=dict(schema='seed-job-1',name='price',types=types,
                 examples=examples,checks=checks,canonical_mul=True)
        out=develop(lib,job)
        trace={step['stage']:step for step in out['trace']}
        typed={key:trace['synth'].get(key,0) for key in ('tried','enumerated')}
        typed.update(status=out['status'],selected_functions=trace['type_plan']['functions'],
                     type_plans=trace['type_plan']['examined'])
        if out['status']=='candidate':
            assert not lib.history('price')
            saved=develop(lib,job,out['plan'])
            graph=lib.get(saved['saved']['id'])['graph']
            suite=[(n,s,p) for n in (0,1,9,10,11,28,101,999)
                   for s in (1,7,11,60) for p in (0,9,101,120,501)]
            typed['hidden_passed']=sum(run(graph,'f0',list(a))==dict(ok=True,value=expected(a))
                                       for a in suite)
            typed['hidden_total']=len(suite)
        else:
            assert not lib.history('price')
        row=dict(catalog_size=size,same_nominal_decoys=same_type,job_bytes=len(encode(job).encode()),
                 typed=typed)
        if comparison:
            old=synth(lib,examples,checks,refs=list(types['functions']),canonical_mul=True)
            row['untyped']={key:old[key] for key in ('status','tried','enumerated')}
        return row
    finally:
        lib.db.close()


if __name__=='__main__':
    ordinary=[evaluate(n,min(12,n-5)) for n in SIZES]
    stress=[evaluate(n,n-3,comparison=False) for n in (100,1000)]
    print(json.dumps(dict(mixed=ordinary,same_nominal_only=stress),indent=2))
