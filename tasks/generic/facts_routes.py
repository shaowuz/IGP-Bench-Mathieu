"""Route ledger fact R1: the tuple's class vector lies on a literature route of the group.

Interface (fixed by the rubric foundation, do not change):

- ``OWNED_FACTS``: the fact ids this module may emit (see ``igpbench/rubric.py``).
- ``make_extractors(spec) -> tuple[FactExtractor, ...]``: extractors receive a
  canonicalized tagged object and return ``igpbench.rubric.Fact`` objects;
  ``()`` for objects they do not apply to, never an exception for a
  well-formed object, ``unsupported`` when a tool is missing.

Fact
----

R1  the class vector of the submitted tuple lies on a route of the hidden
    ledger ``tasks/routes/routes.json`` (``igpbench/routes.py``): the class
    vectors of the generating tuples the literature used for the group.

Objects read: a bare ``tuple`` of permutations or
``structured_json{permutations, class_labels?}`` (as T1), and the tuple
carried by a ``structured_json`` object under ``seed`` (orbit objects and
the milestone objects) or ``branch_cycles`` (cover and family bundles), so
that a route is recognised on every object that names its tuple.

Method: the classes of the tuple are identified in GAP exactly as fact T1
does (``facts_gap_classes.identify_classes``, memoized so that the T1/T4/O5
run of the same object is reused); the identification is canonical only up
to the table automorphism group, whose generators are passed to
``igpbench.routes.match_class_vector`` together with the class names.  The
declared ``class_labels`` play no role: they are recorded in the evidence
only, so R1 cannot be earned by declaring a route's labels.

Statuses: ``verified`` (evidence: the matched routes with their sources and
flags), ``refuted`` (the class vector lies on none of the group's routes),
``unsupported`` (no ctbllib table, GAP absent, identification failed,
ledger unreadable), ``not_applicable`` (the ledger records no route for the
group).  Ambient routes (a tuple in an overgroup) are compared literally
with the G-class names, see ``igpbench/routes.py``.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from igpbench.routes import Route, RoutesError, match_class_vector, routes_for
from igpbench.rubric import NOT_APPLICABLE, REFUTED, UNSUPPORTED, VERIFIED, Fact, FactExtractor
from tasks.common_verifier import WitnessError, gap_available

from .facts_gap_classes import IDENTIFICATION_NOTE, identify_classes, table_name
from .groups import GroupSpec
from .verifier import _split_tuple_submission, _tuple_facts

OWNED_FACTS: tuple[str, ...] = ("R1",)

MATCHING_NOTE = (
    "order of the entries ignored; every image of the class multiset under the table automorphism group is compared; "
    "a fused ledger label such as 23AB admits either class; ambient routes are compared literally with the G-class names"
)


def _carried_tuple(obj: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The tuple object read by R1: the object itself, or its ``seed`` / ``branch_cycles`` member."""

    kind = obj.get("type")
    if kind == "tuple":
        return obj
    if kind != "structured_json":
        return None
    value = obj.get("value")
    if not isinstance(value, Mapping):
        return None
    if {"permutations"} <= set(value) <= {"permutations", "class_labels"}:
        return obj
    for key in ("seed", "branch_cycles"):
        inner = value.get(key)
        if isinstance(inner, Mapping) and inner.get("type") in {"tuple", "structured_json"}:
            return inner
    return None


def _route_extractor(spec: GroupSpec) -> FactExtractor:
    table = table_name(spec)

    def extract(obj: Mapping[str, Any]) -> Sequence[Fact]:
        carrier = _carried_tuple(obj)
        if carrier is None:
            return ()
        try:
            perms, labels = _split_tuple_submission(carrier, spec)
            _tuple_facts(perms, spec)
        except (WitnessError, TypeError, ValueError):
            return ()
        declared = None if labels is None else [label.strip().lower() for label in labels]
        base: dict[str, Any] = {"group": spec.name, "declared": declared, "matching": MATCHING_NOTE}
        try:
            routes: Sequence[Route] = routes_for(spec.name)
        except RoutesError as exc:
            return (Fact("R1", UNSUPPORTED, base, f"route ledger unavailable: {exc}"),)
        base["ledger_routes"] = len(routes)
        if not routes:
            return (Fact("R1", NOT_APPLICABLE, base, f"the route ledger records no route for {spec.name}"),)
        if table is None:
            return (Fact("R1", UNSUPPORTED, base, f"no ctbllib table is registered for {spec.name}"),)
        if not gap_available():
            return (Fact("R1", UNSUPPORTED, {**base, "table": table}, "GAP is unavailable; set IGPBENCH_GAP to a working executable"),)
        identification = identify_classes(spec, perms, labels)
        if identification.data is None:
            return (Fact("R1", UNSUPPORTED, {**base, "table": table}, identification.message or "GAP did not return the class data"),)
        try:
            vector = identification.class_vector or []
            matched = match_class_vector(
                spec.name, vector, class_names=identification.class_names,
                automorphisms=identification.automorphism_generators, routes=routes,
            )
            evidence = {
                **base,
                "table": identification.data["table"],
                "class_vector": vector,
                "identification": IDENTIFICATION_NOTE,
                "table_automorphism_group_order": identification.data["aut_size"],
            }
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            return (Fact("R1", UNSUPPORTED, {**base, "table": table}, f"GAP class data could not be decoded: {exc}"),)
        if matched:
            sources = sorted({source for route in matched for source in route.sources})
            return (Fact(
                "R1", VERIFIED, {**evidence, "routes": [route.summary() for route in matched], "sources": sources},
                f"class vector {vector} lies on literature route(s) {', '.join(route.id for route in matched)} ({', '.join(sources)})",
            ),)
        return (Fact(
            "R1", REFUTED, evidence,
            f"class vector {vector} lies on none of the {len(routes)} literature routes recorded for {spec.name}",
        ),)

    extract.__name__ = f"routes_r1_{spec.task_id}"
    return extract


def make_extractors(spec: GroupSpec) -> tuple[FactExtractor, ...]:
    """The R1 extractor for ``spec``."""

    return (_route_extractor(spec),)


__all__ = ["OWNED_FACTS", "make_extractors"]
