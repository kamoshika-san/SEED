"""Walk every answer path of the deterministic threshold experiment."""
import sys
import json
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from library import Library,snapshot
from seed import build
from workflow import develop


def trial(n, policy):
    lib = Library(':memory:')
    try:
        ids = {}
        for t in range(1,n+1):
            g = build(f'def f(x): return x>={t}')
            ids[t] = lib.save(f't{t:03}',snapshot(g,'f'),signature=[['Qty'],'Eligible'])['id']
        job = dict(schema='seed-job-1', name='chosen',boundary=[[0,n+1]],
                   question_policy=policy,types=dict(inputs=['Qty'],output='Eligible'),
                   checks=[[[n+1],True]])
        paths = []
        def walk(active, examples, runs, asked):
            r = develop(lib,dict(job,examples=examples))
            if len(active)==1:
                assert r['status']=='candidate' and r['candidate']==ids[active[0]]
                paths.append((len(asked),runs))
                return
            assert r['status']=='need_example',r['status']
            q = r['question']['args'][0]
            assert q not in asked
            count = r['trace'][-1]['runs']
            for answer in (False,True):
                remaining = [t for t in active if (q>=t)==answer]
                assert remaining
                walk(remaining,examples+[[[q],answer]],runs+count,asked+[q])
            return q
        first = walk(list(ids),[[[0],False],[[n],True]],0,[])
        questions,work = zip(*paths)
        return dict(policy=policy,n=n,first_input=first,identified=len(paths),
                    mean_questions=sum(questions)/n,max_questions=max(questions),
                    histogram=dict(sorted(Counter(questions).items())),
                    mean_question_runs=sum(work)/n)
    finally:
        lib.db.close()


if __name__=='__main__':
    print(json.dumps([trial(n,p) for n in (8,16,100) for p in
                      (('first','information') if n<=16 else ('information',))],indent=2))
