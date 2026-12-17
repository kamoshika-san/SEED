"""Apply the same scope filter to both arms of research 13."""
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'13'))
from tasks import PARTS, PREFIX, TASKS, route
from request_context import prepare

CATALOG = {src.split('(')[0]+'@1':([inputs.split(),out],src) for src,inputs,out in PARTS}


def batch(arm):
    if arm not in ('library','seed'):
        raise ValueError(arm)
    routes = route() if arm=='seed' else None
    requests, helpers = {}, {}
    for k,(_,_,args,out,_,examples,_) in TASKS.items():
        job = dict(name='solve'+k,types=dict(inputs=args.split(),output=out),examples=examples)
        report = routes[k][0] if routes else dict(name=job['name'],route='request',status='need_implementation')
        request = prepare(job,report,CATALOG)
        if request:
            requests[k] = request
            helpers.update(request['helpers'])
    lines = [PREFIX]
    if helpers:
        lines.append('Callable helpers: '+'; '.join(src for ref,(_,src) in CATALOG.items() if ref in helpers))
    for k,request in requests.items():
        description,params = TASKS[k][:2]
        if request['kind']=='question':
            values = ','.join(f'{p}={x}' for p,x in zip(params.split(),request['args'],strict=True))
            description += f' For {k} only, give the integer result for {values} instead of code.'
        lines.append(description)
        lines.append(' '.join(','.join(map(str,x))+'->'+str(y) for x,y in request['examples']))
    return '\n'.join(lines) if requests else '',helpers


if __name__=='__main__':
    for arm in ('library','seed'):
        print(batch(arm)[0])
