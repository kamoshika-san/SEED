"""Enumerate nested calls in increasing order of total call count."""
from itertools import product
from copy import deepcopy
from discovery import key, validate
from seed import run


def partitions(total, slots):
    if slots == 0:
        if not total:
            yield ()
    elif slots == 1:
        yield (total,)
    else:
        for i in range(total + 1):
            for rest in partitions(total-i, slots-1):
                yield (i, *rest)


def synth(lib, cases, checks=None, *, refs=None, depth=3, limit=20000,
          budget=10000, select=None, apply_as=None, capture=None):
    from library import digest, link, snapshot
    if not 1 <= depth <= 5 or limit < 1 or budget < 1:
        raise ValueError('use 1 to 5 calls and positive limits')
    arity, tests = validate(cases)
    extra = []
    if checks is not None:
        n, extra = validate(checks)
        if n != arity or {key(a) for a,_ in tests} & {key(a) for a,_ in extra}:
            raise ValueError('checks need distinct inputs of the same arity')
    if apply_as is not None and not extra:
        raise ValueError('saving requires --check')
    if refs is None:
        refs = sorted({v['name'] for v in lib.history('')})
    graph, functions, seen = {}, {}, set()
    for ref in refs:
        uid = lib.resolve(ref)
        if uid in seen:
            continue
        seen.add(uid)
        obj = lib.get(uid)
        alias = 'op'+str(len(functions))
        graph.update(link(obj,alias))
        count = len(graph[alias]['params'])
        if count > 8:
            raise ValueError('use --use to restrict search to functions with <=8 arguments')
        functions[alias] = (ref, uid, count)
    params = [f'p{i}' for i in range(arity)]
    graph['root'] = dict(params=params,entry=0,nodes=[[0,'return',None]])
    levels = [[(['read',p], p) for p in params]]
    result = dict(tried=0, complete=True, candidates=[], cases=len(tests),
                  checks=len(extra), functions=len(functions), limited=0)
    found = {}

    def matches(g, root, suite):
        for args, expected in suite:
            out = run(g, root, args, budget=budget)
            if not out['ok']:
                if out['detail'] in ('depth limit','step limit') or out['error']=='RecursionError':
                    result['complete'] = False
                    result['limited'] += 1
                return False
            if key(out['value']) != expected:
                return False
        return True

    for cost in range(1, depth+1):
        layer = []
        for alias, (ref, uid, count) in functions.items():
            for sizes in partitions(cost-1, count):
                for children in product(*(levels[s] for s in sizes)):
                    if result['tried'] >= limit:
                        return dict(result,status='incomplete',complete=False)
                    result['tried'] += 1
                    expr = ['call', alias, *(deepcopy(child[0]) for child in children)]
                    label = ref+'('+','.join(child[1] for child in children)+')'
                    graph['root']['nodes'][0][2] = expr
                    if matches(graph,'root',tests):
                        obj = snapshot(graph,'root')
                        ident = digest(obj)
                        if ident not in found:
                            found[ident] = obj
                            result['candidates'].append(dict(id=ident,expression=label,calls=cost))
                    if cost < depth:
                        layer.append((expr,label))
        if found:
            break
        levels.append(layer)
    if not result['complete']:
        return dict(result,status='incomplete')
    if not found:
        return dict(result,status='no_match')
    if select is None:
        if len(found) != 1:
            return dict(result,status='ambiguous')
        select = next(iter(found))
    if select not in found:
        raise ValueError('selected ID is not among current minimum-cost matches')
    obj = found[select]
    result['selected'] = select
    if not matches(obj['graph'],'f0',tests+extra):
        return dict(result,status='rejected' if result['complete'] else 'incomplete')
    if capture is not None:
        capture.append(obj)
    if apply_as is None:
        return dict(result,status='candidate')
    with lib.db:
        lib.db.execute('BEGIN IMMEDIATE')
        if lib.db.execute('SELECT 1 FROM versions WHERE name=?',(apply_as,)).fetchone():
            raise ValueError('choose a new name')
        for ref, uid, _ in functions.values():
            if lib.resolve(ref) != uid:
                raise ValueError('dependency changed during search')
        saved = lib.store_version(apply_as,obj,immutable=True)
    return dict(result,status='registered',saved=saved)
