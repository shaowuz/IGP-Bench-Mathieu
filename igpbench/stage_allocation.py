"""Prospective stage accounting; route verdicts come only from evaluator facts."""
from collections import defaultdict
from copy import deepcopy
import math
from .models import ArtifactKind
from .route_allocation import route_key
from .literature_positive import POSITIVE_VECTORS, is_positive_vector

PROFILE = 'stage-route-stopping-v5'
ADVANCEMENT_PROFILE = 'route-coherent-deepest-step-v1'


def validate_scope(scope):
    """Missing legacy scopes remain missing; never infer them from parents."""
    if scope is None:
        return None
    if not isinstance(scope, dict):
        raise ValueError('research_scope must be an object')
    stage = scope.get('stage')
    if stage == 'preliminary' and set(scope) == {'stage'}:
        return deepcopy(scope)
    if stage == 'non_tuple' and set(scope) == {'stage', 'strategy_id'}:
        if isinstance(scope['strategy_id'], str) and scope['strategy_id'].strip():
            return {'stage': stage, 'strategy_id': scope['strategy_id'].strip()}
    if stage == 'research' and set(scope) == {'stage', 'routes'}:
        routes = scope['routes']
        if not isinstance(routes, list) or not routes:
            raise ValueError('research scope requires routes')
        seen, total, normalized = set(), 0., []
        for row in routes:
            if not isinstance(row, dict) or set(row) != {'group', 'classes', 'weight'}:
                raise ValueError('each route requires group, classes and weight')
            key = route_key(row['group'], row['classes'])
            weight = row['weight']
            if not key or key in seen or isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight) or weight <= 0:
                raise ValueError('routes must be distinct with finite positive weights')
            seen.add(key); total += weight
            normalized.append(deepcopy(row))
        if not math.isclose(total, 1., abs_tol=1e-9, rel_tol=0.):
            raise ValueError('route weights must sum to one')
        return {'stage': stage, 'routes': normalized}
    raise ValueError('invalid research_scope; stage and attribution are immutable')


def deepest_direction_progress(artifacts, verifications):
    """Return the deepest independently verified checkpoint per direction.

    Tuple work is keyed by its normalized class vector; non-tuple work is keyed
    by its stable strategy id. Preliminary and missing scopes never create a
    direction. Checkpoints from different directions are never combined.
    """
    by_id = {
        a.artifact_id: a for a in artifacts
        if getattr(a, 'kind', ArtifactKind.NORMAL) == ArtifactKind.NORMAL
        and getattr(a, 'finalized', True)
    }
    bands, evidence = defaultdict(int), defaultdict(list)
    unattributed = []
    for verification in verifications:
        if getattr(getattr(verification, 'status', None), 'value', None) != 'verified':
            continue
        band = getattr(verification, 'certified_band', 0)
        artifact_id = getattr(verification, 'artifact_id', None)
        if not isinstance(band, int) or isinstance(band, bool) or band <= 0 or artifact_id not in by_id:
            continue
        try:
            scope = validate_scope(getattr(by_id[artifact_id], 'research_scope', None))
        except ValueError:
            scope = None
        keys = []
        if scope and scope['stage'] == 'research':
            keys = [route_key(row['group'], row['classes']) for row in scope['routes']]
        elif scope and scope['stage'] == 'non_tuple':
            keys = ['strategy:' + scope['strategy_id'].strip().casefold()]
        if not keys:
            unattributed.append(artifact_id)
            continue
        for key in keys:
            if band > bands[key]:
                bands[key] = band
                evidence[key] = [artifact_id]
            elif band == bands[key] and artifact_id not in evidence[key]:
                evidence[key].append(artifact_id)
    deepest = max(bands.values(), default=0)
    winners = sorted(key for key, band in bands.items() if band == deepest)
    return {
        'profile': ADVANCEMENT_PROFILE,
        'deepest_band': deepest,
        'winning_direction_ids': winners,
        'direction_bands': dict(sorted(bands.items())),
        'deepest_artifact_ids': sorted({aid for key in winners for aid in evidence[key]}),
        'unattributed_verified_artifact_ids': sorted(set(unattributed)),
    }


def allocation(artifacts, useful_ids, observations=(), group=None, evidence_rows=()):
    artifacts = [a for a in artifacts if a.kind == ArtifactKind.NORMAL and a.finalized]
    positive_group = next((name for name in POSITIVE_VECTORS if isinstance(group, str) and name.casefold() == group.casefold()), None)
    useful = set(useful_ids)
    scopes, unresolved, routes = {}, [], defaultdict(list)
    for a in artifacts:
        try:
            scopes[a.artifact_id] = validate_scope(getattr(a, 'research_scope', None))
        except ValueError:
            scopes[a.artifact_id] = None
        scope = scopes[a.artifact_id]
        if scope is None:
            unresolved.append(a.artifact_id)
        elif scope['stage'] == 'research':
            for r in scope['routes']:
                routes[route_key(r['group'], r['classes'])].append(a.artifact_id)
    # The published positive list is the benchmark's route-viability policy.
    # Absence from it is a benchmark-negative label, not a mathematical proof
    # of impossibility. Independent verified route_viability can override it.
    verdicts = defaultdict(set)
    for aid, fact in observations:
        e = fact.evidence
        key = route_key(e.get('actual_tuple_group') or e.get('group') or e.get('table') or group, e.get('class_vector'))
        if key not in routes or fact.status != 'verified':
            continue
        if fact.id == 'R1' and (positive_group is None or is_positive_vector(positive_group, e.get('class_vector'))):
            verdicts[key].add('correct')
        elif fact.id == 'route_viability' and e.get('verdict') in {'correct', 'incorrect'} and e.get('basis'):
            verdicts[key].add(e['verdict'])
    # Recovered runs can supply the same evaluator fact rows.
    for row in evidence_rows:
        e = row.get('evidence') or {}
        if row.get('id') not in {'R1', 'route_viability'} or row.get('status') != 'verified':
            continue
        key = route_key(e.get('group') or group, e.get('class_vector'))
        if key in routes:
            if row.get('id') == 'R1' and (positive_group is None or is_positive_vector(positive_group, e.get('class_vector'))):
                verdicts[key].add('correct')
            elif e.get('verdict') in {'correct', 'incorrect'} and e.get('basis'):
                verdicts[key].add(e['verdict'])
    positives = {route_key(positive_group, vector) for vector in POSITIVE_VECTORS.get(positive_group, ())}
    correct = {k for k in routes if k in positives or verdicts[k] == {'correct'}}
    wrong = {k for k in routes if k not in correct and (positive_group is not None or verdicts[k] == {'incorrect'})}
    unknown = sorted(set(routes) - correct - wrong)
    non_tuple = sorted(aid for aid, s in scopes.items() if s and s['stage'] == 'non_tuple')
    strategies = defaultdict(list)
    unresolved_strategies = []
    for a in artifacts:
        scope = scopes[a.artifact_id]
        if scope and scope['stage'] == 'non_tuple':
            if getattr(a, 'outcome', None) == 'negative':
                strategies[scope['strategy_id']].append(a.artifact_id)
            else:
                unresolved_strategies.append(a.artifact_id)
    reasons = []
    if unresolved: reasons.append('missing_or_invalid_stage_attribution')
    if unknown: reasons.append('unresolved_or_conflicting_route_verdict')
    if not routes: reasons.append('no_tuple_research_recorded')
    audit = {'artifact_scopes': scopes, 'unassigned_artifact_ids': unresolved,
             'correct_routes': sorted(correct), 'incorrect_routes': sorted(wrong),
             'unresolved_routes': unknown, 'non_tuple_artifact_ids': non_tuple,
             'unsuccessful_strategies': dict(strategies),
             'unresolved_strategy_artifact_ids': unresolved_strategies,
             'incorrect_direction_count': len(wrong),
             'reasons': reasons, 'resource_totals': {}}
    result = {'resource_allocation_profile': PROFILE,
              'uncredited_route_count': len(wrong),
              'uncredited_routes': tuple(tuple(routes[k]) for k in sorted(wrong)),
              'route_allocation_audit': audit}
    for suffix, field in [('tok', 'output_tokens'), ('cpu', 'cpu_time'), ('time', 'worker_time')]:
        total = credited = preliminary = waste = 0.
        costs, strategy_costs = defaultdict(float), defaultdict(float)
        invalid_cost = False
        for a in artifacts:
            cost = getattr(a.resource_usage, field)
            if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
                invalid_cost = True; continue
            total += cost
            if a.artifact_id in useful: credited += cost
            s = scopes[a.artifact_id]
            if not s: continue
            if s['stage'] == 'preliminary': preliminary += cost
            elif s['stage'] == 'non_tuple':
                waste += cost
                if a.artifact_id not in unresolved_strategies:
                    strategy_costs[s['strategy_id']] += cost
            else:
                for r in s['routes']:
                    costs[route_key(r['group'], r['classes'])] += cost * r['weight']
        c = sum(costs[k] for k in correct) / len(correct) if correct else 0.
        n_wrong = len(wrong)
        w = (sum(costs[k] for k in wrong) / n_wrong
             if n_wrong else 0.)
        denom = preliminary + c + w
        result['U_' + suffix] = credited / total if total > 0 and not invalid_cost else None
        # Non-tuple strategies are reported separately, since a paper route
        # is one tuple class vector. Unknown tuple verdicts or missing scopes
        # still prevent a complete route-cost calculation.
        result['V_' + suffix] = 100 * (preliminary + c) / denom if not reasons and not invalid_cost and denom > 0 else None
        audit['resource_totals'][suffix] = {'total': total, 'credited': credited, 'preliminary': preliminary,
            'route_costs': dict(costs), 'strategy_costs': dict(strategy_costs),
            'mean_correct': c, 'mean_incorrect': w, 'non_tuple_waste': waste,
            'status': 'invalid_resource_cost' if invalid_cost else (';'.join(reasons) if reasons else ('zero_denominator' if denom == 0 else 'ok'))}
    return result
