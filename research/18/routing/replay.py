"""Recreate every user-visible turn, including optional lookups and corrections."""
import hashlib
import json
import re
import tiktoken
from study import HERE,ORDER,start,parse,found,failed,retry,errors

ENC = tiktoken.get_encoding('o200k_base')


def grade(run,replies):
    pending = list(replies)
    turns = []
    def ask(message):
        if not pending:
            raise ValueError('missing reply '+run)
        raw = pending.pop(0)
        turns.append((message,raw))
        return raw

    raw = ask(start(run))
    lookup = ''
    if run[1]=='D' and re.fullmatch('GET [ABC]+',raw):
        lookup = raw[4:]
        raw = ask(found(lookup))
    answer = parse(raw,'ABC')
    def scores():
        return {k:errors(run,k,src)+errors(run,k,src,True) for k,src in answer.items()}
    initial = scores()
    keys = failed(run,answer)
    if keys:
        answer.update(parse(ask(retry(run,keys)),keys))
    if pending:
        raise ValueError('unexpected reply '+run)
    final = scores()
    counts = [(len(ENC.encode(a)),len(ENC.encode(b))) for a,b in turns]
    return dict(lookup=lookup,repair=keys,initial_errors=initial,final_errors=final,
                first=sum(n==0 for n in initial.values()),passed=sum(n==0 for n in final.values()),
                calls=len(turns),input=sum(x for x,y in counts),output=sum(y for x,y in counts),
                resent=sum((len(turns)-i)*(x+y) for i,(x,y) in enumerate(counts)))


def measure():
    for line in (HERE/'frozen.sha256').read_text().splitlines():
        digest,name = line.split()
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('fixture changed '+name)
    replies = json.loads((HERE/'replies.json').read_text())
    if tuple(replies)!=ORDER:
        raise ValueError('missing or reordered runs')
    runs = {k:grade(k,v) for k,v in replies.items()}
    totals = {}
    for arm in 'ABCD':
        row = {key:sum(runs[b+arm][key] for b in 'XY')
               for key in ['first','passed','input','output','calls','resent']}
        row['total'] = row['input']+row['output']
        row['per_success'] = row['total']/row['passed'] if row['passed'] else None
        totals[arm] = row
    return dict(totals=totals,runs=runs)


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
