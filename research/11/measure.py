"""Re-run the Research 10 fixtures with a bounded integer ambiguity audit."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'10'))
from probes import probes, PARTS, Library, build, snapshot, resolve
from workflow import develop

BOUNDS = dict(layout=[[0,50],[0,10],[1,12]],restock=[[0,15],[0,10],[0,10],[1,10]],
              time=[[0,1439],[-720,840]],minimum=[[0,100],[0,200]],overtime=[[0,120]])


def measure():
    lib = Library(':memory:')
    try:
        for src,inputs,output in PARTS:
            name=src.split('(')[0]
            lib.save(name,snapshot(build('def '+src),name),signature=[inputs,output])
        rows=[]
        for job,oracle,grid in probes():
            guarded=dict(job,boundary=BOUNDS[job['name']])
            row=dict(task=job['name'],held_out=len(grid))
            for label,spec in [('original',job),('guarded',guarded)]:
                report,fn=resolve(lib,spec)
                row[label]=dict(status=report['status'],errors=sum(fn(*a)!=oracle(*a) for a in grid) if fn else None)
                if report['status']=='need_example':
                    question=report['question']
                    args=question['args']
                    answer=oracle(*args)
                    revised=dict(guarded,examples=job['examples']+[[args,answer]])
                    row.update(question=question,oracle_answer=answer,after_answer=develop(lib,revised)['status'])
            rows.append(row)
        assert rows[-1]['original']['errors']==115
        assert rows[-1]['after_answer']=='need_implementation'
        # A new component is supplied explicitly. The audit does not invent a rule.
        lib.save('ceil_days',snapshot(build('def ceil_days(h): return (h+23)//24'),'ceil_days'),
                 signature=[['Hours'],'Days'])
        r,fn=resolve(lib,revised)
        remaining=[a for a in grid if list(a)!=args]
        rows[-1]['with_supplied_component']=dict(status=r['status'],held_out=len(remaining),
                                                 errors=sum(fn(*a)!=oracle(*a) for a in remaining))
        return rows
    finally:
        lib.db.close()


if __name__=='__main__':
    print(json.dumps(measure(),indent=2))
