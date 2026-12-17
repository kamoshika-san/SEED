"""Score predictions. Replaying the study never calls a model."""
from collections import Counter
from itertools import permutations
from pathlib import Path
import hashlib
import json
import re
import tiktoken
from policies import Adaptive, NOTES, fixed, prompt, similarity

HERE = Path(__file__).resolve().parent
ENC = tiktoken.get_encoding('o200k_base')


def verify():
    for row in (HERE/'frozen.sha256').read_text().splitlines():
        digest,name = row.split()
        if digest!=hashlib.sha256((HERE/name).read_bytes()).hexdigest():
            raise ValueError('fixture changed: '+name)


def predict(rows,order):
    learner = Adaptive()
    guesses = [None]*len(rows)
    for group in order:
        indices = range(group*6,group*6+6)
        for i in indices:
            guesses[i] = learner.predict(rows[i]['pair'])
        for i in indices:
            learner.update(rows[i]['pair'],rows[i]['label'])
    return guesses


def metrics(rows,pred):
    pairs = list(zip(rows,pred,strict=True))
    missed = [r['id'] for r,p in pairs if r['label'] and not p]
    extra = [r['id'] for r,p in pairs if not r['label'] and p]
    return dict(correct=len(rows)-len(missed)-len(extra),missed=missed,extra=extra,
                requests=sum(pred),note_tokens=sum(r['tokens'] for r,p in pairs if p),
                loss={str(w):len(extra)+w*len(missed) for w in (1,3,10)})


def study():
    verify()
    data = json.loads((HERE/'cases.json').read_text())
    if len(data)!=24:
        raise ValueError('expected 24 cases')
    rows = []
    for i,(key,label,text) in enumerate(data,1):
        sim = similarity(text,NOTES[key])
        rows.append(dict(id=i,label=label,pair=(int(fixed(text)),int(sim>=0.60)),
                         similarity=round(sim,6),tokens=len(ENC.encode(NOTES[key]))))
    return data,rows


def measure():
    data,rows = study()
    replies = (HERE/'replies.txt').read_text().splitlines()
    if len(replies)!=4 or not all(re.fullmatch('[01]{6}',r) for r in replies):
        raise ValueError('expected four six-digit classifications')
    model_cost = sum(len(ENC.encode(prompt([row[2] for row in data[i:i+6]])))
                     for i in range(0,len(data),6))+sum(len(ENC.encode(r)) for r in replies)
    guesses = dict(always=[1]*24,never=[0]*24,fixed=[r['pair'][0] for r in rows],
                   ai=list(map(int,''.join(replies))),semantic=[r['pair'][1] for r in rows],
                   adaptive=predict(rows,range(4)))
    histogram = Counter(metrics(rows,predict(rows,order))['correct']
                        for order in permutations(range(4)))
    return dict(ai_classification_tokens=model_cost,
                metrics={k:metrics(rows,v) for k,v in guesses.items()},
                adaptive_correct_by_order=dict(sorted(histogram.items())),
                predictions={k:''.join(map(str,v)) for k,v in guesses.items()},
                similarities=[r['similarity'] for r in rows])


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
