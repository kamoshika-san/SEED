"""Opt-in executable contract for nonnegative visits with a fixed points cap."""
from dataclasses import dataclass
from itertools import chain
import re
from library import digest, snapshot
from seed import build

MAX_INPUTS = 256
NUMBER = r'([0-9]{1,9})'
FORMS = (
    rf'来店1回につき{NUMBER}ポイント付与。ただし最大{NUMBER}ポイント。',
    rf'(?:[A-Za-z_]\w*\(x\) )?award {NUMBER} points per visit up to a total cap of {NUMBER}\.',
)


@dataclass(frozen=True)
class Points:
    rate: int
    cap: int
    low: int
    high: int
    scope: str

    @classmethod
    def parse(cls, job):
        text = job['contract']
        bounds = job.get('boundary')
        if not isinstance(text,str) or not bounds or len(bounds)!=1 or bounds[0][0]<0:
            raise ValueError('contract requires one nonnegative integer range')
        for pattern in FORMS:
            match = re.fullmatch(pattern,text,re.IGNORECASE)
            if match:
                break
        if not match:
            raise ValueError('unsupported points contract')
        rate,cap = map(int,match.groups())
        if rate==0:
            raise ValueError('rate must be positive')
        scope = digest(['points-v1',job['name'],rate,cap,bounds,job.get('types')])
        rule = cls(rate,cap,*bounds[0],scope)
        for (x,),y in job['examples']+job['checks']:
            if type(y) is not int or rule.expected(x)!=y:
                raise ValueError('contract conflicts with supplied cases')
        return rule

    def expected(self,x):
        return min(self.rate*x,self.cap)

    def generate(self):
        # Only bounded integers, never the specification text, enter the parser.
        graph = build(f'def points(x): return min({self.cap},x*{self.rate})')
        return snapshot(graph,'points')

    def audit(self,fn,known,ident):
        """Only the exact min template has a known closed form."""
        edge = self.cap//self.rate
        targets = [edge+1,edge,edge-1,self.low,self.high]
        probes = [x for x in dict.fromkeys(targets) if self.low<=x<=self.high]
        missing = [x for x in probes if x not in known]
        priority = missing+[x for x in probes if x in known]
        stats = dict(uncovered=len(missing),runs=0,domain=self.high-self.low+1)
        canonical = ident==digest(self.generate())
        stats['mode'] = 'template' if canonical else 'exhaustive'
        rest = () if canonical else (i for i in range(self.low,self.high+1) if i not in probes)
        for x in chain(priority,rest):
            if stats['runs']>=MAX_INPUTS:
                return 'incomplete',stats,None
            stats['runs'] += 1
            try:
                actual = fn(x)
            except Exception:
                return 'incomplete',stats,None
            expected = self.expected(x)
            if type(actual) is not int or actual!=expected:
                return 'rejected',stats,dict(args=[x],expected=expected,actual=actual)
        return 'passed',stats,None

    def replay(self,lib,job):
        if not lib.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='point_failures'").fetchone():
            return []
        known = {a[0] for a,_ in job['examples']+job['checks']}
        rows = lib.db.execute('SELECT DISTINCT x FROM point_failures WHERE scope=? ORDER BY x LIMIT 256',
                              (self.scope,))
        return [[[x],self.expected(x)] for (x,) in rows
                if self.low<=x<=self.high and x not in known][:32-len(job['examples'])]


def remember_failure(lib,job):
    """Reproduce the violation locally before persisting a witness. No function writes."""
    from workflow import develop
    report = develop(lib,job)
    if report['status']!='rejected' or 'counterexample' not in report:
        raise ValueError('no reproducible contract failure')
    if len(job['examples'])>=32:
        raise ValueError('no room for replay in 32 public examples')
    rule = Points.parse(job)
    x, = report['counterexample']['args']
    with lib.db:
        lib.db.execute('''CREATE TABLE IF NOT EXISTS point_failures(
            scope TEXT, candidate TEXT, x INTEGER, PRIMARY KEY(scope,candidate,x))''')
        lib.db.execute('INSERT OR IGNORE INTO point_failures VALUES(?,?,?)',
                       (rule.scope,report['candidate'],x))
    return report['counterexample']
