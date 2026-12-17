"""Choose one distinguishing input among direct library matches."""
from math import fsum, log2
from boundary import MAX_PROBES, MAX_RUNS, probes
from discovery import key
from seed import run

MAX_CANDIDATES = 128


def inputs(cases, checks, bounds, graph):
    """Try midpoints across observed transitions, then existing boundary probes."""
    seen = {tuple(a) for a,_ in cases+checks}
    for i in range(len(bounds)):
        groups = {}
        for args, y in cases:
            rest = tuple(args[:i]+args[i+1:])
            groups.setdefault(rest, []).append((args[i], y))
        for rest, rows in sorted(groups.items()):
            rows.sort()
            for (a,left),(b,right) in zip(rows,rows[1:]):
                if left != right:
                    row = rest[:i]+((a+b)//2,)+rest[i:]
                    if row not in seen:
                        seen.add(row)
                        yield list(row)
    for row in probes(cases+checks,bounds,graph):
        if tuple(row) not in seen:
            seen.add(tuple(row))
            yield row
    if len(bounds)==1:
        lo,hi = bounds[0]
        if hi-lo < MAX_PROBES:
            for x in range(lo,hi+1):
                if (x,) not in seen:
                    yield [x]


def rank(outputs):
    """One vote per content ID. Prefer smaller worst-case groups on a tie."""
    counts = {}
    for value in outputs:
        k = key(value)
        counts[k] = counts.get(k,0)+1
    n = len(outputs)
    sizes = sorted(counts.values())
    entropy = fsum((s/n)*log2(n/s) for s in sizes)
    return entropy, -max(sizes), -sum(s*s for s in sizes)


def boolean_result(graph):
    # Under integer/list/bool SEED semantics every successful comparison is bool.
    returns = [node[2] for node in graph['f0']['nodes'] if node[1]=='return']
    return bool(returns) and all(e[0] in ('eq','ne','lt','le','gt','ge')
                                 or (e[0]=='const' and type(e[1]) is bool)
                                 for e in returns)


def choose(lib, matches, cases, checks, bounds, budget):
    n = len(matches)
    stats = dict(candidates=n, runs=0, probes=0, skipped=0, truncated=False)
    if n > MAX_CANDIDATES:
        return 'incomplete',dict(stats,truncated=True),None
    graphs = [lib.get(m['id'])['graph'] for m in matches]
    binary = all(map(boolean_result,graphs))
    best, question = (0,0,0), None
    for row in inputs(cases, checks, bounds, graphs[0]):
        if stats['probes'] >= MAX_PROBES or stats['runs']+n > MAX_RUNS:
            stats['truncated'] = True
            break
        stats['probes'] += 1
        outputs = []
        for graph in graphs:
            result = run(graph, 'f0', row, budget=budget)
            stats['runs'] += 1
            if not result['ok']:
                stats['skipped'] += 1
                break
            outputs.append(result['value'])
        else:
            score = rank(outputs)
            if score > best:
                best = score
                distinct = {key(x):x for x in outputs}
                question = dict(args=row, kind='information', outputs=list(distinct.values()),
                                bits=round(score[0],6), worst_remaining=-score[1])
                if len(distinct)==n or (binary and -score[1]==(n+1)//2):
                    break
    if question:
        return 'need_example',stats,question
    if stats['truncated'] or stats['skipped']:
        return 'incomplete',stats,None
    return 'ambiguous',stats,None
