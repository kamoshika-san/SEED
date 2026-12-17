from itertools import product


def reference(k,args):
    x,*rest = args
    if k=='A':
        return len(range(0,x,15))
    if k=='B':
        f,p = rest
        return len(range(f,x))*p
    if k=='C':
        d, = rest
        due = x if x<300 else (x*(100-d)+99)//100
        return due+7 if due else 0
    p, = rest
    return min(500,sum(p if i%3 else p//2 for i in range(1,x+1)))


def domain(bounds):
    return product(*(range(a,b+1) for a,b in bounds))
