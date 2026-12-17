"""SEED's local, bounded spec-to-candidate protocol; no agent or network needed."""
import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys

from discovery import find, key, validate
from library import Library, digest, encode
from repair import repair
from seed import BUILTINS, run
from synthesis import synth
from type_scope import MAX_CATALOG, ScopeLimit, checked_catalog, checked_signature, plan_scope

SCHEMA = 'seed-job-1'
ID = re.compile(r'sha256:[0-9a-f]{64}\Z')
LIMITS = dict(calls=(1, 5, 3), search=(1, 20000, 20000),
              edits=(1, 128, 128), steps=(1, 100000, 10000))
MAX_REQUEST = 65536


def _read_job(data):
    keys = {'schema', 'name', 'examples', 'checks', 'use', 'repair', 'limits', 'select', 'canonical_mul', 'types', 'value_join', 'partial_join', 'boundary', 'question_policy', 'contract'}
    if not isinstance(data, dict) or set(data) - keys or data.get('schema') != SCHEMA:
        raise ValueError('expected a seed-job-1 object with known fields')
    name = data.get('name')
    if not isinstance(name, str) or not name.isidentifier() or name in BUILTINS:
        raise ValueError('invalid job name')
    for tag in ('examples', 'checks'):
        if not isinstance(data.get(tag), list) or not 1 <= len(data[tag]) <= 32:
            raise ValueError(tag + ' needs 1 to 32 cases')
    n, cases = validate(data['examples'])
    m, checks = validate(data['checks'])
    if n != m or n > 8 or {key(a) for a, _ in cases} & {key(a) for a, _ in checks}:
        raise ValueError('checks need different inputs of the same arity (at most eight)')
    typed = checked_catalog(data['types'],n) if 'types' in data else None
    if 'question_policy' in data and ('boundary' not in data or
            data['question_policy'] not in ('first','information')):
        raise ValueError('question_policy needs boundary and must be first or information')
    if 'boundary' in data:
        bounds = data['boundary']
        if (not isinstance(bounds,list) or len(bounds)!=n or n==0
                or any(not isinstance(pair,list) or len(pair)!=2
                       or any(type(x) is not int for x in pair) or pair[0]>pair[1]
                       for pair in bounds)
                or any(type(x) is not int or not lo<=x<=hi for args,_ in cases+checks
                       for x,(lo,hi) in zip(args,bounds))):
            raise ValueError('boundary needs one inclusive integer range per input covering all rows')
    if 'contract' in data:
        from points_contract import Points
        Points.parse(data)
    refs = data.get('use')
    if refs is not None:
        if (not isinstance(refs, list) or len(refs) > 32
                or not all(isinstance(ref, str) and 0 < len(ref) <= 128 for ref in refs)
                or len(set(refs)) != len(refs)):
            raise ValueError('use needs up to 32 distinct function references')
    fix = data.get('repair')
    if fix is not None and (not isinstance(fix, str) or not fix or len(fix) > 128):
        raise ValueError('repair must be a function reference')
    if type(data.get('canonical_mul',False)) is not bool:
        raise ValueError('canonical_mul must be boolean')
    if type(data.get('value_join',False)) is not bool or (data.get('value_join') and typed is None):
        raise ValueError('value_join requires a boolean and typed inputs and output')
    if type(data.get('partial_join',False)) is not bool or (data.get('partial_join') and not data.get('value_join')):
        raise ValueError('partial_join requires a boolean and value_join')
    select = data.get('select')
    if select is not None and (not isinstance(select, str) or not ID.fullmatch(select)):
        raise ValueError('select requires the full candidate id')
    limits = data.get('limits', {})
    if not isinstance(limits, dict) or set(limits) - set(LIMITS):
        raise ValueError('unknown limits')
    options = dict()
    for limit, (low, high, default) in LIMITS.items():
        val = limits.get(limit, default)
        if type(val) is not int or not low <= val <= high:
            raise ValueError(f'{limit} must be {low}–{high}')
        options[limit] = val
    return name, cases, checks, refs, fix, select, options, typed


def develop(lib, data, approval=None, *, capture=None):
    """Evaluate examples, then distinct checks; write only on exact approval."""
    name, cases, checks, refs, fix, select, limits, typed = _read_job(data)
    if approval is not None and (not isinstance(approval, str) or not ID.fullmatch(approval)):
        raise ValueError('approval requires the full plan id')
    report = dict(ok=True, schema='seed-result-1', name=name, trace=[])
    candidate = None

    def stop(status, **extra):
        return dict(report, status=status, **extra)

    def record(stage, status, **details):
        report['trace'].append(dict(stage=stage, status=status, **details))

    def audit(graph, rivals=None):
        from boundary import inspect_boundary
        status, stats, question = inspect_boundary(graph,cases,checks,data['boundary'],
                                                   limits['steps'],rivals)
        record('boundary',status,**stats)
        if question is not None:
            return stop(status,question=question)
        if status=='incomplete':
            return stop(status)

    with lib.db:
        lib.db.execute('BEGIN IMMEDIATE' if approval else 'BEGIN')
        rule = None
        if 'contract' in data:
            from points_contract import Points
            rule = Points.parse(data)
            extra_cases = rule.replay(lib,data)
            if extra_cases:
                data = dict(data,examples=data['examples']+extra_cases)
                _,cases = validate(data['examples'])
                record('memory','replayed',count=len(extra_cases))
        auto_fingerprint=None
        if typed is not None:
            inputs, target, declared = typed
            automatic=declared is None
            if automatic:
                if refs is None:
                    declared=lib.latest_catalog(exclude=name,limit=MAX_CATALOG+1)
                    if len(declared)>MAX_CATALOG:
                        return stop('need_scope',reason='type catalog exceeds 2000; restrict use')
                    refs=list(declared)
                else:
                    declared={}
                    for ref in refs:
                        meta=lib.signature(ref)
                        if meta['signature'] is None:
                            raise ValueError('no saved signature for '+meta['ref'])
                        declared[meta['ref']]=checked_signature(meta['signature'])
                    refs=list(declared)
                if fix is not None:
                    meta=lib.signature(fix)
                    if meta['signature'] is None:
                        raise ValueError('no saved signature for '+meta['ref'])
                    fix=meta['ref']
                    declared[fix]=checked_signature(meta['signature'])
                auto_fingerprint=dict(functions=declared,repair=fix)
                if not declared and data.get('use') is None:
                    return stop('need_signatures',reason='register types or provide a functions catalog')
            else:
                if refs is None:
                    refs = sorted(declared)
                entries=lib.history('')
                known={f"{v['name']}@{v['version']}" for v in entries} | {v['id'] for v in entries}
                if set(refs)-known or (fix is not None and fix not in known):
                    raise ValueError('unknown version or content id in types catalog')
            if set(refs)-set(declared) or (fix is not None and declared.get(fix)!=(inputs,target)):
                raise ValueError('use/repair needs matching pinned types')
            typed=(inputs,target,{ref:declared[ref] for ref in refs})
            find_refs=[ref for ref in refs if declared[ref]==(inputs,target)]
            details={'source':'library'} if automatic else {}
            record('types','selected',catalog=len(declared),scope=len(refs),direct=len(find_refs),**details)
        elif refs is None:
            refs = sorted({item['name'] for item in lib.history('')})
            if len(refs) > 32:
                return stop('need_scope', reason='set use to at most 32 references')
        if typed is None:
            find_refs=refs
        if fix is not None:
            captured = []
            out = repair(lib, fix, data['examples'], limit=limits['edits'],
                         budget=limits['steps'], capture=captured)
            record('repair', out['status'], tried=out['tried'], candidates=out['candidates'])
            if out['status'] == 'passing':
                candidate = lib.get(fix)
            elif out['status'] == 'candidate':
                candidate = captured[0]
            elif out['status'] in ('ambiguous', 'incomplete'):
                return stop(out['status'])

        if candidate is None:
            out = find(lib, data['examples'], refs=find_refs, budget=limits['steps'])
            matches = out['matches']
            hard = [err for err in out['errors']
                    if err['error'] != 'ZeroDivisionError' or err['case'] is None]
            skipped=out['stats']['skipped_domain']
            extra={'skipped_domain':skipped} if skipped else {}
            record('find', 'incomplete' if hard else 'done',
                   candidates=matches, errors=out['errors'], **extra)
            if hard:
                return stop('incomplete')
            if select is not None and matches:
                matches = [match for match in matches if match['id'] == select]
                if not matches:
                    return stop('selection_invalid')
            if len(matches) > 1:
                if data.get('question_policy') == 'information':
                    from questions import choose
                    status,stats,question = choose(lib,matches,cases,checks,data['boundary'],limits['steps'])
                    record('questions',status,**stats)
                    if question:
                        return stop(status,question=question)
                    if status=='incomplete':
                        return stop(status)
                    record('find','ambiguous',candidates=matches)
                elif 'boundary' in data:
                    rivals = ((lib.get(m['id'])['graph'],'library') for m in matches[1:])
                    blocked = audit(lib.get(matches[0]['id'])['graph'],rivals)
                    if blocked:
                        return blocked
                    record('find','ambiguous',candidates=matches)
                return stop('ambiguous')
            if matches:
                candidate = lib.get(matches[0]['id'])

        if candidate is None:
            captured = []
            if typed is not None:
                try:
                    available, inspected=plan_scope(typed,limits['calls'])
                except ScopeLimit as exc:
                    return stop('incomplete',reason=str(exc))
                record('type_plan','done',functions=len(available),examined=inspected)
                refs=list(available)
                typed=(typed[0],typed[1],available)
            out = synth(lib, data['examples'], refs=refs, depth=limits['calls'],
                        limit=limits['search'], budget=limits['steps'],
                        select=select, capture=captured,
                        canonical_mul=data.get('canonical_mul',False), typed=typed,
                        value_join=data.get('value_join',False), partial_join=data.get('partial_join',False))
            stats = {k:out[k] for k in ('enumerated','deduplicated','value_join') if k in out}
            record('synth', out['status'], tried=out['tried'], candidates=out['candidates'], **stats)
            if out['status']=='no_match' and rule and select is None:
                candidate = rule.generate()
                record('points','generated')
            elif out['status']=='no_match' and rule:
                return stop('selection_invalid')
            elif out['status']=='no_match':
                return stop('need_implementation', reason='no match in bounded search')
            elif out['status']!='candidate':
                return stop(out['status'])
            else:
                candidate = captured[0]

        ident = digest(candidate)
        if select is not None and select != ident:
            return stop('selection_invalid')
        for index, (args, expected) in enumerate(checks):
            out = run(candidate['graph'], 'f0', args, budget=limits['steps'])
            if not out['ok'] or key(out['value']) != expected:
                record('check', 'failed', case=index, expected=json.loads(expected), actual=out)
                limited = not out['ok'] and (out['detail'] in ('step limit', 'depth limit')
                                               or out['error'] == 'RecursionError')
                return stop('incomplete' if limited else 'rejected')
        record('check', 'passed', count=len(checks))
        approval_record=dict(protocol=SCHEMA, name=name, candidate=ident,
                             examples=sorted((key(a), e) for a, e in cases),
                             checks=sorted((key(a), e) for a, e in checks))
        if typed is not None:
            approval_record['types']=data['types']
            if auto_fingerprint is not None:
                approval_record['library_types']=auto_fingerprint
        if 'boundary' in data:
            blocked = audit(candidate['graph'])
            if blocked:
                return blocked
            approval_record['boundary']=data['boundary']
        if rule:
            def evaluate(x):
                result = run(candidate['graph'],'f0',[x],budget=limits['steps'])
                if not result['ok']:
                    raise ValueError('contract execution failed')
                return result['value']
            status,stats,witness = rule.audit(evaluate,{a[0] for a,_ in cases+checks},ident)
            record('contract',status,**stats)
            if witness:
                return stop(status,candidate=ident,counterexample=witness)
            if status!='passed':
                return stop(status)
            approval_record['contract'] = rule.scope
        plan=digest(approval_record)
        extra = dict(candidate=ident, plan=plan)
        if approval is None:
            if capture is not None:
                capture.append(candidate)
            return stop('candidate', **extra)
        if approval != plan:
            return stop('approval_mismatch', **extra)
        try:
            existing = lib.resolve(name)
        except KeyError:
            existing = None
        if existing is not None and existing != ident:
            return stop('name_conflict', **extra)
        saved = lib.store_version(name, candidate, immutable=True)
        if typed is not None:
            lib.store_signature(name,saved['version'],[list(typed[0]),typed[1]],candidate)
        return stop('registered', saved=saved, **extra)


def brief(result):
    """Suppress audit data without losing the next action."""
    summary = {k: v for k, v in result.items() if k != 'trace'}
    trace = result.get('trace', [])
    if trace:
        last = trace[-1]
        summary['stage'] = last['stage']
        if result['status'] == 'ambiguous':
            summary['choices'] = last['candidates']
        elif result['status'] in ('rejected', 'incomplete'):
            if last['stage'] == 'check':
                summary['failure'] = last
            if 'errors' in last:
                summary['errors'] = last['errors']
            if last['stage']=='synth' and last.get('candidates'):
                summary['provisional_candidates']=len(last['candidates'])
    return summary


def instruction_job(base, instruction):
    """Apply a small AI submission to a separate, trusted suite configuration."""
    if not isinstance(base, dict) or not isinstance(instruction, dict):
        raise ValueError('job and instruction must be JSON objects')
    if set(instruction) not in ({'use'}, {'repair'}, {'use','select'}):
        raise ValueError('instruction must contain use, repair, or use and select')
    if any(value is None for value in instruction.values()):
        raise ValueError('instruction fields may not be null')
    job = dict(base)
    job.pop('repair', None)
    job.pop('select', None)
    job.update(instruction)
    job['canonical_mul'] = True
    _read_job(job)
    return job


def read_json(path):
    with path.open('rb') as f:
        raw = f.read(MAX_REQUEST + 1)
    if len(raw) > MAX_REQUEST:
        raise ValueError('JSON exceeds 64 KiB')
    return json.loads(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    parser.add_argument('--db', default='~/.seed/library.db')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--approve')
    action.add_argument('--remember-failure',action='store_true')
    parser.add_argument('--instruction', type=Path)
    parser.add_argument('--brief', action='store_true')
    args = parser.parse_args()
    try:
        job = read_json(args.job)
        if args.instruction is not None:
            job = instruction_job(job,read_json(args.instruction))
        _read_job(job)
        lib = Library(args.db)
        try:
            if args.remember_failure:
                from points_contract import remember_failure
                result = dict(ok=True,schema='seed-result-1',status='remembered',
                              name=job['name'],counterexample=remember_failure(lib,job))
            else:
                result = develop(lib, job, args.approve)
        finally:
            lib.db.close()
    except (ValueError, TypeError, KeyError, OSError, RecursionError, sqlite3.Error) as exc:
        result = dict(ok=False, schema='seed-result-1', error=type(exc).__name__, detail=str(exc))
    print(encode(brief(result) if args.brief else result))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    sys.exit(main())
