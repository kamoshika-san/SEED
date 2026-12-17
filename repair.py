"""Bounded, one-edit repair of trusted SEED snapshots."""
from copy import deepcopy
from discovery import key, validate
from seed import run

GROUPS = [('add','sub','mul','floordiv','mod'), ('eq','ne','lt','le','gt','ge')]


def edits(expr, path):
    tag = expr[0]
    if tag == 'const' and type(expr[1]) is int:
        n = expr[1]
        for target in sorted({0, 1, n-1, n+1} - {n}):
            if target >= 0:
                yield path+[1], n, target
    for group in GROUPS:
        if tag in group:
            for op in group:
                if op != tag:
                    yield path+[0], tag, op
    for i, child in enumerate(expr):
        if isinstance(child, list):
            yield from edits(child, path+[i])


def variants(obj):
    for idx, node in enumerate(obj['graph']['f0']['nodes']):
        pos = 3 if node[1] == 'set' else 2
        for path, old, new in edits(node[pos], [idx,pos]):
            variant = deepcopy(obj)
            target = variant['graph']['f0']['nodes']
            for i in path[:-1]:
                target = target[i]
            target[path[-1]] = new
            yield variant, dict(path=path, old=old, new=new)


def repair(lib, ref, cases, checks=None, *, limit=128, budget=10000, apply_as=None, capture=None):
    from library import digest
    if limit < 1 or budget < 1:
        raise ValueError('limit and budget must be positive')
    obj = lib.get(ref)
    arity, tests = validate(cases)
    if len(obj['graph']['f0']['params']) != arity:
        raise ValueError('wrong number of arguments')
    extra = []
    if checks is not None:
        n, extra = validate(checks)
        if n != arity or {key(a) for a,_ in tests} & {key(a) for a,_ in extra}:
            raise ValueError('checks need distinct inputs of the same arity')
    if apply_as is not None and not extra:
        raise ValueError('registration requires --check with separate examples')
    report = dict(base=digest(obj), cases=len(tests), checks=len(extra),
                  failures=[], candidates=[], tried=0, complete=True, limited=0)
    def failures(candidate, suite):
        for i,(args, expected) in enumerate(suite):
            out = run(candidate['graph'],'f0',args,budget=budget)
            if not out['ok']:
                if out['detail'] in ('depth limit','step limit') or out['error']=='RecursionError':
                    report['complete'] = False
                    report['limited'] += 1
                yield dict(case=i,error=out['error'],detail=out['detail'])
            elif key(out['value']) != expected:
                yield dict(case=i,actual=out['value'])
    report['failures'] = list(failures(obj,tests))
    if not report['failures']:
        report['check_failures'] = list(failures(obj,extra))
        if not report['complete']:
            return dict(report,status='incomplete')
        return dict(report,status='rejected' if report['check_failures'] else 'passing')
    accepted = None
    for candidate, change in variants(obj):
        if report['tried'] >= limit:
            report['complete'] = False
            break
        report['tried'] += 1
        if next(failures(candidate,tests),None) is not None:
            continue
        report['candidates'].append(dict(edit=change,id=digest(candidate)))
        accepted = candidate
    count = len(report['candidates'])
    if not report['complete']:
        return dict(report,status='incomplete')
    if count != 1:
        return dict(report,status='ambiguous' if count else 'no_match')
    # Separate checks never break a tie between competing patches.
    report['check_failures'] = list(failures(accepted,extra))
    if report['check_failures']:
        return dict(report,status='rejected' if report['complete'] else 'incomplete')
    if capture is not None:
        capture.append(accepted)
    if apply_as is None:
        return dict(report,status='candidate')
    with lib.db:
        lib.db.execute('BEGIN IMMEDIATE')
        if lib.resolve(ref) != report['base']:
            raise ValueError('base changed during search')
        if lib.db.execute('SELECT 1 FROM versions WHERE name=?',(apply_as,)).fetchone():
            raise ValueError('choose a new name')
        saved = lib.store_version(apply_as,accepted,immutable=True)
    return dict(report,status='registered',saved=saved)
