"""Complete mixed-mode search for the proven three-layer nominal topology."""
from collections import defaultdict
import json

from discovery import key
from seed import run
from value_join import (WorkLimit, centered, floor_parameters, inverse_floor_add,
                        pipeline_shape, product_offset)


class RuntimeLimit(Exception):
    pass


class InverseTooWide(Exception):
    pass


def exact_const(expr):
    if expr[0]=='const' and type(expr[1]) is int:
        return expr[1]
    return None


def min_integer_step(expr,param):
    """A proved lower bound on f(n+1)-f(n) for every integer n, or None."""
    op,*xs=expr
    if op=='const' and type(xs[0]) is int:
        return 0
    if op=='read' and xs[0]==param:
        return 1
    if len(xs)!=2:
        return None
    left,right=xs
    a,b=exact_const(left),exact_const(right)
    if op=='add':
        l,r=min_integer_step(left,param),min_integer_step(right,param)
        return l+r if l is not None and r is not None else None
    if op=='sub' and b is not None:
        return min_integer_step(left,param)
    if op=='mul':
        if a is not None and a>=0:
            bound=min_integer_step(right,param)
            return a*bound if bound is not None else None
        if b is not None and b>=0:
            bound=min_integer_step(left,param)
            return b*bound if bound is not None else None
    if op=='floordiv' and b is not None and b>0:
        bound=min_integer_step(left,param)
        return bound//b if bound is not None else None
    return None


def is_strict(fn):
    if fn['entry']!=0 or len(fn['nodes'])!=1 or fn['nodes'][0][1]!='return':
        return False
    step=min_integer_step(fn['nodes'][0][2],fn['params'][0])
    return step is not None and step>=1


def search_hybrid(graph,ports,inputs,target,tests,limit,budget):
    shape=pipeline_shape(ports,inputs,target,tests)
    if shape is None:
        return None
    heads,mids,tails,indices,unit=shape
    known_mids,unknown_mids=defaultdict(list),[]
    for alias,_ in mids:
        offset=product_offset(graph,alias)
        if offset is None:
            unknown_mids.append(alias)
        else:
            known_mids[offset].append(alias)
    analytic,ordered,unclassified={},[],[]
    for alias,_ in tails:
        formula=floor_parameters(graph,alias)
        if formula is not None:
            analytic[alias]=formula
        elif is_strict(graph[alias]):
            ordered.append(alias)
        else:
            unclassified.append(alias)
    stats=dict(complete=True,limited=0,work=0,head_calls=0,middle_calls=0,
               tail_calls=0,tail_inversions=0,triple_checks=0,unknown_middles=len(unknown_mids),
               analytic_tails=len(analytic),ordered_tails=len(ordered),
               forward_tails=len(unclassified))
    result=[]
    values,products,other_int= {},defaultdict(list),defaultdict(list)
    other=[]
    examples=[(tuple(args[i] for i in indices),args[unit],json.loads(want))
              for args,want in tests]
    prices=[row[1] for row in examples]
    goals=[row[2] for row in examples]
    pure_net={}
    analytic_targets={}
    tail_cache={}

    def spend():
        if stats['work']>=limit:
            raise WorkLimit
        stats['work']+=1

    def invoke(stage,alias,args):
        stats[stage+'_calls']+=1
        out=run(graph,alias,args,budget=budget)
        if not out['ok']:
            if out.get('detail') in ('depth limit','step limit') or out.get('error')=='RecursionError':
                raise RuntimeLimit
            return None
        return out['value']

    def tail_eval(alias,value):
        pair=(alias,key(value))
        if pair not in tail_cache:
            tail_cache[pair]=invoke('tail',alias,[value])
        return tail_cache[pair]

    def emit(head,middle,tail):
        spend()
        result.append((head,middle,tail,indices,unit))
        stats['triple_checks']+=1

    def match_analytic(tail,vector):
        if not known_mids:
            return
        for head,base in products.get(centered(vector),()):
            spend()
            for mid in known_mids.get(vector[0]-base,()):
                emit(head,mid,tail)

    def forward(tail,head,mid,net):
        spend()
        if all(type(x) is int and x==want for x,want in
               ((tail_eval(tail,value),want) for value,want in zip(net,goals))):
            emit(head,mid,tail)

    def binary(alias,want,low,high):
        if (high-low).bit_length()>128:
            raise InverseTooWide
        while low<=high:
            center=(low+high)//2
            n=tail_eval(alias,center)
            # This is guaranteed by the restricted expression proof, not
            # inferred from examples. Inconsistency must not prune branches.
            if type(n) is not int:
                raise InverseTooWide
            if n==want:
                return center
            if n<want:
                low=center+1
            else:
                high=center-1
        return None

    try:
        for alias,_ in mids:
            spend()
        for head,_ in heads:
            spend()
            out=[]
            for args,_,_ in examples:
                value=invoke('head',head,list(args))
                if value is None:
                    break
                if type(value) is not int:
                    return None
                out.append(value)
            else:
                values[head]=out
                net=tuple(v*p for v,p in zip(out,prices))
                pure_net[head]=net
                products[centered(net)].append((head,net[0]))

        # Retain all successful fast-path hits even if later residual work
        # exceeds its limit. None of those partial hits can be registered.
        for tail,(divisor,offset) in analytic.items():
            spend()
            vector=[]
            for want in goals:
                stats['tail_inversions']+=1
                v=inverse_floor_add(want,divisor,offset)
                if v is None:
                    break
                vector.append(v)
            else:
                analytic_targets[tail]=tuple(vector)
                match_analytic(tail,vector)

        for head,out in values.items():
            for mid in unknown_mids:
                spend()
                net=[]
                for q,p in zip(out,prices):
                    v=invoke('middle',mid,[q,p])
                    if v is None:
                        break
                    net.append(v)
                else:
                    if all(type(x) is int for x in net):
                        other_int[tuple(net)].append((head,mid))
                    else:
                        other.append((head,mid,net))

        for tail,vector in analytic_targets.items():
            for head,mid in other_int.get(vector,()):
                emit(head,mid,tail)

        # Tight bounds over all integer subtotals reachable on each example.
        # Contracts for ordered tails are syntactic, never inferred by sampling.
        bounds=[None]*len(goals)
        if ordered:
            if known_mids and pure_net:
                low,high=min(known_mids),max(known_mids)
                bounds=[(min(col)+low,max(col)+high) for col in zip(*pure_net.values())]
            for vector in other_int:
                for i,x in enumerate(vector):
                    a,b=bounds[i] or (x,x)
                    bounds[i]=(min(a,x),max(b,x))

        fallback=list(unclassified)
        for tail in ordered:
            spend()
            if any(bound is None for bound in bounds):
                continue
            try:
                vector=[]
                for want,(low,high) in zip(goals,bounds):
                    stats['tail_inversions']+=1
                    v=binary(tail,want,low,high)
                    if v is None:
                        break
                    vector.append(v)
                else:
                    match_analytic(tail,vector)
                    for head,mid in other_int.get(tuple(vector),()):
                        emit(head,mid,tail)
            except InverseTooWide:
                fallback.append(tail)

        for tail in fallback:
            for offset,aliases in known_mids.items():
                for head,base in pure_net.items():
                    net=tuple(x+offset for x in base)
                    for mid in aliases:
                        forward(tail,head,mid,net)
            for net,paths in other_int.items():
                for head,mid in paths:
                    forward(tail,head,mid,net)

        # Noninteger subtotals don't use an integer inverse. They are evaluated
        # with every tail, including the ones that support an integer inverse.
        for tail,_ in tails:
            for head,mid,net in other:
                forward(tail,head,mid,net)
    except (WorkLimit, RuntimeLimit) as error:
        stats['complete']=False
        stats['limited']+=int(isinstance(error,RuntimeLimit))
    return result,stats
