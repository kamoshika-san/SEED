"""Exact, optional value join for a verified three-stage integer dataflow."""
from collections import defaultdict
import json

from seed import run


class WorkLimit(Exception):
    pass


def split_offset(expr):
    """Peel a constant offset from one addition; anything else stays literal."""
    if len(expr)==3 and expr[0]=='add':
        left,right=expr[1:]
        for constant,rest in ((left,right),(right,left)):
            if constant[0]=='const' and type(constant[1]) is int:
                return rest,constant[1]
    return expr,0


def plain_return(graph,alias):
    f=graph[alias]
    nodes=f['nodes']
    if f['entry']==0 and len(nodes)==1 and nodes[0][1]=='return':
        return split_offset(nodes[0][2])
    return None


def product_offset(graph,alias):
    found=plain_return(graph,alias)
    if found is None:
        return None
    expr,offset=found
    left,right=(['read',p] for p in graph[alias]['params'])
    return offset if expr in (['mul',left,right],['mul',right,left]) else None


def floor_parameters(graph,alias):
    found=plain_return(graph,alias)
    if found is None:
        return None
    expr,offset=found
    var=['read',graph[alias]['params'][0]]
    if len(expr)==3 and expr[0]=='add':
        left,right=expr[1:]
        q=right if left==var else left if right==var else []
        if len(q)==3 and q[0]=='floordiv' and q[1]==var:
            d=q[2]
            if d[0]=='const' and type(d[1]) is int and d[1]>0:
                return d[1],offset
    return None


def inverse_floor_add(y,divisor,offset):
    """Inverse of x + x//divisor + offset on all mathematical integers."""
    quotient,remainder=divmod(y-offset,divisor+1)
    return None if remainder==divisor else quotient*divisor+remainder


def centered(values):
    return tuple(v-values[0] for v in values[1:])


def pipeline_shape(ports,inputs,target,tests):
    """Recognize the shared three-layer topology, independently of bodies."""
    if (len(inputs)!=3 or len(set(inputs))!=3 or target in inputs or not tests
            or any(any(type(x) is not int for x in args)
                   or type(json.loads(expected)) is not int for args,expected in tests)):
        return None
    outs=defaultdict(list)
    for alias,(param_kinds,output) in ports.items():
        outs[output].append((alias,param_kinds))
    tails=outs.get(target,())
    if not tails or any(len(kinds)!=1 for _,kinds in tails):
        return None
    net=tails[0][1][0]
    if net in inputs or net==target or any(kinds!=(net,) for _,kinds in tails):
        return None
    middle=outs.get(net,())
    if not middle or len(middle[0][1])!=2:
        return None
    packs,unit=middle[0][1]
    if (packs in (*inputs,target,net) or unit not in inputs
            or any(kinds!=(packs,unit) for _,kinds in middle)):
        return None
    heads=outs.get(packs,())
    root_kinds=tuple(kind for kind in inputs if kind!=unit)
    if (not heads or set(outs)!={packs,net,target}
            or any(kinds!=root_kinds for _,kinds in heads)):
        return None

    return heads,middle,tails,tuple(inputs.index(t) for t in root_kinds),inputs.index(unit)


def accelerator(graph,ports,inputs,target,tests,limit,budget):
    """Return (alias triples, counters) or None if the entire shape isn't proven."""
    shape=pipeline_shape(ports,inputs,target,tests)
    if shape is None:
        return None
    heads,middle,tails,read_indices,unit_index=shape

    # The three layers are exact, not a ranking heuristic. All middle/tail
    # bodies must match the algebra; one unsupported body triggers fallback.
    offsets={alias:product_offset(graph,alias) for alias,_ in middle}
    tail_params={alias:floor_parameters(graph,alias) for alias,_ in tails}
    if any(v is None for v in (*offsets.values(),*tail_params.values())):
        return None

    rows=[(tuple(args[i] for i in read_indices),args[unit_index],json.loads(y))
          for args,y in tests]
    stats=dict(work=0,head_calls=0,tail_inversions=0,triple_checks=0,limited=0,complete=True)

    def charge():
        if stats['work']>=limit:
            raise WorkLimit
        stats['work']+=1

    def limited(out):
        return out.get('detail') in ('depth limit','step limit') or out.get('error')=='RecursionError'

    result=[]
    try:
        costs=defaultdict(list)
        for alias,offset in offsets.items():
            charge()
            costs[offset].append(alias)

        products=defaultdict(list)
        for alias,_ in heads:
            charge()
            values=[]
            for args,price,_ in rows:
                stats['head_calls']+=1
                out=run(graph,alias,list(args),budget=budget)
                if not out['ok']:
                    if limited(out):
                        stats['complete']=False
                        stats['limited']+=1
                        return [],stats
                    break
                if type(out['value']) is not int:
                    return None
                values.append(out['value']*price)
            else:
                products[centered(values)].append((alias,values[0]))

        for alias,(divisor,offset) in tail_params.items():
            charge()
            values=[]
            for _,_,y in rows:
                stats['tail_inversions']+=1
                inverse=inverse_floor_add(y,divisor,offset)
                if inverse is None:
                    break
                values.append(inverse)
            else:
                for head,base in products.get(centered(values),()):
                    charge()
                    for middle_alias in costs.get(values[0]-base,()):
                        charge()
                        stats['triple_checks']+=1
                        result.append((head,middle_alias,alias,read_indices,unit_index))
    except WorkLimit:
        stats['complete']=False
        return [],stats
    return result,stats
