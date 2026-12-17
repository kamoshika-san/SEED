"""Independent oracles and deterministic withheld domain probes."""
from random import Random


def reference(task,args,new):
    if task=='packs':
        n,s,p=args
        count=len(range(0,n,s))
        subtotal=(count-int(new and count>=5))*p
        return subtotal*11//10
    if task=='freight':
        w,d,p=args
        grams=max(w,d) if new else w
        return len(range(0,grams,500))*p
    q,p=args
    subtotal=max(0,q*(p-8)) if new else q*p
    return subtotal*11//10


def hidden(task,exclude):
    rng=Random({'packs':913,'freight':179,'refund':337}[task])
    cases=[]
    if task=='packs':
        boundaries=[(s*i+b,s,p) for s in (1,3,11,33) for i in (0,4,5)
                    for b in (0,1) for p in (0,19)]
    elif task=='freight':
        boundaries=[(w,d,p) for w,d in ((0,1),(1,0),(500,499),(499,500),(500,501),
                    (1000,1000),(1001,998),(0,2500),(2500,0),(999,1000),(1000,999))
                    for p in (0,9,101)]
    else:
        boundaries=[(q,p) for q in (0,1,2,4,15,100) for p in (0,7,8,9,11,101)]
    for args in boundaries:
        if args not in exclude and args not in cases:
            cases.append(args)
    while len(cases)<80:
        if task=='packs':
            args=(rng.randrange(3000),rng.randint(1,40),rng.randrange(500))
        elif task=='freight':
            args=(rng.randrange(5000),rng.randrange(5000),rng.randrange(400))
        else:
            args=(rng.randrange(100),rng.randrange(300))
        if args not in exclude and args not in cases:
            cases.append(args)
    return cases
