"""Replay and score fixed blind trial submissions without calling a model."""
import ast
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from library import Library, snapshot
from seed import build, run
from workflow import brief, develop

PREFIX = 'Blind SEED/Python evaluation trial. No tools, no extra prose or fences; produce only your submission. '
SEED = 'SEED arm: return a JSON object {"use":["helper",...]} selecting available helpers. The engine first finds a helper matching all examples, otherwise synthesizes an expression up to 3 helper calls. If you need to choose among equivalent candidates later, you will get their expressions.'
REPAIR = 'SEED arm: return a JSON object {"repair":"function"}. The engine uses the given examples to search for one arithmetic operator or constant edit. No source code is required.'
PY = 'Python arm: return a Python definition of answer({args}) only.'
CALLABLE = ' The listed helpers are already callable.'
TRIALS = {
    'lookup': dict(args='n,s', shared='Task: implement answer(n,s), the unused capacity after packing n items in the minimum number of full-size packs of capacity s. n>=0, s>=1. Examples (21,10)->9, (30,10)->0, (31,10)->9, (0,7)->0. Preloaded helpers: bags(n,s) packs needed; spare(n,s) unused capacity in the minimum packs; reserve(n,s) unused capacity with one extra pack. ',
        example=[(21,10),(30,10),(31,10),(0,7)], checks=[(5,8),(0,1),(48,7)], names=('bags','spare','reserve')),
    'repair': dict(args='n,s', shared='Task: fix existing answer(n,s)=(n+s+1)//s to return the minimum number of packs needed for n items, with pack capacity s. n>=0, s>=1. Examples (21,10)->3, (30,10)->3, (31,10)->4, (1,1)->1. Existing function is named broken(n,s) with the same faulty body. ',
        example=[(21,10),(30,10),(31,10),(1,1)], checks=[(20,10),(0,3),(10,1)], names=('broken',)),
    'compose': dict(args='n,s,p', shared='Task: implement answer(n,s,p), the total tax-inclusive cost of purchasing the minimum packs of s items that cover n items, at p yen per pack. n>=0, s>=1, p>=0; tax is 10% rounded down on the subtotal. Examples (21,10,500)->1650, (30,10,137)->452, (5,8,99)->108, (31,7,33)->181. Preloaded helpers: bags(n,s) packs needed; cost(q,p) subtotal for q packs; tax(a) price a with tax added. ',
        example=[(21,10,500),(30,10,137),(5,8,99),(31,7,33)], checks=[(46,9,145),(8,8,1),(0,7,111)], names=('bags','cost','tax')),
}
CHOICE = ('SEED returned equally short matching candidates. Choose one and return only JSON {"select":1} or {"select":2}. No tools.\n'
          '1. tax(cost(p2,bags(p0,p1)))\n2. tax(cost(bags(p0,p1),p2))\n'
          'Argument order: n,s,p. cost expects quantity then unit price.')
DIAGNOSTICS = {
    'unresolved': 'SEED cannot find a function named function. The available function name is broken. Return a corrected JSON object only. No tools.',
    'invalid_json': 'SEED could not parse Python as a JSON job. Return a JSON object {"use":["helper",...]} using the available helper names. No tools.',
    'ambiguous': CHOICE,
}
HELPERS = '''def bags(n,s): return (n+s-1)//s
def spare(n,s): return bags(n,s)*s-n
def reserve(n,s): return (bags(n,s)+1)*s-n
def broken(n,s): return (n+s+1)//s
def cost(q,p): return q*p
def tax(a): return a+a//10
'''


def oracle(task, args):
    n, size, *price = args
    count = len(range(0,n,size))
    if task == 'repair':
        return count
    if task == 'lookup':
        return count*size-n
    base = count*price[0]
    return (base*11)//10


def hidden(task):
    rng = Random({'lookup':3,'repair':7,'compose':11}[task])
    spec = TRIALS[task]
    exposed = set(spec['example']+spec['checks'])
    rows = []
    for args in [(0,13),(1,1),(28,7),(29,7),(27,7),(500,1),(1000,1001),(1000,1000)]:
        if task == 'compose':
            args += (137,)
        if args not in exposed:
            rows.append(args)
    while len(rows) < 80:
        args = (rng.randint(0,2000),rng.randint(1,60))
        if task == 'compose':
            args += (rng.choice((0,1,9,10,11,99,100,201,572)),)
        if args not in exposed and args not in rows:
            rows.append(args)
    return rows


PY_HELP = dict(bags=lambda n,s:(n+s-1)//s, spare=lambda n,s:((n+s-1)//s)*s-n,
               reserve=lambda n,s:((n+s-1)//s+1)*s-n, broken=lambda n,s:(n+s+1)//s,
               cost=lambda q,p:q*p, tax=lambda a:a+a//10)


def python_match(submission, spec, task, suite):
    root = ast.parse(submission)
    if len(root.body) != 1:
        raise ValueError('expected one function')
    f = root.body[0]
    names = spec['args'].split(',')
    if (not isinstance(f,ast.FunctionDef) or f.name != 'answer'
            or f.decorator_list or len(f.body) != 1 or not isinstance(f.body[0],ast.Return)
            or [a.arg for a in f.args.args] != names or f.args.defaults or f.args.posonlyargs
            or f.args.vararg or f.args.kwarg or f.args.kwonlyargs):
        raise ValueError('unsupported function')
    allowed = {k:PY_HELP[k] for k in spec['names']}
    expression = ast.Expression(f.body[0].value)
    for node in ast.walk(expression):
        if isinstance(node,ast.Name) and node.id not in [*names,*allowed]:
            raise ValueError('unknown name')
        if isinstance(node,ast.Call) and (not isinstance(node.func,ast.Name)
                                         or node.func.id not in allowed or node.keywords):
            raise ValueError('unsupported call')
        if isinstance(node,ast.Constant) and type(node.value) is not int:
            raise ValueError('expected integer literal')
        if not isinstance(node,(ast.Expression,ast.Name,ast.Call,ast.BinOp,ast.Constant,
                                ast.Load,ast.Add,ast.Sub,ast.Mult,ast.FloorDiv,ast.Mod)):
            raise ValueError('unsupported expression')
    code = compile(expression,'<trial>','eval')
    return sum(eval(code,{'__builtins__':{}},{**allowed,**dict(zip(names,args))})
               == oracle(task,args) for args in suite)


def seed_flow(task, output):
    spec = TRIALS[task]
    graph = build(HELPERS)
    lib = Library(':memory:')
    try:
        for ref in spec['names']:
            lib.save(ref,snapshot(graph,ref))
        job = dict(schema='seed-job-1',name='answer', examples=[],checks=[])
        for field,rows in [('examples',spec['example']),('checks',spec['checks'])]:
            job[field] = [[list(a),oracle(task,a)] for a in rows]
        prompts, results = [], []
        picked = None
        status = None
        for i, submission in enumerate(output):
            try:
                data = json.loads(submission)
                if not isinstance(data, dict):
                    raise ValueError()
            except (ValueError,TypeError):
                status = 'invalid_json'
            else:
                if status == 'ambiguous':
                    index = data.get('select')
                    if type(index) is not int or not 1 <= index <= len(picked):
                        raise ValueError('bad selection')
                    job['select'] = picked[index-1]['id']
                elif task == 'repair':
                    job['repair'] = data['repair']
                else:
                    job['use'] = data['use']
                try:
                    result = develop(lib,job)
                    status = result['status']
                except KeyError:
                    status = 'unresolved'
            results.append(status)
            if status == 'candidate':
                assert i == len(output)-1
                saved = develop(lib,job,result['plan'])
                graph = lib.get(saved['saved']['id'])['graph']
                score = sum(run(graph,'f0',list(args)) == dict(ok=True,value=oracle(task,args))
                            for args in hidden(task))
                return results,prompts,score
            if status == 'ambiguous':
                picked = brief(result)['choices']
                assert [x['expression'] for x in picked] == [
                    'tax(cost(p2,bags(p0,p1)))','tax(cost(bags(p0,p1),p2))']
            if i+1 < len(output):
                prompts.append(DIAGNOSTICS[status])
        return results,prompts,0
    finally:
        lib.db.close()


def report():
    import tiktoken
    codec = tiktoken.get_encoding('o200k_base')
    count = lambda strings: sum(len(codec.encode(s)) for s in strings)
    trials = json.loads((HERE/'submissions.json').read_text(encoding='utf8'))
    rows = []
    totals = {}
    for item in trials:
        task, arm, answers = (item[k] for k in ('task','arm','answers'))
        spec = TRIALS[task]
        if arm=='python':
            instr = PY.format(args=spec['args']) + (CALLABLE if task!='repair' else '')
            score = python_match(answers[0],spec,task,hidden(task))
            statuses = ['candidate'] if score==80 else ['rejected']
            additional = []
        else:
            instr = REPAIR if task=='repair' else SEED
            statuses,additional,score = seed_flow(task,answers)
        prompts = [PREFIX+spec['shared']+instr,*additional]
        first_pass = len(answers)==1 and score==80
        row = dict(task=task,arm=arm,repeat=item['repeat'],turns=len(answers),
                   statuses=statuses,hidden_passes=score,hidden_total=80,
                   first_pass=first_pass,tokens_in=count(prompts),tokens_out=count(answers))
        rows.append(row)
        t = totals.setdefault(arm,dict(trials=0,passed=0,first_passed=0,turns=0,
                                       input_tokens=0,output_tokens=0))
        t['trials']+=1
        t['passed']+=score==80
        t['first_passed']+=first_pass
        t['turns']+=len(answers)
        t['input_tokens']+=row['tokens_in']
        t['output_tokens']+=row['tokens_out']
    for t in totals.values():
        cost=t['input_tokens']+t['output_tokens']
        t['visible_tokens']=cost
        t['visible_tokens_per_pass']=round(cost/t['passed'],2) if t['passed'] else None
    return dict(protocol='seed-blind-pilot-1',encoding='o200k_base',totals=totals,trials=rows)


if __name__ == '__main__':
    print(json.dumps(report(),indent=2))
