"""Local-first planning for trusted local libraries. No implicit network or writes."""
from copy import deepcopy
from discovery import key, literal
from seed import BUILTINS, OPS, run
from workflow import develop, brief


class Unsupported(ValueError):
    pass


def native(graph):
    """Lower a reachable acyclic single-return graph into Python callables."""
    ready, active = {}, set()

    def function(name):
        if name in BUILTINS:
            return BUILTINS[name]
        if name in ready:
            return ready[name]
        fn = graph[name]
        if (name in active or len(fn['nodes']) != 1 or fn['entry'] != 0
                or fn['nodes'][0][1] != 'return'):
            raise Unsupported('native mode needs acyclic single-return functions')
        active.add(name)
        params = fn['params']

        def lower(expr):
            op, *xs = expr
            if op == 'read':
                i = params.index(xs[0])
                return lambda values: values[i]
            if op == 'const':
                return lambda values: xs[0]
            if op == 'call':
                target = function(xs.pop(0))
            elif op == 'list':
                target = lambda *items: list(items)
            else:
                target = OPS[op]
            parts = [lower(x) for x in xs]
            return lambda values: target(*(part(values) for part in parts))

        body = lower(fn['nodes'][0][2])

        def invoke(*args):
            if len(args) != len(params):
                raise TypeError('wrong arity')
            return body(args)

        active.remove(name)
        ready[name] = invoke
        return invoke

    return function('f0')


def resolve(lib, job, *, backend='seed', fallback=None):
    """Return (report, callable or None). A fallback is trusted application code.

    The hook receives only the public examples, not the checks or the library.
    It returns a Python callable. Neither route registers anything automatically.
    """
    if backend not in ('seed', 'python'):
        raise ValueError('unknown backend')
    captured = []
    report = brief(develop(lib, job, capture=captured))
    report.update(route='stop', requests=0)
    if report['status'] == 'candidate':
        graph = captured[0]['graph']
        if backend == 'python':
            try:
                fn = native(graph)
            except Unsupported as e:
                return dict(report, status='unsupported', reason=str(e)), None
        else:
            budget = job.get('limits', {}).get('steps', 10000)

            def fn(*args):
                out = run(graph, 'f0', list(args), budget=budget)
                if not out['ok']:
                    raise ValueError(out['error'], out['detail'])
                return out['value']
        report.update(route='local', backend=backend)
    elif report['status'] == 'need_implementation':
        request = dict(name=job['name'], examples=deepcopy(job['examples']))
        if fallback is None:
            return dict(report, route='request', request=request), None
        report.update(route='fallback', requests=1)
        fn = fallback(request)
        if not callable(fn):
            raise TypeError('fallback must return a callable')
        report['status'] = 'validated_fallback'
    else:
        return report, None
    for group in ('examples', 'checks'):
        for i, (args, expected) in enumerate(job[group]):
            try:
                actual = fn(*deepcopy(args))
                valid = literal(actual) and key(actual) == key(expected)
            except Exception:
                valid = False
            if not valid:
                return dict(report, status='rejected', group=group, index=i), None
    return report, fn
