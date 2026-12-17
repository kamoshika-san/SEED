"""Build public model requests from typed jobs and local resolution reports."""
from copy import deepcopy
from type_scope import checked_catalog, plan_scope


def prepare(job, report, catalog):
    """catalog maps pinned refs to (signature, public description).

    Return None for validated local candidates. Never forward a failed search,
    a private check, predicted answers, or the report itself.
    """
    route, status = report['route'], report['status']
    if report['name'] != job['name']:
        raise ValueError('job/report name mismatch')
    if (route,status) == ('local','candidate'):
        return None
    public = dict(name=job['name'],examples=deepcopy(job['examples']))
    if (route,status) == ('stop','need_example'):
        return dict(public,kind='question',args=deepcopy(report['question']['args']),helpers={})
    if (route,status) != ('request','need_implementation'):
        raise ValueError('unresolved stop: '+status)
    types = job['types']
    # Use the same pinned catalog for search and presentation.
    signatures = types.get('functions')
    if signatures is None:
        signatures = {ref:sig for ref,(sig,_) in catalog.items()}
    if 'use' in job:
        signatures = {ref:signatures[ref] for ref in job['use']}
    scope = checked_catalog(dict(types,functions=signatures),len(job['examples'][0][0]))
    depth = job.get('limits',{}).get('calls',3)
    if type(depth) is not int or not 1 <= depth <= 5:
        raise ValueError('invalid call depth')
    available,_ = plan_scope(scope,depth)
    helpers = {}
    for ref in available:
        signature,description = catalog[ref]
        if signature != signatures[ref]:
            raise ValueError('signature mismatch for '+ref)
        helpers[ref] = description
    return dict(public,kind='implementation',helpers=helpers)
