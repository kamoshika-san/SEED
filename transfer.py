"""Reuse relative failure locations as probe priorities, never as labels."""
from collections import Counter
from dataclasses import dataclass
from itertools import chain
from points_contract import Points
from seed import run


@dataclass(frozen=True)
class Transition:
    """Where a*x+b first exceeds a ceiling or falls below a floor."""
    a: int
    b: int
    limit: int
    side: str

    def __post_init__(self):
        if (not all(type(v) is int for v in (self.a,self.b,self.limit))
                or not self.a or self.side not in ('above','below')):
            raise ValueError('expected a nonconstant integer line and above/below')

    @property
    def direction(self):
        return 1 if (self.a>0)==(self.side=='above') else -1

    @property
    def edge(self):
        # Last non-violating integer when walking in direction of violation.
        sign = 1 if self.side=='above' else -1
        return self.direction * (sign*(self.limit-self.b)//abs(self.a))

    def at(self,offset):
        return self.edge+self.direction*offset


def priorities(lib,source):
    """Read only an explicitly selected source job. Export no absolute values."""
    rule = Points.parse(source)
    transition = Transition(rule.rate,0,rule.cap,'above')
    votes = Counter()
    if lib.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='point_failures'").fetchone():
        rows = lib.db.execute('SELECT x,COUNT(*) FROM point_failures WHERE scope=? AND x BETWEEN ? AND ? GROUP BY x',
                              (rule.scope,transition.edge-1,transition.edge+1))
        for x,count in rows:
            if rule.low<=x<=rule.high:
                votes[x-transition.edge] = count
    return tuple(sorted((0,-1,1),key=lambda offset:-votes[offset]))


def audit(graph,reference,transition,bounds,order=(0,-1,1),budget=3):
    """Check a frozen SEED snapshot against a trusted target-specific function."""
    lo,hi = bounds
    if (type(lo) is not int or type(hi) is not int or lo>hi
            or type(budget) is not int or not 1<=budget<=2048
            or not all(type(x) is int for x in order) or sorted(order)!=[-1,0,1]):
        raise ValueError('invalid bounds, probe order or budget')
    probes = []
    first = [transition.at(offset) for offset in order]
    rest = (x for x in range(lo,hi+1) if x not in first)
    for x in chain(first,rest):
        if not lo<=x<=hi:
            continue
        if len(probes)==budget:
            return dict(status='incomplete',probes=probes)
        probes.append(x)
        expected = reference(x)
        if type(expected) is not int:
            raise ValueError('expected integer reference')
        out = run(graph,'f0',[x],budget=10000)
        if not out['ok']:
            return dict(status='incomplete',probes=probes,reason='execution')
        actual = out['value']
        if type(actual) is not int or actual!=expected:
            return dict(status='rejected',probes=probes,expected=expected,actual=actual)
    return dict(status='passed',probes=probes)
