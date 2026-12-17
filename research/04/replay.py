"""Replay the tuned submissions against the locked research/03 control."""
from importlib.util import spec_from_file_location, module_from_spec
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
PREVIOUS=HERE.parent/'03'
spec=spec_from_file_location('pilot',PREVIOUS/'replay.py')
pilot=module_from_spec(spec)
spec.loader.exec_module(pilot)
sys.path.insert(0,str(HERE.parents[1]))
from library import Library, snapshot
from seed import build, run
from workflow import develop, instruction_job

USE='SEED arm: return only {"use":["<helper name>", ...]}. Replace placeholders with exact helper names. No Python.'
REPAIR='SEED arm: return only {"repair":"<existing name>"}. Replace the placeholder with the exact existing function name. No Python.'


def verify(task, submission):
    spec=pilot.TRIALS[task]
    lib=Library(':memory:')
    try:
        g=build(pilot.HELPERS)
        for name in spec['names']:
            lib.save(name,snapshot(g,name))
        job=dict(schema='seed-job-1',name='answer')
        for field,rows in [('examples',spec['example']),('checks',spec['checks'])]:
            job[field]=[[list(row),pilot.oracle(task,row)] for row in rows]
        new_job=instruction_job(job,json.loads(submission))
        result=develop(lib,new_job)
        baseline=develop(lib,dict(new_job,canonical_mul=False)) if task=='compose' else {}
        if result['status']=='candidate':
            saved=develop(lib,new_job,result['plan'])
            graph=lib.get(saved['saved']['id'])['graph']
            passed=sum(run(graph,'f0',list(row))==dict(ok=True,value=pilot.oracle(task,row))
                       for row in pilot.hidden(task))
        else:
            passed=0
        stages=[stage for stage in result['trace'] if stage['stage']=='synth']
        if stages:
            stage=stages[0]
            original=baseline['trace'][-1]
            engine=dict(legacy_candidates=len(original['candidates']),
                        legacy_evaluated=original['tried'],
                        tuned_candidates=len(stage['candidates']),
                        tuned_evaluated=stage['tried'],
                        tuned_enumerated=stage['enumerated'])
        else:
            engine=None
        return passed, result['status'], engine
    finally:
        lib.db.close()


def main():
    import tiktoken
    enc=tiktoken.get_encoding('o200k_base')
    count=lambda text:len(enc.encode(text))
    rows=[]
    for item in json.loads((HERE/'submissions.json').read_text()):
        task=item['task']
        submission=item['submission']
        passed,status,engine=verify(task,submission)
        prompt=pilot.PREFIX+pilot.TRIALS[task]['shared']+(REPAIR if task=='repair' else USE)
        rows.append(dict(task=task,repeat=item['repeat'],status=status,hidden_passes=passed,
                         hidden_total=80,tokens_in=count(prompt),tokens_out=count(submission),
                         engine=engine))
    historical=json.loads((PREVIOUS/'results.json').read_text())['totals']
    new_in=sum(r['tokens_in'] for r in rows)
    new_out=sum(r['tokens_out'] for r in rows)
    good=sum(r['hidden_passes']==r['hidden_total'] for r in rows)
    report=dict(encoding='o200k_base',previous_python=historical['python'],
                previous_seed=historical['seed'],
                tuned_seed=dict(trials=len(rows),passed=good,first_passed=good,turns=len(rows),
                                input_tokens=new_in,output_tokens=new_out,visible_tokens=new_in+new_out,
                                visible_tokens_per_pass=round((new_in+new_out)/good,2) if good else None),
                trials=rows)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
