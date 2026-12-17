"""Enumerate nested calls in increasing order of total call count."""
from itertools import product
from copy import deepcopy
from discovery import key, validate
from seed import run
from type_scope import partitions
from value_join import accelerator
from hybrid_join import search_hybrid


def is_plain_product(fn):
    """Only a verified return of its two arguments' product is symmetric here."""
    params = fn['params']
    nodes = fn['nodes']
    if len(params) != 2 or fn['entry'] != 0 or len(nodes) != 1:
        return False
    first, second = (['read', p] for p in params)
    expr = nodes[0][2]
    return nodes[0][1] == 'return' and expr in (
        ['mul', first, second], ['mul', second, first])


def synth(lib, cases, checks=None, *, refs=None, depth=3, limit=20000,
          budget=10000, select=None, apply_as=None, capture=None, canonical_mul=False, typed=None, value_join=False, partial_join=False):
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
    symmetric = set()
    if typed is not None:
        input_types,target,signatures=typed
        if len(input_types)!=arity or set(refs)!=set(signatures):
            raise ValueError('typed synthesis needs matching, scoped references')
    port_types = {}
    for ref in refs:
        uid = lib.resolve(ref)
        sig=signatures[ref] if typed is not None else None
        identity=(uid,sig)
        if identity in seen:
            continue
        seen.add(identity)
        obj = lib.get(uid)
        alias = 'op'+str(len(functions))
        graph.update(link(obj,alias))
        count = len(graph[alias]['params'])
        if count > 8:
            raise ValueError('use --use to restrict search to functions with <=8 arguments')
        functions[alias] = (ref, uid, count)
        if sig is not None:
            if len(sig[0])!=count:
                raise ValueError('type signature arity mismatch: '+ref)
            port_types[alias]=sig
        if (canonical_mul and is_plain_product(graph[alias])
                and (sig is None or sig[0][0]==sig[0][1])):
            symmetric.add(alias)
    params = [f'p{i}' for i in range(arity)]
    graph['root'] = dict(params=params,entry=0,nodes=[[0,'return',None]])
    levels = [[(['read',p], p) for p in params]]
    typed_levels = [{}]
    if typed is not None:
        for item,kind in zip(levels[0],input_types):
            typed_levels[0].setdefault(kind,[]).append(item)
    result = dict(tried=0, complete=True, candidates=[], cases=len(tests),
                  checks=len(extra), functions=len(functions), limited=0)
    found = {}
    if canonical_mul or typed is not None:
        result.update(enumerated=0, deduplicated=0)
    enumerated = 0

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

    engine = search_hybrid if partial_join else accelerator
    fast = engine(graph,port_types,input_types,target,tests,limit,budget) if (
        value_join and typed is not None and depth >= 3) else None
    if value_join:
        result['value_join'] = {'status':'fallback'}
    if fast is not None:
        triples, counters = fast
        result['value_join'] = dict(status='hybrid' if partial_join else 'exact', **counters)
        result['limited'] += counters['limited']
        result['complete'] = counters['complete']
        for head,middle,tail,indices,unit in triples:
            hargs=[['read',params[i]] for i in indices]
            expr=['call',tail,['call',middle,['call',head,*hargs],['read',params[unit]]]]
            graph['root']['nodes'][0][2]=expr
            result['tried']+=1
            if not matches(graph,'root',tests):
                continue
            obj=snapshot(graph,'root')
            ident=digest(obj)
            if ident not in found:
                head_ref,middle_ref,tail_ref=(functions[a][0] for a in (head,middle,tail))
                params_label=','.join(params[i] for i in indices)
                label=f'{tail_ref}({middle_ref}({head_ref}({params_label}),{params[unit]}))'
                found[ident]=obj
                result['candidates'].append(dict(id=ident,expression=label,calls=3))
    else:
        for cost in range(1, depth+1):
            layer = []
            typed_layer = {}
            symmetric_seen = set()
            for alias, (ref, uid, count) in functions.items():
                arg_types,output=port_types[alias] if typed is not None else (None,None)
                for sizes in partitions(cost-1, count):
                    if typed is None:
                        pools=(levels[s] for s in sizes)
                    else:
                        pools=(typed_levels[s].get(kind,()) for s,kind in zip(sizes,arg_types))
                    for children in product(*pools):
                        if enumerated >= limit:
                            return dict(result,status='incomplete',complete=False)
                        enumerated += 1
                        if canonical_mul or typed is not None:
                            result['enumerated'] = enumerated
                        if alias in symmetric and any(x[0][0]=='read' for x in children):
                            # A parameter read cannot fail. Do not reorder two calls:
                            # the order in which their errors occur is observable.
                            children = tuple(sorted(children,
                                key=lambda child: (child[0][0]=='read', key(child[0]))))
                            symkey = (alias, key([child[0] for child in children]))
                            if symkey in symmetric_seen:
                                result['deduplicated'] += 1
                                continue
                            symmetric_seen.add(symkey)
                        expr = ['call', alias, *(deepcopy(child[0]) for child in children)]
                        label = ref+'('+','.join(child[1] for child in children)+')'
                        graph['root']['nodes'][0][2] = expr
                        root_match = typed is None or output==target
                        if root_match:
                            result['tried'] += 1
                        if root_match and matches(graph,'root',tests):
                            obj = snapshot(graph,'root')
                            ident = digest(obj)
                            if ident not in found:
                                found[ident] = obj
                                result['candidates'].append(dict(id=ident,expression=label,calls=cost))
                        if cost < depth:
                            if typed is None:
                                layer.append((expr,label))
                            else:
                                typed_layer.setdefault(output,[]).append((expr,label))
            if found:
                break
            levels.append(layer)
            typed_levels.append(typed_layer)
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
