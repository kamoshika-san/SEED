from fractions import Fraction
from itertools import product
from math import ceil, floor

RATES = [0,1,500,1000,2500,3333,9999]
VALUES = [0,1,5,9,10,19,90,101,7777]
GRIDS = {
    'A': ([0,1,2,59,60,61,121],[0,1,59,60,61,601],[10,11,700],[0,1,10],[1,3,60,91]),
    'B': (VALUES,RATES,RATES+[10000],RATES+[10000]),
    'C': (VALUES,VALUES,RATES+[10000]),
    'D': ([0,1,3,12],VALUES,VALUES,RATES)
}
PARAMS = dict(A='trasl',B='cmdb',C='pqb',D='nufm')


def expected(task,x,y,z,w=None,v=None):
    if task=='A':
        return ceil(Fraction(x*y,60))+ceil(Fraction(x*(z-w),v))
    if task=='B':
        base = ceil(x/(1-Fraction(y,10000)))
        due = base-min(90,floor(base*Fraction(z,10000)))
        return floor(due*(1+Fraction(w,10000)))
    if task=='C':
        return sum(floor(line*(1+Fraction(z,10000))+Fraction(1,2)) for line in (x,y))
    if task=='D':
        return ceil((x*y+z)*(1+Fraction(w,10000)))
    raise ValueError(task)


def cases(task):
    for row in product(*GRIDS[task]):
        yield row,expected(task,*row)
