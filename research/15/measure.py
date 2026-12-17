"""Replay reviewed model responses. Omit machine-dependent timings by default."""
import argparse
import json
import sys
import tiktoken
from growth import HERE, SUITE, stages, errors, prompt

sys.path.insert(0,str(HERE.parent/'13'))
from score import expression

ENC = tiktoken.get_encoding('o200k_base')


def assess(local,pending,raw):
    replies = json.loads(raw)
    if set(replies)!=set(pending) or set(local) & set(pending) or set(local)|set(pending)!=set(SUITE):
        raise ValueError('missing or duplicate task')
    helpers = {}
    if any('triple@1' in r['helpers'] for r in pending.values()):
        helpers['triple'] = lambda x: 3*x
    failures = {k:errors(k,fn) for k,fn in local.items()}
    bad = sum(n>0 for n in failures.values())
    for k,src in replies.items():
        fn,strict = expression(src,SUITE[k][1].split(),helpers)
        if not strict:
            raise ValueError('unexpected syntax')
        failures[k] = errors(k,fn)
    passed = sum(n==0 for n in failures.values())
    inputs = len(ENC.encode(prompt(pending)))
    outputs = len(ENC.encode(raw))
    return dict(local=list(local),autonomous=len(local)-bad,false_accepts=bad,
                false_rate=bad/len(local) if local else None,requested=list(pending),
                errors=failures,passed=passed,input=inputs,output=outputs,total=inputs+outputs,
                per_success=(inputs+outputs)/passed if passed else None)


def measure():
    lines = (HERE/'replies.jsonl').read_text().splitlines()
    if len(lines)!=6:
        raise ValueError('expected six independent replies')
    logs,times,original = {},{},{}
    for group in ('growth','control','extra'):
        logs[group],times[group] = {},{}
        for i,(size,local,pending,ms) in enumerate(stages(control=group=='control',extra=group=='extra')):
            if group=='extra' and size<100:
                continue
            if group=='growth':
                original[i] = prompt(pending)
                index = i
            elif group=='control':
                index = min(i,1)
                assert original[index]==prompt(pending)
            else:
                index = i+2
            logs[group][size] = dict(reply_line=index+1,**assess(local,pending,lines[index]))
            times[group][size] = ms
    return logs,times


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--timing',action='store_true')
    args = parser.parse_args()
    results,times = measure()
    print(json.dumps(times if args.timing else results,indent=2))
