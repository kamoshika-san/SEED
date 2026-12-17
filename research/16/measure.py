"""Replay Research 15 F against the exact original library and oracle."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'15'))
from growth import SUITE, job, errors, populate
from library import Library
from local_first import resolve
from points_contract import remember_failure
from workflow import develop


def measure(size):
    with TemporaryDirectory() as directory:
        db = Path(directory)/'personal.db'
        lib = Library(db)
        base = job('F',size)
        guarded = dict(base,contract=SUITE['F'][0])
        try:
            populate(lib,{},size,False)
            report,fn = resolve(lib,base)
            assert report['route']=='local'
            before = errors('F',fn)
            rejected = develop(lib,guarded,report['plan'])
            assert rejected['status']=='rejected' and 'plan' not in rejected
            witness = remember_failure(lib,guarded)
        finally:
            lib.db.close()
        lib = Library(db)
        try:
            retry = develop(lib,guarded)
            report,fn = resolve(lib,guarded)
            assert report['route']=='local' and report['plan']==retry['plan']
            after = errors('F',fn)
            assert before==30 and after==0 and not lib.history('taskF')
            return dict(size=size,inputs=61,original_errors=before,witness=witness,
                        first_runs=rejected['trace'][-1]['runs'],
                        retry_stages=[s['stage'] for s in retry['trace']],
                        verification=retry['trace'][-1],retry_errors=after)
        finally:
            lib.db.close()


if __name__=='__main__':
    print(json.dumps([measure(n) for n in (100,1000)],indent=2))
