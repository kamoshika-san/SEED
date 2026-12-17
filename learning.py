"""Extract repeated integer expression trees from SEED library roots."""
from itertools import product
from seed import run

ARITH = {'add': '+', 'sub': '-', 'mul': '*', 'floordiv': '//', 'mod': '%'}
PROBES = (-2, 0, 1, 2, 7, 10, 21)


def normalize(expr):
    names = {}

    def convert(e):
        tag = e[0]
        if tag == 'read':
            return ('read', names.setdefault(e[1], f'p{len(names)}'))
        if tag == 'const' and type(e[1]) is int:
            return tuple(e)
        if tag in ARITH:
            return (tag, convert(e[1]), convert(e[2]))
        raise ValueError('outside arithmetic subset')

    return convert(expr), list(names)


def parts(expr):
    if isinstance(expr, (list, tuple)):
        if expr[0] in ARITH:
            yield expr
        for child in expr[1:]:
            yield from parts(child)


def render(e):
    if e[0] == 'read':
        return e[1]
    if e[0] == 'const':
        return str(e[1])
    return f'({render(e[1])}{ARITH[e[0]]}{render(e[2])})'


def restore(e, names):
    if e[0] == 'read':
        return ['read', names[int(e[1][1:])]]
    if e[0] == 'const':
        return list(e)
    return [e[0], restore(e[1], names), restore(e[2], names)]


def verify(fn, origins):
    # Check the generated code against every original tree, then exercise the VM.
    body = fn['nodes'][0][2]
    for expr, args, _ in origins:
        if restore(body, args) != expr:
            raise ValueError('structural mismatch')
    ok = errors = 0
    for values in product(PROBES, repeat=len(fn['params'])):
        result = run({'f0': fn}, 'f0', values)
        for expr, args, _ in origins:
            ref = dict(params=args, entry=0, nodes=[[0, 'return', expr]])
            if result != run({'f0': ref}, 'f0', values):
                raise ValueError('behavior mismatch')
        if result['ok']:
            ok += 1
        else:
            errors += 1
    return dict(passed=ok, exceptions=errors)


def learn(lib, apply=False, minimum=2):
    from library import build, digest, snapshot
    if minimum < 2:
        raise ValueError('minimum must be at least 2')
    groups, seen, roots = {}, set(), set()
    for item in lib.history(''):
        name, uid = item['name'], item['id']
        if name in seen or name.startswith('seed_auto_'):
            continue
        seen.add(name)
        if uid in roots:
            continue
        roots.add(uid)
        fn = lib.get(uid)['graph']['f0']
        for idx, node in enumerate(fn['nodes']):
            for expr in parts(node[3 if node[1] == 'set' else 2]):
                try:
                    pattern, args = normalize(expr)
                except ValueError:
                    continue
                if 1 <= len(args) <= 3 and sum(1 for _ in parts(pattern)) >= 2:
                    site = dict(ref=f"{name}@{item['version']}", node=idx, args=args)
                    groups.setdefault(pattern, {}).setdefault(uid, (expr, args, site))
    # Suppress a smaller tree only when covered by a larger one in all roots.
    candidates = [k for k, sites in groups.items() if len(sites) >= minimum]
    covered = set()
    reports = []
    for pattern in sorted(candidates, key=lambda k: -sum(1 for _ in parts(k))):
        if pattern in covered:
            continue
        origins = list(groups[pattern].values())
        params = ','.join(f'p{i}' for i in range(len(origins[0][1])))
        source = f'def extracted({params}): return {render(pattern)}'
        obj = snapshot(build(source), 'extracted')
        checks = verify(obj['graph']['f0'], origins)
        if not checks['passed']:
            continue
        for sub in list(parts(pattern))[1:]:
            key, _ = normalize(sub)
            if key in groups and groups[key].keys() == groups[pattern].keys():
                covered.add(key)
        uid = digest(obj)
        name = 'seed_auto_' + uid[7:23]
        reports.append(dict(name=name, id=uid, source=source, checks=checks,
                            origins=[o[2] for o in origins], status='preview'))
    if apply:
        with lib.db:
            lib.db.execute('BEGIN IMMEDIATE')
            for rec in reports:
                obj = snapshot(build(rec['source']), 'extracted')
                saved = lib.store_version(rec['name'], obj, immutable=True)
                rec['status'] = 'existing' if saved['existing'] else 'registered'
    return dict(roots=len(roots), candidates=reports)
