"""Local immutable SEED snapshots. No network calls."""
import argparse, hashlib, json, sqlite3, sys
from pathlib import Path
from copy import deepcopy
from seed import build, run, BUILTINS

def encode(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)

def digest(obj):
    return 'sha256:'+hashlib.sha256(encode(obj).encode()).hexdigest()

def snapshot(graph,root):
    # Discover reachable functions in fixed structural order, including cycles.
    names={root:'f0'}
    queue=[root]
    body={}
    def visit(e):
        if not isinstance(e,list): return
        if e and e[0]=='call' and e[1] not in BUILTINS:
            key=e[1]
            if key not in names:
                names[key]='f'+str(len(names))
                queue.append(key)
            e[1]=names[key]
        for child in e: visit(child)
    for name in queue:
        fn=deepcopy(graph[name])
        for node in fn['nodes']:
            node[0]=0
            visit(node)
        body[names[name]]=fn
    return {'format':'seed-cfg-1','root':'f0','graph':body}

def link(obj,alias):
    graph=deepcopy(obj['graph'])
    mapping={k:alias if k=='f0' else alias+'#'+k for k in graph}
    def rewrite(e):
        if isinstance(e,list):
            if e and e[0]=='call' and e[1] not in BUILTINS: e[1]=mapping[e[1]]
            for child in e: rewrite(child)
    for f in graph.values():
        for n in f['nodes']: rewrite(n)
    return {mapping[k]:v for k,v in graph.items()}

class Library:
    def __init__(self,path):
        path=Path(path).expanduser()
        path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS objects(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS versions(name TEXT, v INTEGER, id TEXT NOT NULL,
          created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(name,v));
        """)
    def resolve(self,ref):
        if ref.startswith('sha256:'): return ref
        name,sep,v=ref.partition('@')
        row=self.db.execute('SELECT id FROM versions WHERE name=? AND (?="" OR v=?) ORDER BY v DESC LIMIT 1',
                            (name,v,v)).fetchone()
        if not row or (sep and not v): raise KeyError(ref)
        return row[0]
    def get(self,ref):
        uid=self.resolve(ref)
        row=self.db.execute('SELECT payload FROM objects WHERE id=?',(uid,)).fetchone()
        if not row: raise KeyError(ref)
        obj=json.loads(row[0])
        if digest(obj)!=uid: raise ValueError('content ID mismatch')
        return obj
    def save(self,name,obj):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            result=self.store_version(name,obj)
            result.pop('existing')
            return result
    def store_version(self,name,obj,immutable=False):
        if not self.db.in_transaction: raise RuntimeError('transaction required')
        if not name.isidentifier() or name in BUILTINS: raise ValueError('bad name')
        if obj['format']!='seed-cfg-1' or snapshot(obj['graph'],'f0')!=obj:
            raise ValueError('unsupported snapshot')
        uid=digest(obj)
        inserted=self.db.execute('INSERT OR IGNORE INTO objects VALUES(?,?)',(uid,encode(obj))).rowcount
        if self.get(uid)!=obj: raise ValueError('object mismatch')
        v,prev=self.db.execute('SELECT v,id FROM versions WHERE name=? ORDER BY v DESC LIMIT 1',
                               (name,)).fetchone() or (0,None)
        if immutable and prev is not None and prev!=uid:
            raise ValueError('generated name conflict')
        if prev!=uid:
            v+=1
            self.db.execute('INSERT INTO versions(name,v,id) VALUES(?,?,?)',(name,v,uid))
        return dict(name=name,version=v,id=uid,reused=not inserted,existing=prev==uid)
    def compile(self,path,uses):
        ext={}
        for spec in uses:
            alias,_,ref=spec.partition('=')
            if not alias.isidentifier() or alias in BUILTINS or alias in ext: raise ValueError(spec)
            ext.update(link(self.get(ref),alias))
        return build(Path(path).read_text(encoding='utf8'),ext)
    def history(self,term):
        rows=self.db.execute('SELECT name,v,id,created FROM versions WHERE instr(name,?) ORDER BY name,v DESC',(term,))
        return [dict(name=n,version=v,id=i,utc=t) for n,v,i,t in rows]

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--db',default='~/.seed/library.db')
    sub=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('add','exec','run','list','export','import'):
        s=sub.add_parser(cmd)
        if cmd in ('add','exec'):
            s.add_argument('file')
            s.add_argument('function')
            s.add_argument('--use',action='append',default=[],metavar='alias=name@version')
        if cmd=='add': s.add_argument('--as',dest='alias')
        if cmd in ('run','export'): s.add_argument('ref')
        if cmd in ('run','exec'): s.add_argument('values',nargs='*')
        if cmd=='list': s.add_argument('term',nargs='?',default='')
        if cmd in ('import','export'): s.add_argument('bundle')
        if cmd=='import': s.add_argument('alias')
    s=sub.add_parser('find',help='match functions against JSON input/output examples')
    sources=s.add_mutually_exclusive_group(required=True)
    sources.add_argument('--cases',help='JSON array of [arguments, output] pairs')
    sources.add_argument('--file',type=Path,help='UTF-8 JSON examples')
    s.add_argument('--history',action='store_true',help='include previous versions')
    s.add_argument('--budget',type=int,default=100000,help='node limit per example per object')
    s=sub.add_parser('learn',help='extract recurring arithmetic expressions')
    s.add_argument('--apply',action='store_true',help='register verified candidates')
    s.add_argument('--minimum',type=int,default=2,help='minimum distinct source objects')
    s=sub.add_parser('repair',help='test and search one-edit repairs')
    s.add_argument('ref')
    sources=s.add_mutually_exclusive_group(required=True)
    sources.add_argument('--cases',help='JSON array of [arguments, output] pairs')
    sources.add_argument('--file',type=Path)
    s.add_argument('--check',type=Path,help='separate validation examples')
    s.add_argument('--apply-as',help='save a unique checked result under a new name')
    s.add_argument('--limit',type=int,default=128)
    s.add_argument('--budget',type=int,default=10000)
    s=sub.add_parser('synth',help='compose existing functions from examples')
    sources=s.add_mutually_exclusive_group(required=True)
    sources.add_argument('--file',type=Path)
    sources.add_argument('--cases')
    s.add_argument('--check',type=Path)
    s.add_argument('--use',action='append',help='repeat to restrict to specific refs')
    s.add_argument('--calls',type=int,default=3)
    s.add_argument('--limit',type=int,default=20000)
    s.add_argument('--budget',type=int,default=10000)
    s.add_argument('--select',help='full ID of a matching composition')
    s.add_argument('--apply-as',help='save under a new name after validation')
    a=p.parse_args()
    lib=Library(a.db)
    if a.cmd=='synth':
        from synthesis import synth
        data=a.file.read_text(encoding='utf8') if a.file else a.cases
        checks=json.loads(a.check.read_text(encoding='utf8')) if a.check else None
        return synth(lib,json.loads(data),checks,refs=a.use,depth=a.calls,limit=a.limit,
                     budget=a.budget,select=a.select,apply_as=a.apply_as)
    if a.cmd=='repair':
        from repair import repair
        data=a.file.read_text(encoding='utf8') if a.file else a.cases
        checks=json.loads(a.check.read_text(encoding='utf8')) if a.check else None
        return repair(lib,a.ref,json.loads(data),checks,limit=a.limit,
                      budget=a.budget,apply_as=a.apply_as)
    if a.cmd=='learn':
        from learning import learn
        return learn(lib,a.apply,a.minimum)
    if a.cmd=='find':
        from discovery import find
        data=a.file.read_text(encoding='utf8') if a.file else a.cases
        return find(lib,json.loads(data),history=a.history,budget=a.budget)
    if a.cmd=='list': return {'versions':lib.history(a.term)}
    if a.cmd=='export':
        obj=lib.get(a.ref)
        with open(a.bundle,'x',encoding='utf8') as f: f.write(encode(dict(id=digest(obj),object=obj)))
        return {'id':digest(obj)}
    if a.cmd=='import':
        data=json.loads(Path(a.bundle).read_text(encoding='utf8'))
        if digest(data['object'])!=data['id']: raise ValueError('content ID mismatch')
        return lib.save(a.alias,data['object'])
    if a.cmd=='run':
        return run(lib.get(a.ref)['graph'],'f0',list(map(json.loads,a.values)))
    g=lib.compile(a.file,a.use)
    if a.cmd=='add': return lib.save(a.alias or a.function,snapshot(g,a.function))
    return run(g,a.function,list(map(json.loads,a.values)))

if __name__=='__main__':
    try: result={'ok':True,**main()}
    except Exception as e: result=dict(ok=False,error=type(e).__name__,detail=str(e))
    print(encode(result))
    sys.exit(int(not result['ok']))
