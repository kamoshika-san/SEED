"""Bounded ambiguity witnesses for integer jobs. No inferred answer is ground truth."""
from copy import deepcopy
from itertools import chain
from discovery import key
from seed import run

FLIP = {'lt':'le', 'le':'lt', 'gt':'ge', 'ge':'gt'}
MAX_EDITS = 32
MAX_PROBES = 128
MAX_RUNS = 2048


def changes(e, path):
    tag = e[0]
    if tag in FLIP:
        yield path, [FLIP[tag], *e[1:]], 'comparison'
    if tag == 'floordiv':
        x, d = e[1:]
        zero = ['const', 0]
        # ceil(x/d) = -floor(-x/d), including negative operands.
        yield path, ['sub',zero,['floordiv',['sub',zero,x],d]], 'round_up'
        if (x[0]=='sub' and x[1][0]=='add' and x[1][2]==d
                and x[2]==['const',1]):
            yield path, ['floordiv',x[1][1],d], 'round_down'
        if (x[0]=='add' and d[0]=='const' and type(d[1]) is int
                and x[2]==['const',d[1]-1]):
            yield path, ['floordiv',x[1],d], 'round_down'
    for i, child in enumerate(e[1:],1):
        if isinstance(child,list):
            yield from changes(child,path+[i])


def sites(graph):
    for name, fn in graph.items():
        for i, node in enumerate(fn['nodes']):
            pos = 3 if node[1]=='set' else 2
            yield from changes(node[pos], [name,'nodes',i,pos])


def variants(graph):
    for path, replacement, kind in sites(graph):
        other = deepcopy(graph)
        cursor = other
        for part in path[:-1]:
            cursor = cursor[part]
        cursor[path[-1]] = replacement
        yield other, kind


def probes(cases, bounds, graph):
    seen = {tuple(args) for args,_ in cases}
    def literals(e):
        if e[0]=='const' and type(e[1]) is int:
            yield e[1]
        for child in e[1:]:
            if isinstance(child,list):
                yield from literals(child)
    values = dict.fromkeys([0,1,-1])
    for fn in graph.values():
        for node in fn['nodes']:
            for c in literals(node[3 if node[1]=='set' else 2]):
                for value in (c,c+1,c-1):
                    values[value] = None
                if len(values)>=MAX_PROBES:
                    break
    for neighbors in (True,False):
        for args,_ in cases:
            for i,(low,high) in enumerate(bounds):
                for value in ((args[i]+1,args[i]-1) if neighbors else values):
                    row = (*args[:i],value,*args[i+1:])
                    if low<=value<=high and row not in seen:
                        seen.add(row)
                        yield list(row)


class Exhausted(Exception):
    pass


def inspect_boundary(graph, cases, checks, bounds, budget, rivals=None):
    """Audit after independent validation. Never use a check to select a winner."""
    stats = dict(edits=0, probes=0, runs=0)
    def evaluate(g, args):
        if stats['runs'] >= MAX_RUNS:
            raise Exhausted
        stats['runs'] += 1
        result = run(g,'f0',args,budget=budget)
        if result.get('detail') in ('step limit','depth limit') or result.get('error')=='RecursionError':
            raise Exhausted
        return result

    try:
        survivors = []
        alternatives = variants(graph) if rivals is None else rivals
        for g, kind in alternatives:
            if stats['edits'] >= MAX_EDITS:
                raise Exhausted
            stats['edits'] += 1
            if rivals is None:
                for args, expected in chain(cases,checks):
                    out = evaluate(g,args)
                    if not out['ok'] or key(out['value']) != expected:
                        break
                else:
                    survivors.append((g,kind))
            else:
                survivors.append((g,kind))
        if survivors:
            for row in probes(cases+checks,bounds,graph):
                if stats['probes'] >= MAX_PROBES:
                    raise Exhausted
                stats['probes'] += 1
                base = evaluate(graph,row)
                if not base['ok']:
                    continue
                for other,kind in survivors:
                    alt = evaluate(other,row)
                    if alt['ok'] and key(base['value']) != key(alt['value']):
                        return 'need_example',stats,dict(args=row,kind=kind,
                            outputs=[base['value'],alt['value']])
        return 'no_witness',stats,None
    except Exhausted:
        return 'incomplete',stats,None
