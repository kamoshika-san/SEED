"""Aggregate complete paired runs. Validate accounting, never infer missing usage."""
import json
import sys

ARMS = ('python','library','seed')
STAGES = ('setup','quote','machine','document','history','ui')
REPEATS = 3
COUNTS = {'input','output','interventions','minutes','regressions','false_accepts'}


def require(condition,message):
    if not condition:
        raise ValueError(message)


def score(log):
    require(log.get('meter') in ('usage','body'),'unknown meter')
    require(type(log.get('snapshot')) is str and log['snapshot'].strip(),'missing model')
    require(type(log.get('budget')) is int and log['budget']>0,'missing common output limit')
    expected = {(a,r,s) for a in ARMS for r in range(1,REPEATS+1) for s in STAGES}
    rows = {}
    for row in log['rows']:
        require(set(row)==COUNTS|{'arm','repeat','stage','passed','autonomous'},'bad fields')
        k = row['arm'],row['repeat'],row['stage']
        require(type(k[1]) is int and k in expected and k not in rows,'invalid or duplicate stage')
        require(all(type(row[f]) is int and row[f]>=0 for f in COUNTS),'bad count')
        require(row['output']<=log['budget'],'stage budget exceeded')
        require(type(row['passed']) is bool and type(row['autonomous']) is bool,'bad flags')
        if row['stage']=='setup':
            require(not row['passed'] and not row['autonomous'],'setup is never a success')
        if row['passed']:
            require(not row['regressions'] and not row['false_accepts'],'invalid pass')
        if row['autonomous']:
            require(row['passed'] and not row['interventions'],'invalid autonomous success')
        rows[k] = row
    require(set(rows)==expected,'missing paired stages')
    totals = {}
    for arm in ARMS:
        data = [r for k,r in rows.items() if k[0]==arm]
        t = {f:sum(r[f] for r in data) for f in sorted(COUNTS|{'passed','autonomous'})}
        t['tokens'] = t['input']+t['output']
        t['per_pass'] = t['tokens']/t['passed'] if t['passed'] else None
        require(t['tokens']>0,'empty run')
        totals[arm] = t
    seed = totals['seed']
    controls = [totals[a] for a in ARMS[:2]]
    if log['meter']!='usage' or not all(c['passed'] for c in controls):
        decision = 'pending'
    elif (seed['regressions'] or seed['false_accepts']
          or any(seed['passed']<c['passed'] or seed['autonomous']<c['autonomous'] for c in controls)):
        decision = 'review_quality'
    elif any(seed['interventions']>c['interventions'] or seed['minutes']>c['minutes'] for c in controls):
        decision = 'review_intervention'
    elif all(5*seed['tokens']*c['passed']<=4*c['tokens']*seed['passed'] for c in controls):
        decision = 'replicate'
    else:
        decision = 'review_cost'
    return dict(decision=decision,arms=totals)


if __name__=='__main__':
    with open(sys.argv[1],encoding='utf8') as source:
        print(json.dumps(score(json.load(source)),indent=2))
