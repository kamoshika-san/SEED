"""SEED 2.0 alpha 2. Local knowledge units over pinned SEED snapshots."""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path
from time import perf_counter_ns

from discovery import key, literal, validate
from library import Library, digest, encode, snapshot
from seed import run
from type_scope import REF, checked_signature

SCHEMA = 'seed-ku-1'
BUDGET = 10000
FIELDS = {'schema','name','implementation','meaning','scope','provenance','tests'}


def suite(cases,arity):
    if not isinstance(cases,list) or not 1<=len(cases)<=64:
        raise ValueError('expected 1 to 64 tests')
    n,distinct = validate(cases)
    if n!=arity or len(distinct)!=len(cases):
        raise ValueError('test arity mismatch or duplicate input')


def evaluate(graph,cases):
    failures = []
    for args,expected in cases:
        result = run(graph,'f0',args,budget=BUDGET)
        if not result['ok'] or key(result['value'])!=key(expected):
            failures.append(dict(args=args,expected=expected,result=result))
    return dict(tests=cases,passed=len(cases)-len(failures),failures=failures)


class Knowledge:
    """Owns its library connection. KU versions are separate from function versions."""
    def __init__(self,path):
        self.lib = Library(path)
        self.db = self.lib.db
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS ku_units(
              id TEXT PRIMARY KEY, object_id TEXT NOT NULL REFERENCES objects(id),
              payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ku_versions(
              name TEXT NOT NULL, v INTEGER NOT NULL, id TEXT NOT NULL REFERENCES ku_units(id),
              created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY(name,v), UNIQUE(name,id));
            CREATE TABLE IF NOT EXISTS ku_events(
              seq INTEGER PRIMARY KEY, id TEXT NOT NULL REFERENCES ku_units(id),
              kind TEXT NOT NULL, ok INTEGER NOT NULL, elapsed_ns INTEGER NOT NULL,
              detail TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX IF NOT EXISTS ku_by_id ON ku_versions(id);
            CREATE INDEX IF NOT EXISTS ku_lookup ON ku_units(
              json_extract(payload,'$.scope'),json_extract(payload,'$.implementation.signature'),
              json_extract(payload,'$.meaning'),id);
            CREATE INDEX IF NOT EXISTS ku_events_by_id ON ku_events(id,kind,seq);
        """)

    def close(self):
        self.db.close()

    def _unit(self,spec):
        if (not isinstance(spec,dict) or not FIELDS<=spec.keys()
                or spec.keys()-FIELDS-{'contract'} or spec['schema']!=SCHEMA):
            raise ValueError('invalid seed-ku-1 fields')
        for field in ('name','implementation','meaning','scope','provenance'):
            val = spec[field]
            if not isinstance(val,str) or not val.strip() or len(val)>2048:
                raise ValueError('invalid '+field)
        if not spec['name'].isidentifier() or len(spec['name'])>64:
            raise ValueError('invalid KU name')
        if 'contract' in spec and (not isinstance(spec['contract'],str)
                                   or not spec['contract'].strip() or len(spec['contract'])>2048):
            raise ValueError('contract must be a nonempty description')
        ref = spec['implementation']
        self.lib.pinned(ref,require_version=True)
        meta = self.lib.signature(ref)
        graph = self.lib.get(meta['id'])['graph']
        arity = len(graph['f0']['params'])
        checked_signature(meta['signature'],arity)
        suite(spec['tests'],arity)
        # Linked functions are embedded in the already frozen snapshot.
        dependencies = {name:digest(snapshot(graph,name)) for name in sorted(graph) if name!='f0'}
        unit = dict(spec,implementation=meta,dependencies=dependencies)
        return unit,graph

    def _event(self,uid,kind,ok,start,detail):
        self.db.execute('INSERT INTO ku_events(id,kind,ok,elapsed_ns,detail) VALUES(?,?,?,?,?)',
                        (uid,kind,int(ok),perf_counter_ns()-start,encode(detail)))

    def put(self,spec):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            unit,graph = self._unit(spec)
            uid,name = digest(unit),unit['name']
            old = self.db.execute('SELECT v FROM ku_versions WHERE name=? AND id=?',
                                  (name,uid)).fetchone()
            if old:
                self._read(uid)
                return dict(id=uid,ref=f'{name}@{old[0]}',created=False)
            start = perf_counter_ns()
            evidence = evaluate(graph,unit['tests'])
            if evidence['failures']:
                raise ValueError('initial tests failed: '+encode(evidence['failures'][0]))
            version = self.db.execute('SELECT COALESCE(MAX(v),0)+1 FROM ku_versions WHERE name=?',
                                      (name,)).fetchone()[0]
            self.db.execute('INSERT INTO ku_units VALUES(?,?,?)',
                            (uid,unit['implementation']['id'],encode(unit)))
            self.db.execute('INSERT INTO ku_versions(name,v,id) VALUES(?,?,?)',(name,version,uid))
            self._event(uid,'check',True,start,evidence)
            return dict(id=uid,ref=f'{name}@{version}',created=True)

    def _read(self,ref):
        if ref.startswith('sha256:'):
            where,params = 'u.id=?',(ref,)
        else:
            name,sep,v = ref.partition('@')
            if not name.isidentifier() or (sep and (not v.isascii() or not v.isdecimal()
                                                     or v.startswith('0'))):
                raise ValueError('expected KU name, name@version or content ID')
            where,params = 'b.name=? AND (?="" OR b.v=?)',(name,v,v)
        row = self.db.execute('''SELECT b.name,b.v,u.id,u.object_id,u.payload
            FROM ku_versions b JOIN ku_units u ON u.id=b.id WHERE '''+where+
            ' ORDER BY b.v DESC LIMIT 1',params).fetchone()
        if not row:
            raise KeyError(ref)
        name,v,uid,oid,payload = row
        unit = json.loads(payload)
        if digest(unit)!=uid or unit['name']!=name or unit['implementation']['id']!=oid:
            raise ValueError('KU content mismatch')
        if self.lib.signature(unit['implementation']['ref'])!=unit['implementation']:
            raise ValueError('implementation binding changed')
        return dict(id=uid,ref=f'{name}@{v}',unit=unit),self.lib.get(oid)['graph']

    def _summary(self,info):
        stats = self.db.execute("""SELECT kind,COUNT(*),SUM(ok),SUM(elapsed_ns)
            FROM ku_events WHERE id=? GROUP BY kind""",(info['id'],))
        info['stats'] = {k:dict(count=n,success=s,elapsed_ns=t) for k,n,s,t in stats}
        check = info['stats'].get('check')
        info['status'] = ('tested' if check and check['count']==check['success']
                          else 'review_required')
        return info

    def search(self,query,level=1,limit=5,scan=64):
        """Read one snapshot. A candidate is never an approval."""
        if (type(level)!=int or level not in range(5) or type(limit)!=int
                or not 1<=limit<=20 or type(scan)!=int or not 1<=scan<=1024):
            raise ValueError('invalid disclosure or search budget')
        allowed = {'scope','signature','meaning','contract','pin','requires','examples'}
        if (not isinstance(query,dict) or query.keys()-allowed
                or not {'scope','signature'}<=query.keys()):
            raise ValueError('expected scope, signature and optional KU filters')
        sig = query['signature']
        checked_signature(sig)
        for field in ('scope','meaning','contract','pin'):
            if field in query and (not isinstance(query[field],str) or not query[field].strip()):
                raise ValueError('invalid '+field)
        requires = query.get('requires',[])
        if not isinstance(requires,list) or any(not isinstance(x,str) or
                not re.fullmatch(r'sha256:[0-9a-f]{64}',x) for x in requires):
            raise ValueError('expected dependency IDs')
        if 'examples' in query:
            suite(query['examples'],len(sig[0]))
        with self.db:
            self.db.execute('BEGIN')
            truncated = False
            if 'pin' in query:
                pin = query['pin']
                if not REF.fullmatch(pin):
                    raise ValueError('expected fixed KU version or ID')
                rows = [self._read(pin)]
            else:
                sql = """SELECT id FROM ku_units
                    WHERE json_extract(payload,'$.scope')=?
                    AND json_extract(payload,'$.implementation.signature')=?"""
                args = [query['scope'],encode(sig)]
                if 'meaning' in query:
                    sql += " AND json_extract(payload,'$.meaning')=?"
                    args.append(query['meaning'])
                sql += " ORDER BY json_extract(payload,'$.meaning'),id LIMIT ?"
                ids = self.db.execute(sql,(*args,scan+1)).fetchall()
                truncated = len(ids)>scan
                rows = (self._read(uid) for uid, in ids[:scan])
            items = []
            count = 0
            status = 'incomplete'
            for info,graph in rows:
                count += 1
                unit = info['unit']
                if 'pin' not in query:
                    latest = self.db.execute('SELECT id FROM ku_versions WHERE name=? '
                        'ORDER BY v DESC LIMIT 1',(unit['name'],)).fetchone()[0]
                    if latest!=info['id']:
                        continue
                if (unit['implementation']['signature']!=sig
                        or any(k in query and unit.get(k)!=query[k]
                               for k in ('scope','meaning','contract'))
                        or not set(requires).issubset(unit['dependencies'].values())
                        or self._summary(info)['status']!='tested'):
                    continue
                if 'examples' in query and evaluate(graph,query['examples'])['failures']:
                    continue
                if len(items)==limit:
                    break
                item = dict(id=info['id'],ref=info['ref'],signature=sig)
                if level>=2:
                    item.update({k:unit[k] for k in ('meaning','contract','scope') if k in unit})
                if level>=3:
                    item.update(graph=graph,tests=unit['tests'])
                if level==4:
                    item.update(dependencies=unit['dependencies'],provenance=unit['provenance'],
                                stats=info['stats'],evidence=self.evidence(info['id']))
                items.append(item)
            else:
                if not truncated:
                    status = ('none','candidate','ambiguous')[min(2,len(items))]
            return dict(status=status,scanned=count,items=items if level else [])

    def show(self,ref):
        return self._summary(self._read(ref)[0])

    def history(self,name):
        return [dict(ref=f'{name}@{v}',id=uid,created=created) for v,uid,created in
                self.db.execute('SELECT v,id,created FROM ku_versions WHERE name=? ORDER BY v',(name,))]

    def evidence(self,ref):
        uid = self._read(ref)[0]['id']
        return [dict(seq=n,created=t,**json.loads(d)) for n,t,d in self.db.execute(
            "SELECT seq,created,detail FROM ku_events WHERE id=? AND kind='check' ORDER BY seq",(uid,))]

    def check(self,ref,tests=None):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            info,graph = self._read(ref)
            if tests is None:
                tests = info['unit']['tests']
            suite(tests,len(graph['f0']['params']))
            start = perf_counter_ns()
            result = evaluate(graph,tests)
            ok = not result['failures']
            self._event(info['id'],'check',ok,start,result)
            return dict(ok=ok,id=info['id'],status=self._summary(info)['status'],**result)

    def invoke(self,ref,args):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            info,graph = self._read(ref)
            if self._summary(info)['status']!='tested':
                raise ValueError('unresolved evidence: review and create a new KU version')
            if not isinstance(args,list) or not literal(args) or len(args)!=len(graph['f0']['params']):
                raise ValueError('invalid arguments')
            start = perf_counter_ns()
            result = run(graph,'f0',args,budget=BUDGET)
            # Usage counters need neither the caller's arguments nor the return value.
            self._event(info['id'],'run',result['ok'],start,dict(error=result.get('error')))
            return dict(result,id=info['id'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',default='~/.seed/library.db')
    sub = parser.add_subparsers(dest='action',required=True)
    sub.add_parser('put').add_argument('file',type=Path)
    search = sub.add_parser('search')
    search.add_argument('file',type=Path)
    search.add_argument('--level',type=int,default=1)
    search.add_argument('--limit',type=int,default=5)
    search.add_argument('--scan',type=int,default=64)
    for action in ('show','history','evidence','check','run'):
        cmd = sub.add_parser(action)
        cmd.add_argument('ref')
        if action=='run':
            cmd.add_argument('args')
        if action=='check':
            cmd.add_argument('--tests',type=Path)
    args = parser.parse_args()
    store = Knowledge(args.db)
    try:
        if args.action=='search':
            return store.search(json.loads(args.file.read_text(encoding='utf8')),
                                args.level,args.limit,args.scan)
        if args.action=='put':
            return store.put(json.loads(args.file.read_text(encoding='utf8')))
        if args.action=='run':
            return store.invoke(args.ref,json.loads(args.args))
        if args.action=='check':
            if args.tests:
                cases = json.loads(args.tests.read_text(encoding='utf8'))
                if not isinstance(cases,list):
                    raise ValueError('expected test array')
                return store.check(args.ref,cases)
            return store.check(args.ref)
        if args.action=='show':
            return store.show(args.ref)
        return {args.action:getattr(store,args.action)(args.ref)}
    finally:
        store.close()


if __name__=='__main__':
    try:
        result = dict(ok=True)
        result.update(main())
    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error,RecursionError) as exc:
        result = dict(ok=False,error=type(exc).__name__,detail=str(exc))
    print(encode(result))
    sys.exit(0 if result['ok'] else 2)
