"""Offline replay of four policies. No provider calls or synthetic usage records."""
import json
from pathlib import Path
import sys
from contextlib import ExitStack

ROOT = Path(__file__).resolve().parents[2]
PREV = ROOT/'research'/'09'
sys.path[:0] = [str(ROOT), str(PREV)]
import replay as pilot
from local_first import resolve
from library import Library, snapshot
from seed import build


def shared_library():
    lib = Library(':memory:')
    for task, spec in pilot.CASES.items():
        g = build(spec['source'])
        for name, signature in spec['sig'].items():
            lib.save(task+'_'+name, snapshot(g, name), signature=signature)
    return lib


def replay():
    import tiktoken
    count = lambda s: len(tiktoken.get_encoding('o200k_base').encode(s))
    submissions = json.loads((PREV/'submissions.json').read_text())
    original = pilot.report(submissions)
    if original != json.loads((PREV/'results.json').read_text()):
        raise ValueError('control replay mismatch')
    totals = {}
    for label, arm in [('A','python'), ('B','seed')]:
        t = original['totals'][arm]
        totals[label] = dict(passed=t['passed'], messages=sum(len(s['answers']) for s in submissions
                             if s['arm']==arm), text=t['visible_tokens'], regressions=t['regressions'])
    rows = []
    for label, arm, backend in [('C','seed','seed'), ('D','python','python')]:
        results = []
        for t in submissions:
            if t['arm'] != arm:
                continue
            task = t['task']
            spec = pilot.CASES[task]
            job = dict(schema='seed-job-1', name='answer', limits={'calls':5},
                       types=dict(inputs=spec['inputs'],output='Result'),
                       examples=spec['examples'], checks=spec['checks'])
            with ExitStack() as stack:
                lib = shared_library()
                stack.callback(lib.db.close)
                fixture = (pilot.FrozenPython if arm=='python' else pilot.FrozenSEED)(spec)
                stack.callback(fixture.close)

                def answer(request):
                    # This frozen sample contains one reply per trial.
                    if len(t['answers']) != 1:
                        raise ValueError('unexpected replay length')
                    return fixture.candidate(task, json.loads(t['answers'][0]))

                report, fn = resolve(lib, job, backend=backend, fallback=answer)
                text = 0
                if report['requests']:
                    text = count(pilot.prompt(task,arm))+count(t['answers'][0])
                if fn and report['route']=='local':
                    saved = pilot.develop(lib,job,report['plan'])
                    assert saved['status']=='registered'
                    if backend=='seed':
                        fixture.pending = lib.get('answer')
                if fn:
                    fn = fixture.save(fn)
                hidden = pilot.hidden(task,{tuple(a) for a,_ in spec['examples']+spec['checks']})
                passed = sum(pilot.lhs_matches(fn,a,pilot.reference(task,a,True))
                             for a in hidden) if fn else 0
                old = fixture.old()
                regressions = sum(not pilot.lhs_matches(old,a,pilot.reference(task,a,False))
                                  for a in hidden)
                results.append(dict(arm=label, task=task, repeat=t['repeat'], route=report['route'],
                                    messages=report['requests'], text=text, correct=passed,
                                    regressions=regressions))
        rows.extend(results)
        totals[label] = dict(passed=sum(r['correct']==80 and not r['regressions'] for r in results),
                             **{k:sum(r[k] for r in results) for k in ('messages','text','regressions')})
    return dict(meter='historical message text only, conditional replay', provider_calls=0,
                formal_gate='unmeasured', totals=totals, local_routes=rows)


if __name__ == '__main__':
    print(json.dumps(replay(),indent=2))
