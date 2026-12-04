"""Tuple-keyed allocation; graph dependencies never merge distinct tuples."""
import json
from collections import defaultdict
from .models import ArtifactKind

PROFILE = 'tuple-route-credit-v2'


def route_key(group, labels):
    if not isinstance(group, str) or not group.strip():
        return None
    if not isinstance(labels, (list, tuple)) or not labels or not all(
        isinstance(x, str) and x.strip() for x in labels
    ):
        return None
    return json.dumps([group.strip().casefold(), sorted(x.strip().casefold() for x in labels)], separators=(',', ':'))


def legacy_allocation(artifacts, useful_ids, observations=(), group=None, evidence_rows=()):
    by_id = {a.artifact_id: a for a in artifacts if a.kind == ArtifactKind.NORMAL and a.finalized}
    useful = set(useful_ids) & by_id.keys()
    keys = defaultdict(set)
    public = set()
    sources = {}
    # Only successful class-identification facts, not element orders or captions.
    for aid, fact in observations:
        if aid not in by_id or fact.id not in {'T1', 'R1'}:
            continue
        evidence = fact.evidence
        # A refuted R1 can still contain independently identified classes: it
        # means no historical match, not an invalid class identification.
        if fact.status not in {'verified', 'refuted'}:
            continue
        key = route_key(evidence.get('actual_tuple_group') or evidence.get('group') or evidence.get('table') or group,
                        evidence.get('class_vector'))
        if key:
            keys[aid].add(key)
            sources[aid] = 'class-identification'
    for row in evidence_rows:
        if row.get('status') != 'verified' or row.get('artifact_id') not in by_id:
            continue
        try:
            labels = json.loads(row.get('subject') or 'null')
        except (ValueError, TypeError):
            continue
        evidence = row.get('evidence') or {}
        if labels is None:
            labels = evidence.get('class_vector')
        key = route_key(evidence.get('actual_tuple_group') or evidence.get('group') or evidence.get('table') or group, labels)
        if key:
            keys[row['artifact_id']].add(key)
            sources[row['artifact_id']] = 'verified-evidence-subject'
    # Explicit attribution records are available to new runs; declarations
    # determine accounting only and never confer mathematical credit.
    for aid, artifact in by_id.items():
        obj = getattr(artifact, 'object', None) or {}
        value = obj.get('value', {}) if obj.get('type') == 'structured_json' else {}
        declaration = value.get('route_attribution') if isinstance(value, dict) else None
        targets = [aid]
        if isinstance(declaration, dict):
            targets = declaration.get('artifacts', [])
            declaration = declaration.get('routes')
            if not isinstance(targets, list) or not all(isinstance(t, str) and t in by_id for t in targets):
                continue
        for target in targets:
            if keys[target]:
                continue
            if declaration == 'public':
                public.add(target)
                sources[target] = 'declared-public'
            elif isinstance(declaration, list):
                declared = [route_key(r.get('group'), r.get('classes')) for r in declaration if isinstance(r, dict)]
                if len(declared) == len(declaration) and declared and all(declared):
                    keys[target].update(declared)
                    public.discard(target)
                    sources[target] = 'declared-unverified'
    # No inference from graph connectivity: unidentified descendants remain
    # unknown rather than silently acquiring another tuple's identity.
    remaining = set(by_id) - useful
    routes = defaultdict(list)
    unknown = sorted(aid for aid in remaining if not keys[aid] and aid not in public)
    for aid in sorted(remaining):
        for key in sorted(keys[aid]):
            routes[key].append(aid)
    result = {'resource_allocation_profile': PROFILE,
              'uncredited_route_count': len(routes),
              'uncredited_routes': tuple(tuple(routes[k]) for k in sorted(routes)),
              'route_allocation_audit': {'routes': dict(sorted(routes.items())),
                  'artifact_routes': {aid: sorted(v) for aid, v in keys.items() if v},
                  'sources': sources, 'public_artifact_ids': sorted(public),
                  'unassigned_artifact_ids': unknown, 'resource_totals': {}}}
    for suffix, field in [('tok', 'output_tokens'), ('cpu', 'cpu_time'), ('time', 'worker_time')]:
        cost = lambda aid: getattr(by_id[aid].resource_usage, field)
        total = sum(cost(aid) for aid in by_id)
        credited = sum(cost(aid) for aid in useful)
        # Shared work contributes 1/k to each route, hence exactly once overall.
        uncredited = sum(sum(cost(aid) / len(keys[aid]) for aid in aids) for aids in routes.values())
        result['U_' + suffix] = credited / total if total > 0 else None
        result['V_' + suffix] = (uncredited / (len(routes) * credited) if routes else 0.0) if credited > 0 and not unknown else None
        result['route_allocation_audit']['resource_totals'][suffix] = {
            'total': total, 'credited': credited, 'uncredited_route': uncredited,
            'public': sum(cost(aid) for aid in public),
            'unassigned': sum(cost(aid) for aid in unknown)}
    return result


def allocation(artifacts, useful_ids, observations=(), group=None, evidence_rows=()):
    from .stage_allocation import allocation as current
    return current(artifacts, useful_ids, observations, group, evidence_rows)
