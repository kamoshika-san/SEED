"""Score the reviewed four-line logs. No model calls during replay."""
import ast
import json
import tiktoken
from batch import HERE, batch
from score import trial
from tasks import prompt

ENC = tiktoken.get_encoding('o200k_base')


def run(arm, replies):
    text, helpers = batch(arm)
    allowed = {'min','max'} | {ref.split('@')[0] for ref in helpers}
    rows = []
    for raw in replies:
        scores = trial(arm,raw)
        for k,expr in json.loads(raw).items():
            if isinstance(expr,str):
                calls = [n.func.id for n in ast.walk(ast.parse(expr,mode='eval'))
                         if isinstance(n,ast.Call)]
                scores[k]['syntax_ok'] &= set(calls) <= allowed
        rows.append(dict(output=len(ENC.encode(raw)),scores=scores))
    successful = [s for r in rows for s in r['scores'].values() if not s['errors']]
    strict = sum(s['syntax_ok'] for s in successful)
    inputs = len(ENC.encode(text))*len(rows)
    outputs = sum(r['output'] for r in rows)
    total = inputs+outputs
    return dict(helpers=sorted(helpers),input=inputs,output=outputs,total=total,
                prior_input=len(ENC.encode(prompt(arm)))*len(rows),
                strict=strict,functional=len(successful),
                per_strict=total/strict if strict else None,runs=rows)


def measure():
    results = {}
    for name,path,offset in [('fixed',HERE.parent/'13',2),('fresh',HERE,0)]:
        lines = (path/'replies.jsonl').read_text().splitlines()[offset:]
        if len(lines)!=4:
            raise ValueError('expected two batches per arm')
        results[name] = dict(library=run('library',lines[:2]),seed=run('seed',lines[2:]))
    return results


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
