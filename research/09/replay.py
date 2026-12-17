"""Replay fixed real-model replies and score both version-pinned implementations."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys
from types import MappingProxyType

from judge import hidden, reference
from protocol import CASES, FOLLOWUP, MAX_CHARACTERS, MAX_REPLIES, prompt

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from library import Library, link, snapshot
from seed import build, run
from workflow import develop


def seeded(fn_graph,name,args):
    r=run(fn_graph,name,list(args),budget=10000)
    return r.get('value') if r['ok'] else None


def lhs_matches(fn,args,want):
    try:
        result=fn(*args)
    except (ArithmeticError,NameError,ValueError,TypeError):
        return False
    return type(result) is int and result==want


def safe_python(source,helpers,arguments,parent=None):
    """Only a small, terminating pure-function subset is run by this fixture."""
    tree=ast.parse(source)
    roots=tree.body
    if not roots or not all(isinstance(f,ast.FunctionDef) for f in roots):
        raise ValueError('expected function definitions')
    if parent is not None and (len(roots)!=1 or roots[0].name!='answer'):
        raise ValueError('expected answer function')
    calls=set(helpers)|{'max','min'}
    evaluateable=(ast.Module,ast.FunctionDef,ast.arguments,ast.arg,ast.Assign,ast.If,
        ast.IfExp,ast.Return,ast.BinOp,ast.UnaryOp,ast.BoolOp,ast.Compare,ast.Call,
        ast.Name,ast.Load,ast.Store,ast.Constant,ast.Add,ast.Sub,ast.Mult,ast.FloorDiv,
        ast.Mod,ast.USub,ast.UAdd,ast.Not,ast.And,ast.Or,ast.Gt,ast.GtE,ast.Lt,ast.LtE,
        ast.Eq,ast.NotEq)
    for f in roots:
        if (f.decorator_list or f.returns or f.args.defaults or f.args.posonlyargs
                or f.args.kwonlyargs or f.args.vararg or f.args.kwarg
                or any(a.annotation for a in f.args.args) or getattr(f,"type_params",[])):
            raise ValueError('unsupported function header')
        if parent is not None and len(f.args.args)!=len(arguments):
            raise ValueError('wrong number of arguments')
    for node in ast.walk(tree):
        if not isinstance(node,evaluateable):
            raise ValueError('unsupported Python syntax')
        if isinstance(node,ast.Constant) and (type(node.value) not in (int,bool)
                or abs(node.value)>10**9):
            raise ValueError('unsupported literal')
        if isinstance(node,ast.Call) and (not isinstance(node.func,ast.Name)
                                         or node.func.id not in calls or node.keywords):
            raise ValueError('unsupported function call')
        if isinstance(node,ast.Assign) and not all(isinstance(t,ast.Name) for t in node.targets):
            raise ValueError('unsupported assignment')
    env={'__builtins__':{},'min':min,'max':max,**helpers}
    exec(compile(tree,'<change-trial>','exec'),env)
    return MappingProxyType({f.name:env[f.name] for f in roots})


class FrozenPython:
    """An ordinary Python control with explicit, immutable name/version bindings."""
    def __init__(self,spec):
        known=list(spec['sig'])
        functions=safe_python(spec['source'],dict.fromkeys(known),(),None)
        self.versions={n+'@1':functions[n] for n in known}
        self.helpers=MappingProxyType({n:self.versions[n+'@1'] for n in known})
        v1=safe_python(spec['before'],self.helpers,(),None)['previous']
        self.versions['quote@1']=v1
        self.arguments=spec['args'].split(',')

    def old(self):
        return self.versions['quote@1']

    def candidate(self,task,data):
        return safe_python(data['code'],self.helpers,self.arguments,True)['answer']

    def save(self,fn):
        return self.versions.setdefault('quote@2',fn)

    def close(self):
        pass


class FrozenSEED:
    def __init__(self,spec):
        self.lib=Library(':memory:')
        self.spec=spec
        self.helpers={}
        g=build(spec['source'])
        for name,sig in spec['sig'].items():
            self.lib.save(name,snapshot(g,name),signature=sig)
            self.helpers.update(link(self.lib.get(name+'@1'),name))
        old=build(spec['before'],self.helpers)
        self.lib.save('quote',snapshot(old,'previous'))

    def old(self):
        graph=self.lib.get('quote@1')['graph']
        return lambda *a:seeded(graph,'f0',a)

    def candidate(self,task,data):
        if 'code' in data:
            # Constrain submitted code to the same pure fixture before the
            # actual SEED compiler interprets it. No execution during parsing
            # except loading the verified def, with inert callable placeholders.
            safe_python(data['code'],{n:None for n in self.spec['sig']},
                        self.spec['args'].split(','),True)
            g=build(data['code'],self.helpers)
            self.pending=snapshot(g,'answer')
        else:
            names=data['use']
            if (not isinstance(names,list) or not names or len(set(names))!=len(names)
                    or set(names)-self.spec['sig'].keys()):
                raise ValueError('invalid names')
            job=dict(schema='seed-job-1',name='composition',types=dict(
                    inputs=self.spec['inputs'],output='Result'), use=[n+'@1' for n in names],
                    limits={'calls':5},examples=self.spec['examples'],checks=self.spec['checks'])
            outcome=develop(self.lib,job)
            if outcome['status']!='candidate':
                raise LookupError('need new implementation')
            saved=develop(self.lib,job,outcome['plan'])
            self.pending=self.lib.get(saved['saved']['id'])
        return lambda *a:seeded(self.pending['graph'],'f0',a)

    def save(self,fn):
        self.lib.save('quote',self.pending,signature=[self.spec['inputs'],'Result'])
        graph=self.lib.get('quote@2')['graph']
        return lambda *a:seeded(graph,'f0',a)

    def close(self):
        self.lib.db.close()


def score(task,arm,submission):
    spec=CASES[task]
    frozen=FrozenPython(spec) if arm=='python' else FrozenSEED(spec)
    rows=spec['examples']+spec['checks']
    holdout=hidden(task,{tuple(a) for a,_ in rows})
    before=sum(lhs_matches(frozen.old(),a,reference(task,a,False)) for a in holdout)
    assert before==80
    try:
        try:
            data=json.loads(submission)
            if (len(submission)>MAX_CHARACTERS or not isinstance(data,dict)
                    or set(data) not in ({'code'}, {'use'}) or (arm=='python' and 'code' not in data)
                    or ('code' in data and not isinstance(data['code'],str))):
                return 'format',None,0,before,False
        except ValueError:
            return 'format',None,0,before,False
        mode=next(iter(data))
        try:
            candidate=frozen.candidate(task,data)
        except LookupError:
            return 'need_implementation',mode,0,before,False
        except (ValueError,TypeError,SyntaxError,KeyError):
            return 'compile',mode,0,before,False
        if not all(lhs_matches(candidate,a,want) for a,want in rows):
            return 'invalid',mode,0,before,False
        new=frozen.save(candidate)
        passed=sum(lhs_matches(new,a,reference(task,a,True)) for a in holdout)
        regressions=sum(not lhs_matches(frozen.old(),a,reference(task,a,False)) for a in holdout)
        return ('pass' if passed==80 and regressions==0 else 'invalid'),mode,passed,80-regressions,True
    finally:
        frozen.close()


def report(trials):
    import tiktoken
    tokenizer=tiktoken.get_encoding('o200k_base')
    count=lambda s:len(tokenizer.encode(s))
    launch={(task,arm,repeat) for task in CASES for arm in ('seed','python') for repeat in (1,2)}
    labels=[(t['task'],t['arm'],t['repeat']) for t in trials]
    if len(labels)!=len(launch) or set(labels)!=launch:
        raise ValueError('expected all preregistered trial slots, including failures')
    totals={}
    details=[]
    for t in trials:
        task,arm,repeat,answers=(t[k] for k in ('task','arm','repeat','answers'))
        if len(answers)>MAX_REPLIES:
            raise ValueError('reply cap exceeded')
        toks_in=count(prompt(task,arm))
        toks_out=0
        statuses=[]
        mode=None
        passed=old=0
        evaluated=False
        for i,answer in enumerate(answers):
            if i:
                toks_in+=count(FOLLOWUP[statuses[-1]])
            toks_out+=count(answer)
            status,mode,passed,old,evaluated=score(task,arm,answer)
            statuses.append(status)
            if status=='pass' and i<len(answers)-1:
                raise ValueError('unexpected retry after a pass')
        success=statuses[-1:] == ['pass']
        result=totals.setdefault(arm,dict(trials=0,passed=0,first_passed=0,visible_tokens=0,
                                         input_tokens=0,output_tokens=0,submitted=0,regressions=0))
        result['trials']+=1
        result['passed']+=success
        result['first_passed']+=statuses[:1]==['pass']
        result['input_tokens']+=toks_in
        result['output_tokens']+=toks_out
        result['visible_tokens']+=toks_in+toks_out
        result['submitted']+=evaluated
        if evaluated:
            result['regressions']+=80-old
        details.append(dict(task=task,arm=arm,repeat=repeat,statuses=statuses,mode=mode,
                            new_passed=passed,old_passed=old,tokens_in=toks_in,tokens_out=toks_out))
    for result in totals.values():
        result['visible_tokens_per_pass']=(round(result['visible_tokens']/result['passed'],2)
                                          if result['passed'] else None)
    return dict(encoding='o200k_base',meter='message_text_only',formal_gate='unmeasured',
                totals=totals,trials=details)


def attach_meter(output,trials,raw,meter):
    '''Use explicitly supplied provider counts for the same exact submissions.'''
    header={'submissions_sha256','model_snapshot','max_output_tokens_per_call','trials'}
    if (not isinstance(meter,dict) or set(meter)!=header
            or meter['submissions_sha256']!=hashlib.sha256(raw).hexdigest()
            or not isinstance(meter['model_snapshot'],str) or not meter['model_snapshot'].strip()
            or type(meter['max_output_tokens_per_call']) is not int
            or meter['max_output_tokens_per_call']<1 or not isinstance(meter['trials'],list)):
        raise ValueError('usage log lacks matching submissions hash or fixed model/budget')
    identity=lambda t:(t['task'],t['arm'],t['repeat'])
    expected={identity(t):len(t['answers']) for t in trials}
    seen=set()
    total=dict(seed=0,python=0)
    budget=meter['max_output_tokens_per_call']
    for t in meter['trials']:
        slot=identity(t)
        calls=t['calls']
        if slot in seen or slot not in expected or not calls or len(calls)!=expected[slot]:
            raise ValueError('missing, excess or repeated model usage per trial')
        seen.add(slot)
        for call in calls:
            if (set(call)!={'input_tokens','output_tokens'}
                    or any(type(v) is not int or v<0 for v in call.values())
                    or call['input_tokens']<1 or call['output_tokens']>budget):
                raise ValueError('invalid or over-budget provider counts')
            total[t['arm']]+=call['input_tokens']+call['output_tokens']
    if set(expected)!=seen:
        raise ValueError('some trial usage is missing')
    output['provider_meter']=dict(model_snapshot=meter['model_snapshot'],
                                  max_output_tokens_per_call=budget,totals=total)
    seed,py=(output['totals'][a] for a in ('seed','python'))
    met=(seed['passed']>=py['passed']>0 and seed['regressions']==0
         and 5*total['seed']*py['passed'] <= 4*total['python']*seed['passed'])
    output['formal_gate']='met' if met else 'not_met'
    return output


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--submissions',type=Path,default=HERE/'submissions.json')
    parser.add_argument('--usage',type=Path)
    args=parser.parse_args()
    raw=args.submissions.read_bytes()
    trials=json.loads(raw)
    output=report(trials)
    if args.usage:
        attach_meter(output,trials,raw,json.loads(args.usage.read_text()))
    print(json.dumps(output,indent=2))
