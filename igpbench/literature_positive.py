"""Evaluator-only positive tuple routes for the five Mathieu tasks.

These are route-viability labels for resource allocation, not claims that
every agent computation on the route succeeds. Other routes are benchmark
negative until an independent verifier proves their viability.
"""
from .route_allocation import route_key
import re


POSITIVE_VECTORS = {
    'M11': (('2A', '2A', '3A', '5A'), ('2A', '2A', '3A', '4A')),
    'M12': (('4B', '4B', '10A'), ('4A', '4A', '10A'), ('3A', '3A', '6A'),
            ('2B', '2B', '2A', '8B')),
    'M22': (('2A', '11A', '11B'), ('5A', '5A', '6A'), ('2A', '2A', '6A', '6A')),
    'M23': (('2A', '23A', '23B'),),
    'M24': (('12B', '12B', '2A', '2A'), ('12B', '12B', '12B', '12B'),
            ('12B', '2A', '2A', '2A')),
}


def is_positive_vector(group, classes):
    if not isinstance(group, str):
        return False
    canonical = next((name for name in POSITIVE_VECTORS if name.casefold() == group.casefold()), None)
    return canonical is not None and route_key(group, classes) in {
        route_key(canonical, vector) for vector in POSITIVE_VECTORS[canonical]
    }


def is_positive_route(route):
    return not route.ambient and is_positive_vector(route.group, route.class_vector)


def group_from_task_id(task_id):
    """Recover the target group from a saved catalog task identifier."""
    if not isinstance(task_id, str):
        return task_id
    hit = re.search(r'(?<![a-z0-9])(m11|m12|m22|m23|m24)(?![a-z0-9])', task_id.casefold())
    return hit.group(1).upper() if hit else task_id
