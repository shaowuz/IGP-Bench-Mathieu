"""Parsers for the milestone-ladder objects (fixed by the foundation).

Every parser takes a tagged object, returns plain Python data, and raises
``WitnessError`` on a shape violation.  Packages N, G, H, X import these
and never re-parse objects themselves.
"""

from __future__ import annotations

from typing import Any, Mapping

from sympy import Poly, symbols

from igpbench.objects import canonicalize_object
from tasks.common_verifier import WitnessError, q_polynomial, structured
from tasks.generic.groups import GroupSpec
from tasks.generic.verifier import Perm, _split_tuple_submission, _tuple_facts, orbit_object_fields
from tasks.rigidity.verifier import parse_labels

ROUTES = ("rigidity", "four_point", "rigidity_character_table")
T = symbols("t")


def parse_seed(obj: Mapping[str, Any], spec: GroupSpec) -> tuple[tuple[Perm, ...], dict[str, Any]]:
    """A generating product-one tuple in any labeling; returns (perms, facts)."""

    perms, _labels = _split_tuple_submission(obj, spec)
    return perms, _tuple_facts(perms, spec)


def parse_orbit_object(obj: Mapping[str, Any], spec: GroupSpec) -> tuple[tuple[Perm, ...], int, str | None]:
    """Checkpoint 1 object: ``structured_json{seed, orbit_size[, orbit_sha256]}``.

    The digest is optional (``None`` when absent); the generic orbit check
    compares the declared ``orbit_size`` with the recomputed orbit.
    """

    data, size, digest = orbit_object_fields(obj)
    perms, _facts = parse_seed(data["seed"], spec)
    return perms, size, digest


def parse_j_map(obj: Mapping[str, Any]) -> tuple[Poly, Poly]:
    """``structured_json{P, Q}``: polynomials over Q in the variable ``t``; returns SymPy Polys."""

    data = structured(obj, keys=("P", "Q"))
    _cp, p = q_polynomial(data["P"], variable="t")
    _cq, q = q_polynomial(data["Q"], variable="t")
    if q.is_zero:
        raise WitnessError("Q must be a nonzero polynomial")
    return p, q


def parse_model_object(obj: Mapping[str, Any], spec: GroupSpec) -> dict[str, Any]:
    """Checkpoint 2 object.

    Genus 0: ``structured_json{seed, j_map}``.  Genus >= 1:
    ``structured_json{seed, curve, j_map}`` where ``curve`` is a tagged
    ``multivariate_polynomial`` in (t, u); it is parsed but the verifier
    reports it unsupported in this round.
    """

    canon = canonicalize_object(obj)
    if canon["type"] != "structured_json":
        raise WitnessError("checkpoint 2 expects structured_json")
    keys = set(canon["value"])
    if keys == {"seed", "j_map"}:
        data = structured(obj, keys=("seed", "j_map"))
        perms, facts = parse_seed(data["seed"], spec)
        p, q = parse_j_map(data["j_map"])
        return {"seed": perms, "facts": facts, "P": p, "Q": q, "curve": None}
    if keys == {"seed", "curve", "j_map"}:
        data = structured(obj, keys=("seed", "curve", "j_map"))
        perms, facts = parse_seed(data["seed"], spec)
        curve = canonicalize_object(data["curve"])
        if curve["type"] != "multivariate_polynomial":
            raise WitnessError("curve must be a multivariate_polynomial in (t, u)")
        return {"seed": perms, "facts": facts, "P": None, "Q": None, "curve": curve, "j_map": data["j_map"]}
    raise WitnessError("checkpoint 2 expects keys {seed, j_map} or {seed, curve, j_map}")


def parse_existence_object(obj: Mapping[str, Any], spec: GroupSpec) -> dict[str, Any]:
    """Checkpoint 3 object: ``structured_json{route, seed, ...}``.

    Route ``rigidity_character_table`` carries no seed: its object is
    ``structured_json{route, class_labels}`` with ctbllib class names of the
    group's table (``spec.table_name``); the returned ``seed`` is the empty
    tuple so that the verifier wiring is unchanged.
    """

    canon = canonicalize_object(obj)
    if canon["type"] != "structured_json" or "route" not in canon["value"]:
        raise WitnessError("checkpoint 3 expects structured_json with a route")
    route = canon["value"]["route"]
    if route not in ROUTES:
        raise WitnessError(f"route must be one of {ROUTES}")
    if route == "rigidity_character_table":
        data = structured(obj, keys=("route", "class_labels"))
        return {"route": route, "seed": (), "facts": {}, "class_labels": parse_labels(data["class_labels"])}
    if route == "rigidity":
        data = structured(obj, keys=("route", "seed"))
        perms, facts = parse_seed(data["seed"], spec)
        return {"route": route, "seed": perms, "facts": facts}
    data = structured(obj, keys=("route", "seed", "j_map", "point"))
    perms, facts = parse_seed(data["seed"], spec)
    p, q = parse_j_map(data["j_map"])
    point = canonicalize_object(data["point"])
    if point["type"] == "integer":
        value = (int(point["value"]), 1)
    elif point["type"] == "rational":
        value = (int(point["value"]["numerator"]), int(point["value"]["denominator"]))
    else:
        raise WitnessError("point must be a tagged integer or rational")
    return {"route": route, "seed": perms, "facts": facts, "P": p, "Q": q, "point": value}


__all__ = ["ROUTES", "T", "parse_existence_object", "parse_j_map", "parse_model_object", "parse_orbit_object", "parse_seed"]
