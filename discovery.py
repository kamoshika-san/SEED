"""Behavioral lookup over trusted local SEED snapshots."""
import json
from seed import run


def literal(v):
    return type(v) in (bool, int) or (isinstance(v, list) and all(map(literal, v)))


def key(v):
    # JSON separates true from 1, including at nested list positions.
    return json.dumps(v, separators=(',', ':'))


def validate(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError('expected non-empty array of [arguments, output] pairs')
    unique = {}
    arity = None
    for i, case in enumerate(cases):
        if not isinstance(case, list) or len(case) != 2 or not isinstance(case[0], list):
            raise ValueError(f'invalid pair at index {i}')
        args, expected = case
        if not literal(case):
            raise ValueError(f'unsupported value at index {i}')
        if arity is not None and arity != len(args):
            raise ValueError(f'inconsistent arity at index {i}')
        arity = len(args)
        k = key(args)
        if k in unique and unique[k][1] != key(expected):
            raise ValueError(f'contradictory example at index {i}')
        unique[k] = (args, key(expected))
    return arity, list(unique.values())


def incompatible_args(fn, args):
    """Recognize a few unconditional incompatible input shapes, not runtime faults."""
    if fn['entry'] != 0 or len(fn['nodes']) != 1:
        return False
    _, tag, expr = fn['nodes'][0]
    if tag != 'return' or len(expr) != 3:
        return False
    op, a, b = expr
    if a[0]=='read' and b[0]=='const' and type(b[1]) is int and a[1] in fn['params']:
        value = args[fn['params'].index(a[1])]
        if op=='getitem':
            return type(value) is not list
        if op in ('add','sub','floordiv','mod'):
            return type(value) is list
    return False


def find(lib, cases, *, history=False, budget=100000, refs=None):
    arity, tests = validate(cases)
    if budget <= 0:
        raise ValueError('budget must be positive')
    groups = {}
    seen = set()
    for item in (() if refs is not None else lib.history('')):
        name = item['name']
        if not history and name in seen:
            continue
        seen.add(name)
        groups.setdefault(item['id'], []).append(f"{name}@{item['version']}")
    if refs is not None:
        for ref in refs:
            groups.setdefault(lib.resolve(ref), []).append(ref)
    matches, errors = [], []
    skipped = calls = skipped_domain = 0
    for uid, refs in groups.items():
        index = None
        try:
            graph = lib.get(uid)['graph']
            if len(graph['f0']['params']) != arity:
                skipped += 1
                continue
            if any(incompatible_args(graph['f0'],args) for args,_ in tests):
                skipped_domain += 1
                continue
            for index, (args, expected) in enumerate(tests):
                calls += 1
                out = run(graph, 'f0', args, budget=budget)
                if not out['ok']:
                    errors.append(dict(refs=refs, case=index, error=out['error'],
                                       detail=out['detail']))
                    break
                if key(out['value']) != expected:
                    break
            else:
                matches.append(dict(id=uid, refs=refs))
        except (KeyError, ValueError, TypeError, IndexError, RecursionError) as e:
            errors.append(dict(refs=refs, case=index, error=type(e).__name__, detail=str(e)))
    return dict(matches=matches, errors=errors, complete=not errors,
                stats=dict(objects=len(groups), skipped_arity=skipped,
                           distinct_cases=len(tests), calls=calls,
                           skipped_domain=skipped_domain))
