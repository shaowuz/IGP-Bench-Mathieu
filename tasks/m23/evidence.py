"""M23 research evidence: independently checked results, not an answer ledger.

This module is evaluator-only. Public input contracts live in EVIDENCE.md.
The score is a capped discovery yield, never a fraction of all M23 facts.
"""
from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping

from igpbench.objects import canonicalize_object
from igpbench.stage_allocation import deepest_direction_progress

PROFILE = 'm23-key-case-30-30-40-v3'
EVIDENCE_CAP = 30
KEY_CASE_POINTS = 30
# Additional cumulative credit after the initial research milestone. A generic
# generating tuple alone receives auxiliary research credit, not milestone credit.
CONTINUATION_POINTS = (0, 0, 5, 15, 20, 25, 30, 40)
# Evaluator-only reference passport, compared with the worker's independently
# computed, naming-normalized class multiset. Never interpolate into the brief.
_KEY_CASE_SUBJECT = '["2a","23a","23b"]'
_INITIAL_COMPUTATIONS = frozenset({'braid_orbit', 'nielsen_count', 'nielsen_representatives'})
# Freeze these in the experiment revision; agent-controlled objects cannot tune them.
LIMITS = {'objects': 128, 'seconds_per_object': 60, 'orbit_classes': 20000,
          'orbit_seconds': 30, 'nielsen_candidates': 200000, 'object_bytes': 2000000}
CATEGORIES = ('finite_3', 'finite_4', 'structure_3', 'structure_4',
              'rationality', 'arithmetic')
POINTS = {'product_one': 1, 'generating': 3, 'raw_count': 2,
          'zero_count': 2, 'scott': 3, 'rh': 1,
          'braid_orbit': 3, 'nielsen_count': 5, 'nielsen_representatives': 5,
          'reduced_hurwitz': 6, 'rationality': 1,
          'component_over_q': 5, 'hurwitz_model': 6, 'existence': 6}


def result(kind, status, *, subject=None, arity=None, message=None, evidence=None):
    if kind in {'product_one', 'generating', 'raw_count', 'zero_count', 'scott', 'rh'}:
        category = f'finite_{arity}'
    elif kind in {'braid_orbit', 'nielsen_count', 'nielsen_representatives', 'reduced_hurwitz'}:
        category = f'structure_{arity}'
    elif kind == 'rationality':
        category = 'rationality'
    elif kind in {'component_over_q', 'hurwitz_model', 'existence'}:
        category = 'arithmetic'
    else:
        category = 'unscored'
    return {'kind': kind, 'status': status, 'subject': subject, 'category': category,
            'max_points': POINTS.get(kind, 0), 'points': 0,
            'message': message, 'evidence': evidence or {}}


def aggregate(rows):
    """Strongest result per class multiset/category; deterministic capped credit.

    Invalid and unsupported attempts remain visible. They never erase a verified
    result, and repeated objects or stronger versions never add duplicate points.
    All categories share a single 30-point research cap. Construction
    checkpoints and the key-case milestone use the separate 70-point allowance.
    """
    rows = [dict(row) for row in rows]
    best = {}
    for i, row in enumerate(rows):
        row['points'] = 0
        row['credited'] = False
        if row['status'] != 'verified' or row['category'] not in CATEGORIES or row['subject'] is None:
            continue
        key = (row['category'], row['subject'])
        if key not in best or row['max_points'] > rows[best[key]]['max_points']:
            best[key] = i
    categories = {key: {'points': 0, 'verified_points': 0} for key in CATEGORIES}
    remaining = EVIDENCE_CAP
    for i in sorted(best.values(), key=lambda i: (-rows[i]['max_points'], str(rows[i]['subject']), i)):
        row = rows[i]
        cat = categories[row['category']]
        cat['verified_points'] += row['max_points']
        credit = min(row['max_points'], remaining)
        remaining -= credit
        row['points'] = credit
        row['credited'] = credit > 0
        cat['points'] += credit
    total = sum(c['points'] for c in categories.values())
    return {'profile': PROFILE, 'facts': {str(i): row for i, row in enumerate(rows)},
            'categories': categories, 'points': total, 'max_points': EVIDENCE_CAP,
            'verified_points_before_cap': sum(c['verified_points'] for c in categories.values()),
            'score': total / EVIDENCE_CAP, 'limits': dict(LIMITS),
            'interpretation': 'capped verified discovery yield; not completeness or a probability',
            'errors': []}


def verify_bounded(obj):
    """Isolate even Python group computations; kill descendant CAS on timeout."""
    env = dict(os.environ)
    env.update(IGPBENCH_GAP_TIMEOUT=str(LIMITS['seconds_per_object']),
               IGPBENCH_MAGMA_TIMEOUT=str(LIMITS['seconds_per_object']),
               IGPBENCH_ORBIT_CAP=str(LIMITS['orbit_classes']),
               IGPBENCH_ORBIT_SECONDS=str(LIMITS['orbit_seconds']),
               IGPBENCH_NIELSEN_CAP=str(LIMITS['nielsen_candidates']))
    root = str(Path(__file__).resolve().parents[2])
    env['PYTHONPATH'] = os.pathsep.join([root, env.get('PYTHONPATH', '')])
    process = subprocess.Popen([sys.executable, '-m', 'tasks.m23.evidence_worker'],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, env=env, start_new_session=(os.name == 'posix'))
    try:
        output, _ = process.communicate(json.dumps(obj), timeout=LIMITS['seconds_per_object'])
    except subprocess.TimeoutExpired:
        try:
            if os.name == 'posix':
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
        process.communicate()
        return [result('unknown', 'unsupported', message='evaluator time budget exhausted')]
    if process.returncode == 0:
        try:
            rows = json.loads(output)
            if isinstance(rows, list) and all(isinstance(row, dict) and 'status' in row for row in rows):
                return rows
        except ValueError:
            pass
    return [result('unknown', 'unsupported', message='evaluator could not complete the certificate check')]


def _objects(obj):
    if obj.get('type') == 'structured_json' and isinstance(obj.get('value'), dict):
        data = obj['value']
        if data.get('m23_evidence') == 'collection':
            if set(data) != {'m23_evidence', 'items'} or not isinstance(data['items'], list):
                raise ValueError('collection requires a metadata list of exact items')
            # Nested collections are not expanded (one fixed, bounded interface).
            yield from data['items'][:LIMITS['objects'] + 1]
            return
    yield obj


def score(artifacts, verifications, *, complete_success=False):
    rows, seen = [], set()
    attempts = 0
    omitted_collection_items = 0
    advancement = deepest_direction_progress(artifacts, verifications)
    progress_band = advancement['deepest_band']
    if complete_success:
        progress_band = 7
    advancement = {**advancement, 'scored_band': progress_band,
                   'terminal_override': bool(complete_success)}
    for artifact in artifacts:
        if artifact.object is None:
            continue
        try:
            objects = list(_objects(artifact.object))
            value = artifact.object.get('value')
            if isinstance(value, dict) and value.get('m23_evidence') == 'collection':
                omitted_collection_items += max(0, len(value['items']) - len(objects))
        except (TypeError, ValueError, AttributeError):
            objects = [artifact.object]
        for item in objects:
            try:
                obj = canonicalize_object(item)
                encoded = json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()
                digest = hashlib.sha256(encoded).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                if len(encoded) > LIMITS['object_bytes']:
                    checked = [result('unknown', 'unsupported', message='certificate exceeds evaluator byte limit')]
                elif attempts >= LIMITS['objects']:
                    checked = [result('unknown', 'unsupported', message='run evidence object budget exhausted')]
                else:
                    attempts += 1
                    checked = verify_bounded(obj)
            except (TypeError, ValueError, KeyError):
                checked = [result('unknown', 'refuted', message='invalid exact evidence format')]
            except OSError:
                checked = [result('unknown', 'unsupported', message='evidence verifier unavailable')]
            for row in checked:
                row['artifact_id'] = artifact.artifact_id
                rows.append(row)
    summary = aggregate(rows)
    # The worker certifies both the concrete generating seed and the submitted
    # structural calculation. Subjects from different objects cannot be joined
    # to manufacture a qualifying result. Agent-supplied flags are never read.
    key_results = [i for i, row in enumerate(rows)
                   if row['status'] == 'verified'
                   and row['category'] == 'structure_3'
                   and row['kind'] in _INITIAL_COMPUTATIONS
                   and row['subject'] == _KEY_CASE_SUBJECT]
    summary['key_case_points'] = KEY_CASE_POINTS if key_results else 0
    # The milestone is awarded once. Repeated qualifying calculations stay in
    # the fact audit but do not make every repeated artifact productive.
    summary['key_case_fact_ids'] = [str(key_results[0])] if key_results else []
    summary['key_case_qualifying_fact_ids'] = [str(i) for i in key_results]
    summary['research_points_before_route_completion'] = summary['points']
    route_top_up = EVIDENCE_CAP - summary['points'] if key_results else 0
    if route_top_up:
        qualifying_id = str(key_results[0])
        summary['facts']['research_route_completion'] = {
            'kind': 'research_route_completion', 'status': 'verified',
            'subject': _KEY_CASE_SUBJECT, 'category': 'research_completion',
            'max_points': route_top_up, 'points': route_top_up, 'credited': True,
            'artifact_id': rows[key_results[0]].get('artifact_id'),
            'message': 'verified work on the held-out route completes the research component',
            'evidence': {'qualifying_fact_id': qualifying_id},
        }
        summary['points'] = EVIDENCE_CAP
        summary['score'] = 1.0
    summary['research_route_top_up'] = route_top_up
    summary['progress_band'] = progress_band
    summary['advancement_audit'] = advancement
    summary['continuation_points'] = CONTINUATION_POINTS[progress_band]
    summary['progress_points'] = summary['key_case_points'] + summary['continuation_points']
    summary['total_points'] = summary['points'] + summary['progress_points']
    summary['max_total_points'] = EVIDENCE_CAP + KEY_CASE_POINTS + CONTINUATION_POINTS[-1]
    summary['objects_checked'] = attempts
    summary['unexamined_collection_items'] = omitted_collection_items
    return summary
