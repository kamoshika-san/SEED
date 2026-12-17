"""Run each size in a new Linux process. Tokenize in the parent only."""
import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from knowledge import Knowledge
from library import build, encode, snapshot

SPEC = json.loads((ROOT/'examples/bags-ku.json').read_text())
QUERY = json.loads((ROOT/'examples/bags-search.json').read_text())


def populate(db,n):
    for name,expr in [('bags','(n+s-1)//s'),('floor','n//s')]:
        graph = snapshot(build(f'def {name}(n,s): return {expr}'),name)
        db.lib.save(name,graph,QUERY['signature'])
    start = perf_counter_ns()
    updates = 0
    for i in range(n//10):
        spec = dict(SPEC,meaning=SPEC['meaning']+str(i))
        def add(label,**kwargs):
            return db.put(dict(spec,name=f'packs_{label}_{i}',**kwargs))
        add('target')
        add('floor',implementation='floor@1',tests=[[[11,10],1]],contract='切り捨て')
        add('other',scope='other')
        bad = add('failed')
        add('old')
        t = perf_counter_ns()
        db.check(bad['id'],[[[21,10],2]])
        add('old',scope='other')
        updates += perf_counter_ns()-t
        for j in range(4):
            add(f'near{j}',meaning=spec['meaning']+'別仕様'+str(j))
    return dict(build_s=round((perf_counter_ns()-start)/1e9,3),
                check_and_revision_us=round(updates/(n//10)/1000,1))


def measure(n,path):
    db = Knowledge(path)
    result = populate(db,n)
    assert db.db.execute('SELECT COUNT(*) FROM ku_units').fetchone()[0]==n
    db.close()
    db = Knowledge(path)
    broad = {k:QUERY[k] for k in ('scope','signature','examples')}
    timing = []
    hits = wrong = abstain = 0
    queries = min(100,n//10)
    for j in range(100):
        i = j*(n//10)//queries % (n//10)
        q = dict(QUERY,meaning=SPEC['meaning']+str(i))
        t = perf_counter_ns()
        out = db.search(q)
        timing.append((perf_counter_ns()-t)/1000)
        if j<queries:
            if out['status']!='candidate':
                abstain += 1
            elif out['items'][0]['ref']==f'packs_target_{i}@1':
                hits += 1
            else:
                wrong += 1
    q = dict(QUERY,meaning=SPEC['meaning']+'0')
    levels = [encode(db.search(q,k)['items']) for k in (1,2,3)]
    wide = db.search(broad)
    no_example = db.search({k:v for k,v in q.items() if k!='examples'})
    negative = db.search(dict(q,examples=[[[21,10],99]]))
    assert no_example['status']=='ambiguous' and negative['status']=='none'
    assert hits==queries and wide['status'] in ('ambiguous','incomplete')
    db.close()
    return dict(result,units=n,db_bytes=path.stat().st_size,
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                median_us=round(statistics.median(timing),1),p95_us=round(sorted(timing)[94],1),
                queries=queries,hits=hits,wrong=wrong,abstain=abstain,
                no_example=no_example['status'],negative=negative['status'],
                broad_status=wide['status'],broad_scanned=wide['scanned'],
                broad_refs=[item['ref'] for item in wide['items']],levels=levels)


if __name__=='__main__':
    if len(sys.argv)>1:
        with tempfile.TemporaryDirectory() as folder:
            print(encode(measure(int(sys.argv[1]),Path(folder)/'test.db')))
    else:
        rows = [json.loads(subprocess.check_output([sys.executable,__file__,str(n)]))
                for n in (10,100,1000,10000,100000)]
        import tiktoken
        enc = tiktoken.get_encoding('o200k_base')
        for row in rows:
            row['tokens'] = [len(enc.encode(s)) for s in row.pop('levels')]
            print(encode(row),flush=True)
