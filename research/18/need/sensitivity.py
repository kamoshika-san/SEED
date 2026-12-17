"""Post-hoc diagnostics only. Never tune reported primary thresholds here."""
from measure import study,metrics,predict
from policies import similarity,NOTES
from itertools import permutations
from collections import Counter
import json


def explore():
    data,rows = study()
    table = []
    for pct in (50,60,70,80,90,100):
        varied = [dict(r,pair=(r['pair'][0],int(similarity(t,NOTES[k])>=pct/100)))
                  for r,(k,_,t) in zip(rows,data,strict=True)]
        adaptive = predict(varied,range(4))
        semantic = [r['pair'][1] for r in varied]
        hist = Counter(metrics(varied,predict(varied,order))['correct']
                       for order in permutations(range(4)))
        table.append(dict(percent=pct,semantic=metrics(rows,semantic),
                          adaptive=metrics(rows,adaptive),orders=dict(sorted(hist.items()))))
    return table


if __name__=='__main__':
    print(json.dumps(explore(),indent=2))
