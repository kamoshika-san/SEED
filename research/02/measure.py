"""Count concrete offline artifacts; this does not measure live model usage."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from library import Library, encode, snapshot
from seed import build, run
from workflow import brief, develop

CORE = (ROOT/'materials.seed').read_text(encoding='utf-8')
NAMES = ('bags','cost','tax')
TASKS = [
    ('pack', 'def pack(n,s): return (n+s-1)//s',
     'def pack(n,s): return bags(n,s)',
     [(0,7),(21,10),(30,10),(31,10),(101,25),(1,12)]),
    ('pre_tax', 'def pre_tax(n,s,p): return ((n+s-1)//s)*p',
     'def pre_tax(n,s,p): return cost(bags(n,s),p)',
     [(0,1,7),(21,10,500),(30,10,37),(31,10,5),(101,25,27),(1,12,113)]),
    ('gross', 'def gross(n,s,p): return ((n+s-1)//s)*p*11//10',
     'def gross(n,s,p): return tax(cost(bags(n,s),p))',
     [(21,10,500),(30,10,137),(5,8,99),(31,7,33),(46,9,145),(1,12,113)])
]


def expected(index, args):
    n, size, *rate = args
    packs = len(range(0,n,size))
    if index == 0:
        return packs
    amount = packs*rate[0]
    return amount if index == 1 else amount+amount//10


def report():
    import tiktoken
    codec = tiktoken.get_encoding('o200k_base')
    count = lambda s: len(codec.encode(s))
    lib = Library(':memory:')
    try:
        graph = build(CORE)
        for name in NAMES:
            lib.save(name, snapshot(graph,name))
        rows = []
        for i, (name, python_inline, python_reuse, inputs) in enumerate(TASKS):
            case = [[list(args),expected(i,args)] for args in inputs]
            job = dict(schema='seed-job-1', name=name, examples=case[:4],
                       checks=case[4:], use=list(NAMES))
            response = develop(lib,job)
            initial_trace = encode(response)
            # Selection is part of the fixture, not discovered by a model.
            select_tokens = compact_round = 0
            first_brief = encode(brief(response))
            if response['status'] == 'ambiguous':
                candidates = response['trace'][-1]['candidates']
                desired = {1:'cost(bags(p0,p1),p2)',
                           2:'tax(cost(bags(p0,p1),p2))'}[i]
                job['select'] = next(c['id'] for c in candidates if c['expression']==desired)
                response = develop(lib,job)
                select_tokens = count(encode(job)) + count(encode(response))
                compact_round = count(encode(job)) + count(encode(brief(response)))
            if response['status'] != 'candidate':
                raise RuntimeError(response)
            saved = develop(lib,job,response['plan'])
            obj = lib.get(saved['saved']['id'])['graph']
            for args in inputs + [(19,3) if i==0 else (19,3,41)]:
                assert run(obj,'f0',list(args)) == dict(ok=True,value=expected(i,args))
                inline = build(python_inline)
                assert run(inline,name,list(args)) == dict(ok=True,value=expected(i,args))
                reuse = build(python_reuse,graph)
                assert run(reuse,name,list(args)) == dict(ok=True,value=expected(i,args))
            initial_job = {k:v for k,v in job.items() if k!='select'}
            rows.append(dict(task=name, python_inline_code=count(python_inline),
                             python_reuse_code=count(python_reuse),
                             seed_first_job=count(encode(initial_job)),
                             seed_first_response=count(initial_trace),
                             seed_selection_round=select_tokens,
                             seed_first_brief=count(first_brief),
                             seed_brief_selection_round=compact_round,
                             seed_llm_calls=0))
        return dict(encoding='o200k_base', fixtures=rows)
    finally:
        lib.db.close()


if __name__ == '__main__':
    print(json.dumps(report(), indent=2))
