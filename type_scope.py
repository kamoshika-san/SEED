"""Bounded, exact backward pruning over explicitly declared nominal signatures."""
from collections import defaultdict
from functools import lru_cache
import re

REF = re.compile(r'(?:[^@]+@[1-9][0-9]*|sha256:[0-9a-f]{64})\Z')
MAX_CATALOG = 2000
MAX_PLANS = 100000


class ScopeLimit(Exception):
    """A bounded plan was not completed; no decisions can be made from it."""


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


def name(value):
    return isinstance(value,str) and len(value) <= 64 and value.isidentifier()


def checked_signature(sig, arity=None):
    if (not isinstance(sig,list) or len(sig)!=2 or not isinstance(sig[0],list)
            or len(sig[0])>8 or not all(map(name,sig[0])) or not name(sig[1])):
        raise ValueError('signature must be [[input types], output type]')
    if arity is not None and len(sig[0])!=arity:
        raise ValueError('signature arity does not match the function')
    return tuple(sig[0]),sig[1]


def checked_catalog(data, arity):
    if not isinstance(data,dict) or set(data) not in (
            {'inputs','output'}, {'inputs','output','functions'}):
        raise ValueError('types requires inputs and output; functions is optional')
    inputs, target = data['inputs'], data['output']
    if (not isinstance(inputs,list) or len(inputs)!=arity or not all(map(name,inputs))
            or not name(target)):
        raise ValueError('invalid job signature')
    if 'functions' not in data:
        return tuple(inputs),target,None
    entries=data['functions']
    if not isinstance(entries,dict) or len(entries)>MAX_CATALOG:
        raise ValueError('invalid types catalog')
    result = {}
    for ref,sig in entries.items():
        if not isinstance(ref,str) or len(ref)>128 or not REF.fullmatch(ref):
            raise ValueError('invalid reference in types catalog')
        result[ref] = checked_signature(sig)
    return tuple(inputs),target,result


def plan_scope(types, depth, limit=MAX_PLANS):
    """Return every function lying on a type-correct tree within the call bound."""
    inputs,target,functions=types
    by_type=defaultdict(list)
    for ref,(params,output) in sorted(functions.items()):
        by_type[output].append((ref,params))
    examined=0

    @lru_cache(None)
    def possible(kind,cost):
        nonlocal examined
        if cost==0:
            return () if kind in inputs else None
        choices=[]
        for ref, params in by_type.get(kind,()):
            for sizes in partitions(cost-1,len(params)):
                if examined>=limit:
                    raise ScopeLimit('type planning limit')
                examined+=1
                parts=tuple(zip(params,sizes))
                if all(possible(t,k) is not None for t,k in parts):
                    choices.append((ref,parts))
        return choices or None

    used,visited=set(),set()
    def collect(kind,cost):
        if (kind,cost) in visited:
            return
        visited.add((kind,cost))
        for ref,parts in possible(kind,cost) or ():
            used.add(ref)
            for t,k in parts:
                collect(t,k)

    for cost in range(1,depth+1):
        collect(target,cost)
    return {ref: functions[ref] for ref in sorted(used)},examined
