"""Generic, deterministic mathematical-object language for IGPBench.

Objects use a JSON-compatible tagged representation::

    {"type": "rational", "value": {"numerator": 1, "denominator": 2}}

The public equality relation is intentionally conservative: two objects are equal
only when this module can establish equality deterministically under the declared
representation. It does not attempt arbitrary mathematical isomorphism testing.
"""

from __future__ import annotations

import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from sympy import Poly, Rational as SymRational, symbols
from sympy.combinatorics import Permutation as SymPermutation
from sympy.combinatorics.perm_groups import PermutationGroup as SymPermutationGroup

SCHEMA_VERSION = 2

OBJECT_TYPES = {
    "integer",
    "rational",
    "algebraic_number",
    "number_field",
    "field_presentation",
    "field_element",
    "sequence",
    "tuple",
    "finite_set",
    "partition",
    "permutation",
    "permutation_group",
    "polynomial",
    "multivariate_polynomial",
    "rational_function",
    "multivariate_rational_function",
    "algebraic_point",
    "algebraic_curve",
    "rational_map",
    "divisor",
    "field_automorphism",
    "function_field",
    "matrix",
    "table",
    "structured_json",
    "opaque_file",
}


class ObjectValidationError(ValueError):
    """Raised when a mathematical object does not satisfy its schema."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ObjectValidationError(message)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _tag(obj: Any) -> tuple[str, Any]:
    _require(isinstance(obj, Mapping), "object must be a mapping")
    _require(set(obj.keys()) == {"type", "value"}, "object must contain exactly 'type' and 'value'")
    typ = obj["type"]
    _require(isinstance(typ, str) and typ in OBJECT_TYPES, f"unknown object type: {typ!r}")
    return typ, obj["value"]


def _canonical_json_scalar(value: Any) -> Any:
    if value is None or isinstance(value, (bool, str)) or _is_int(value):
        return value
    if isinstance(value, float):
        _require(math.isfinite(value), "structured_json floats must be finite")
        return 0.0 if value == 0.0 else value
    raise ObjectValidationError(f"unsupported structured_json scalar: {type(value).__name__}")


def deterministic_json(value: Any) -> str:
    """Serialize JSON-compatible data in a deterministic byte-for-byte form."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def serialize_object(obj: Mapping[str, Any]) -> str:
    """Canonicalize and deterministically serialize an object."""

    return deterministic_json(canonicalize_object(obj))


def object_hash(obj: Mapping[str, Any]) -> str:
    """SHA-256 hash of canonical serialization.

    This is a storage/content fingerprint, not a replacement for ``objects_equal``.
    Some exact equality relations are intentionally stronger than serialized
    presentation equality (notably permutation groups and opaque-file metadata).
    """

    return hashlib.sha256(serialize_object(obj).encode("utf-8")).hexdigest()


def objects_equal(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    """Deterministic mathematical equality under IGPBench's object semantics."""

    l = canonicalize_object(left)
    r = canonicalize_object(right)
    return _canonical_objects_equal(l, r)


def _unordered_objects_equal(left: Sequence[Mapping[str, Any]], right: Sequence[Mapping[str, Any]]) -> bool:
    if len(left) != len(right):
        return False
    used = [False] * len(right)
    for item in left:
        for i, candidate in enumerate(right):
            if not used[i] and _canonical_objects_equal(item, candidate):
                used[i] = True
                break
        else:
            return False
    return True


def _structured_values_equal(left: Any, right: Any) -> bool:
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        left_is_object = set(left.keys()) == {"type", "value"} and left.get("type") in OBJECT_TYPES
        right_is_object = set(right.keys()) == {"type", "value"} and right.get("type") in OBJECT_TYPES
        if left_is_object or right_is_object:
            return bool(left_is_object and right_is_object and _canonical_objects_equal(left, right))
        if set(left.keys()) != set(right.keys()):
            return False
        return all(_structured_values_equal(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_structured_values_equal(a, b) for a, b in zip(left, right))
    return left == right


def _canonical_objects_equal(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    """Compare two already-canonical objects, recursively where needed."""

    if left["type"] != right["type"]:
        return False
    typ = left["type"]
    lv, rv = left["value"], right["value"]

    if typ in {"integer", "rational", "permutation"}:
        return left == right
    if typ == "opaque_file":
        return lv["sha256"] == rv["sha256"]
    if typ == "permutation_group":
        return _permutation_groups_equal(left, right)
    if typ in {"sequence", "tuple"}:
        return len(lv) == len(rv) and all(_canonical_objects_equal(a, b) for a, b in zip(lv, rv))
    if typ == "finite_set":
        return _unordered_objects_equal(lv, rv)
    if typ == "partition":
        if len(lv) != len(rv):
            return False
        used = [False] * len(rv)
        for block in lv:
            for i, candidate in enumerate(rv):
                if not used[i] and _unordered_objects_equal(block, candidate):
                    used[i] = True
                    break
            else:
                return False
        return True
    if typ == "matrix":
        if lv["rows"] != rv["rows"] or lv["cols"] != rv["cols"]:
            return False
        return all(
            _canonical_objects_equal(a, b)
            for lrow, rrow in zip(lv["entries"], rv["entries"])
            for a, b in zip(lrow, rrow)
        )
    if typ in {"number_field", "field_presentation"}:
        return lv["generator"] == rv["generator"] and _canonical_objects_equal(
            lv["defining_polynomial"], rv["defining_polynomial"]
        )
    if typ in {"algebraic_number", "field_element"}:
        return _canonical_objects_equal(lv["field"], rv["field"]) and len(lv["coefficients"]) == len(
            rv["coefficients"]
        ) and all(_canonical_objects_equal(a, b) for a, b in zip(lv["coefficients"], rv["coefficients"]))
    if typ == "polynomial":
        if lv["coefficient_ring"] != rv["coefficient_ring"] or lv["variable"] != rv["variable"]:
            return False
        if [t["exponent"] for t in lv["terms"]] != [t["exponent"] for t in rv["terms"]]:
            return False
        return all(
            _canonical_objects_equal(a["coefficient"], b["coefficient"])
            for a, b in zip(lv["terms"], rv["terms"])
        )
    if typ == "multivariate_polynomial":
        if lv["coefficient_ring"] != rv["coefficient_ring"] or lv["variables"] != rv["variables"]:
            return False
        if [t["exponents"] for t in lv["terms"]] != [t["exponents"] for t in rv["terms"]]:
            return False
        return all(
            _canonical_objects_equal(a["coefficient"], b["coefficient"])
            for a, b in zip(lv["terms"], rv["terms"])
        )
    if typ in {"rational_function", "multivariate_rational_function"}:
        return _canonical_objects_equal(lv["numerator"], rv["numerator"]) and _canonical_objects_equal(
            lv["denominator"], rv["denominator"]
        )
    if typ == "algebraic_point":
        return lv["projective"] == rv["projective"] and len(lv["coordinates"]) == len(rv["coordinates"]) and all(
            _canonical_objects_equal(a, b) for a, b in zip(lv["coordinates"], rv["coordinates"])
        )
    if typ == "algebraic_curve":
        return (
            _base_fields_equal(lv["base_field"], rv["base_field"])
            and lv["variables"] == rv["variables"]
            and lv["projective"] == rv["projective"]
            and len(lv["equations"]) == len(rv["equations"])
            and all(_canonical_objects_equal(a, b) for a, b in zip(lv["equations"], rv["equations"]))
        )
    if typ == "rational_map":
        return (
            lv["source_variables"] == rv["source_variables"]
            and lv["target_coordinates"] == rv["target_coordinates"]
            and len(lv["coordinate_functions"]) == len(rv["coordinate_functions"])
            and all(_canonical_objects_equal(a, b) for a, b in zip(lv["coordinate_functions"], rv["coordinate_functions"]))
        )
    if typ == "divisor":
        return len(lv["terms"]) == len(rv["terms"]) and all(
            a["multiplicity"] == b["multiplicity"] and _canonical_objects_equal(a["point"], b["point"])
            for a, b in zip(lv["terms"], rv["terms"])
        )
    if typ == "field_automorphism":
        return _canonical_objects_equal(lv["field"], rv["field"]) and _canonical_objects_equal(
            lv["generator_image"], rv["generator_image"]
        )
    if typ == "function_field":
        return (
            _base_fields_equal(lv["constant_field"], rv["constant_field"])
            and lv["transcendental"] == rv["transcendental"]
            and lv["generators"] == rv["generators"]
            and lv["degree"] == rv["degree"]
            and len(lv["relations"]) == len(rv["relations"])
            and all(_canonical_objects_equal(a, b) for a, b in zip(lv["relations"], rv["relations"]))
        )
    if typ == "table":
        if lv["columns"] != rv["columns"] or len(lv["rows"]) != len(rv["rows"]):
            return False
        return all(
            _canonical_objects_equal(a, b)
            for lrow, rrow in zip(lv["rows"], rv["rows"])
            for a, b in zip(lrow, rrow)
        )
    if typ == "structured_json":
        return _structured_values_equal(lv, rv)
    raise AssertionError(f"unhandled equality for object type: {typ}")


def validate_object(obj: Mapping[str, Any]) -> None:
    """Validate by canonicalizing; raises ObjectValidationError on failure."""

    canonicalize_object(obj)


def _canon_integer(value: Any) -> dict[str, Any]:
    _require(_is_int(value), "integer.value must be an integer")
    return {"type": "integer", "value": value}


def _canon_rational(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "rational.value must be a mapping")
    _require(set(value.keys()) == {"numerator", "denominator"}, "rational requires numerator and denominator")
    n, d = value["numerator"], value["denominator"]
    _require(_is_int(n) and _is_int(d), "rational numerator/denominator must be integers")
    _require(d != 0, "rational denominator cannot be zero")
    f = Fraction(n, d)
    return {"type": "rational", "value": {"numerator": f.numerator, "denominator": f.denominator}}


def _fraction_from_obj(obj: Mapping[str, Any]) -> Fraction:
    canon = canonicalize_object(obj)
    typ = canon["type"]
    if typ == "integer":
        return Fraction(canon["value"], 1)
    if typ == "rational":
        v = canon["value"]
        return Fraction(v["numerator"], v["denominator"])
    raise ObjectValidationError("coefficient must be integer or rational for this exact normalization")


def _obj_from_fraction(value: Fraction) -> dict[str, Any]:
    if value.denominator == 1:
        return {"type": "integer", "value": value.numerator}
    return {"type": "rational", "value": {"numerator": value.numerator, "denominator": value.denominator}}


def _sort_canonical_objects(items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    canonical = [canonicalize_object(item) for item in items]
    return sorted(canonical, key=deterministic_json)


def _canon_ordered_collection(typ: str, value: Any) -> dict[str, Any]:
    _require(isinstance(value, list), f"{typ}.value must be a list")
    return {"type": typ, "value": [canonicalize_object(x) for x in value]}


def _canon_finite_set(value: Any) -> dict[str, Any]:
    _require(isinstance(value, list), "finite_set.value must be a list")
    items = _sort_canonical_objects(value)
    keys = [deterministic_json(x) for x in items]
    _require(len(keys) == len(set(keys)), "finite_set contains duplicate members after canonicalization")
    for i, item in enumerate(items):
        _require(
            not any(_canonical_objects_equal(item, other) for other in items[i + 1 :]),
            "finite_set contains mathematically equal duplicate members",
        )
    return {"type": "finite_set", "value": items}


def _canon_partition(value: Any) -> dict[str, Any]:
    _require(isinstance(value, list), "partition.value must be a list of blocks")
    blocks: list[list[dict[str, Any]]] = []
    for block in value:
        _require(isinstance(block, list) and block, "partition blocks must be non-empty lists")
        members = _sort_canonical_objects(block)
        keys = [deterministic_json(x) for x in members]
        _require(len(keys) == len(set(keys)), "partition block contains duplicate members")
        for i, item in enumerate(members):
            _require(
                not any(_canonical_objects_equal(item, other) for other in members[i + 1 :]),
                "partition block contains mathematically equal duplicate members",
            )
        for prior_block in blocks:
            for item in members:
                _require(
                    not any(_canonical_objects_equal(item, other) for other in prior_block),
                    "partition blocks must be disjoint",
                )
        blocks.append(members)
    blocks.sort(key=deterministic_json)
    return {"type": "partition", "value": blocks}


def _canon_permutation(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "permutation.value must be a mapping")
    _require(set(value.keys()) == {"degree", "images"}, "permutation requires degree and images")
    degree, images = value["degree"], value["images"]
    _require(_is_int(degree) and degree >= 0, "permutation degree must be a nonnegative integer")
    _require(isinstance(images, list) and all(_is_int(x) for x in images), "permutation images must be integer list")
    _require(len(images) == degree, "permutation image vector length must equal degree")
    _require(sorted(images) == list(range(1, degree + 1)), "permutation images must be a bijection of 1..degree")
    return {"type": "permutation", "value": {"degree": degree, "images": list(images)}}


def _canon_permutation_group(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "permutation_group.value must be a mapping")
    _require(set(value.keys()) == {"degree", "generators"}, "permutation_group requires degree and generators")
    degree, generators = value["degree"], value["generators"]
    _require(_is_int(degree) and degree >= 0, "permutation_group degree must be nonnegative integer")
    _require(isinstance(generators, list), "permutation_group generators must be a list")
    canonical_generators = []
    for gen in generators:
        c = canonicalize_object(gen)
        _require(c["type"] == "permutation", "permutation_group generators must be permutations")
        _require(c["value"]["degree"] == degree, "generator degree mismatch")
        canonical_generators.append(c)
    canonical_generators = sorted(canonical_generators, key=deterministic_json)
    # Duplicate generators do not change the generated subgroup; remove them.
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for gen in canonical_generators:
        key = deterministic_json(gen)
        if key not in seen:
            seen.add(key)
            unique.append(gen)
    return {"type": "permutation_group", "value": {"degree": degree, "generators": unique}}


def _sympy_perm(canon_perm: Mapping[str, Any]) -> SymPermutation:
    images = canon_perm["value"]["images"]
    return SymPermutation([x - 1 for x in images], size=len(images))


def _sympy_group(canon_group: Mapping[str, Any]) -> SymPermutationGroup:
    degree = canon_group["value"]["degree"]
    gens = [_sympy_perm(g) for g in canon_group["value"]["generators"]]
    if not gens:
        gens = [SymPermutation(list(range(degree)), size=degree)]
    return SymPermutationGroup(gens)


def _permutation_groups_equal(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    l = _canon_permutation_group(_tag(left)[1])
    r = _canon_permutation_group(_tag(right)[1])
    if l["value"]["degree"] != r["value"]["degree"]:
        return False
    lg = _sympy_group(l)
    rg = _sympy_group(r)
    return bool(lg.equals(rg))


def _canon_matrix(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "matrix.value must be a mapping")
    _require(set(value.keys()) == {"rows", "cols", "entries"}, "matrix requires rows, cols, entries")
    rows, cols, entries = value["rows"], value["cols"], value["entries"]
    _require(_is_int(rows) and rows >= 0 and _is_int(cols) and cols >= 0, "matrix dimensions must be nonnegative integers")
    _require(isinstance(entries, list) and len(entries) == rows, "matrix entries row count mismatch")
    canonical_rows = []
    for row in entries:
        _require(isinstance(row, list) and len(row) == cols, "matrix entries column count mismatch")
        canonical_rows.append([canonicalize_object(x) for x in row])
    return {"type": "matrix", "value": {"rows": rows, "cols": cols, "entries": canonical_rows}}


def _canonical_ring(value: Any) -> str:
    _require(isinstance(value, str) and value.strip(), "coefficient_ring must be a non-empty string")
    return value.strip()


def _canon_polynomial(value: Any, *, force_monic: bool = False) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "polynomial.value must be a mapping")
    _require(set(value.keys()) == {"coefficient_ring", "variable", "terms"}, "polynomial requires coefficient_ring, variable, terms")
    ring, variable, terms = value["coefficient_ring"], value["variable"], value["terms"]
    ring = _canonical_ring(ring)
    _require(isinstance(variable, str) and variable, "polynomial variable must be a non-empty string")
    _require(isinstance(terms, list), "polynomial terms must be a list")
    by_exp: dict[int, dict[str, Any]] = {}
    for term in terms:
        _require(isinstance(term, Mapping) and set(term.keys()) == {"exponent", "coefficient"}, "invalid polynomial term")
        exp = term["exponent"]
        _require(_is_int(exp) and exp >= 0, "polynomial exponents must be nonnegative integers")
        coeff = canonicalize_object(term["coefficient"])
        _require(coeff["type"] in {"integer", "rational", "algebraic_number", "rational_function"}, "unsupported polynomial coefficient type")
        if coeff["type"] == "rational_function":
            _require(ring != "Q", "rational_function polynomial coefficients require a non-Q coefficient-ring descriptor")
        _require(exp not in by_exp, "polynomial contains duplicate exponent")
        if not _is_zero_coefficient(coeff):
            by_exp[exp] = coeff
    ordered = [{"exponent": e, "coefficient": by_exp[e]} for e in sorted(by_exp)]
    result = {"type": "polynomial", "value": {"coefficient_ring": ring, "variable": variable, "terms": ordered}}
    if force_monic and ordered:
        _require(ring == "Q", "monic normalization currently requires coefficient_ring='Q'")
        lead = _fraction_from_obj(ordered[-1]["coefficient"])
        scaled = []
        for term in ordered:
            scaled.append({"exponent": term["exponent"], "coefficient": _obj_from_fraction(_fraction_from_obj(term["coefficient"]) / lead)})
        result["value"]["terms"] = scaled
    return result


def _is_zero_coefficient(coeff: Mapping[str, Any]) -> bool:
    typ = coeff["type"]
    if typ == "integer":
        return coeff["value"] == 0
    if typ == "rational":
        return coeff["value"]["numerator"] == 0
    if typ in {"algebraic_number", "field_element"}:
        return all(_is_zero_coefficient(x) for x in coeff["value"]["coefficients"])
    if typ in {"rational_function", "multivariate_rational_function"}:
        return not coeff["value"]["numerator"]["value"]["terms"]
    return False


def _canon_multivariate_polynomial(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "multivariate_polynomial.value must be a mapping")
    _require(set(value.keys()) == {"coefficient_ring", "variables", "terms"}, "multivariate_polynomial requires coefficient_ring, variables, terms")
    ring = _canonical_ring(value["coefficient_ring"])
    variables = value["variables"]
    _require(isinstance(variables, list) and variables and all(isinstance(v, str) and v for v in variables), "variables must be non-empty strings")
    _require(len(set(variables)) == len(variables), "multivariate polynomial variables must be unique")
    terms = value["terms"]
    _require(isinstance(terms, list), "multivariate polynomial terms must be a list")
    by_exp: dict[tuple[int, ...], dict[str, Any]] = {}
    for term in terms:
        _require(isinstance(term, Mapping) and set(term.keys()) == {"exponents", "coefficient"}, "invalid multivariate polynomial term")
        exps = term["exponents"]
        _require(isinstance(exps, list) and len(exps) == len(variables), "exponent tuple length mismatch")
        _require(all(_is_int(e) and e >= 0 for e in exps), "exponents must be nonnegative integers")
        key = tuple(exps)
        _require(key not in by_exp, "duplicate multivariate monomial")
        coeff = canonicalize_object(term["coefficient"])
        _require(coeff["type"] in {"integer", "rational", "algebraic_number", "field_element"}, "unsupported coefficient type")
        if not _is_zero_coefficient(coeff):
            by_exp[key] = coeff
    ordered = [{"exponents": list(k), "coefficient": by_exp[k]} for k in sorted(by_exp)]
    return {"type": "multivariate_polynomial", "value": {"coefficient_ring": ring, "variables": list(variables), "terms": ordered}}


def _sympy_poly(canon_poly: Mapping[str, Any]) -> Poly:
    v = canon_poly["value"]
    _require(v["coefficient_ring"] == "Q", "exact polynomial reduction currently requires coefficient_ring='Q'")
    x = symbols(v["variable"])
    expr = 0
    for term in v["terms"]:
        coeff = _fraction_from_obj(term["coefficient"])
        expr += SymRational(coeff.numerator, coeff.denominator) * x ** term["exponent"]
    return Poly(expr, x, domain="QQ")


def _poly_from_sympy(poly: Poly, variable: str) -> dict[str, Any]:
    terms = []
    for (exp,), coeff in sorted(poly.terms(), key=lambda x: x[0][0]):
        f = Fraction(int(coeff.p), int(coeff.q))
        if f:
            terms.append({"exponent": exp, "coefficient": _obj_from_fraction(f)})
    return {"type": "polynomial", "value": {"coefficient_ring": "Q", "variable": variable, "terms": terms}}


def _canon_rational_function(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "rational_function.value must be a mapping")
    _require(set(value.keys()) == {"numerator", "denominator"}, "rational_function requires numerator and denominator")
    num = canonicalize_object(value["numerator"])
    den = canonicalize_object(value["denominator"])
    _require(num["type"] == den["type"] == "polynomial", "rational_function numerator and denominator must be polynomials")
    nv, dv = num["value"], den["value"]
    _require(nv["coefficient_ring"] == dv["coefficient_ring"] and nv["variable"] == dv["variable"], "rational function polynomials must have same declared ring and variable")
    _require(dv["terms"], "rational function denominator cannot be zero")

    # The benchmark's initial exact rational-function implementation supports Q[x].
    # For other declared rings, structural canonicalization is still deterministic,
    # but no unsupported algebraic cancellation is claimed.
    if nv["coefficient_ring"] != "Q":
        return {"type": "rational_function", "value": {"numerator": num, "denominator": den}}

    p, q = _sympy_poly(num), _sympy_poly(den)
    gcd = p.gcd(q)
    p = p.exquo(gcd)
    q = q.exquo(gcd)
    lc = q.LC()
    p = p.mul_ground(1 / lc)
    q = q.mul_ground(1 / lc)
    variable = nv["variable"]
    return {"type": "rational_function", "value": {"numerator": _poly_from_sympy(p, variable), "denominator": _poly_from_sympy(q, variable)}}



def _sympy_mpoly(canon_poly: Mapping[str, Any]) -> Poly:
    v = canon_poly["value"]
    _require(v["coefficient_ring"] == "Q", "exact multivariate polynomial reduction currently requires coefficient_ring='Q'")
    xs = symbols(" ".join(v["variables"]))
    if not isinstance(xs, tuple):
        xs = (xs,)
    expr = 0
    for term in v["terms"]:
        coeff = _fraction_from_obj(term["coefficient"])
        monomial = 1
        for x, exp in zip(xs, term["exponents"]):
            monomial *= x ** exp
        expr += SymRational(coeff.numerator, coeff.denominator) * monomial
    return Poly(expr, *xs, domain="QQ")


def _mpoly_from_sympy(poly: Poly, variables: Sequence[str]) -> dict[str, Any]:
    terms = []
    for exps, coeff in sorted(poly.terms(), key=lambda x: x[0]):
        f = Fraction(int(coeff.p), int(coeff.q))
        if f:
            terms.append({"exponents": list(exps), "coefficient": _obj_from_fraction(f)})
    return {
        "type": "multivariate_polynomial",
        "value": {"coefficient_ring": "Q", "variables": list(variables), "terms": terms},
    }


def _canon_multivariate_rational_function(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "multivariate_rational_function.value must be a mapping")
    _require(
        set(value.keys()) == {"numerator", "denominator"},
        "multivariate_rational_function requires numerator and denominator",
    )
    num = canonicalize_object(value["numerator"])
    den = canonicalize_object(value["denominator"])
    _require(
        num["type"] == den["type"] == "multivariate_polynomial",
        "multivariate_rational_function numerator and denominator must be multivariate_polynomial",
    )
    nv, dv = num["value"], den["value"]
    _require(
        nv["coefficient_ring"] == dv["coefficient_ring"] and nv["variables"] == dv["variables"],
        "multivariate rational function polynomials must have same declared ring and variables",
    )
    _require(dv["terms"], "multivariate rational function denominator cannot be zero")
    if nv["coefficient_ring"] != "Q":
        return {"type": "multivariate_rational_function", "value": {"numerator": num, "denominator": den}}
    p, q = _sympy_mpoly(num), _sympy_mpoly(den)
    gcd = p.gcd(q)
    p = p.exquo(gcd)
    q = q.exquo(gcd)
    lc = q.LC()
    p = p.mul_ground(1 / lc)
    q = q.mul_ground(1 / lc)
    variables = nv["variables"]
    return {
        "type": "multivariate_rational_function",
        "value": {"numerator": _mpoly_from_sympy(p, variables), "denominator": _mpoly_from_sympy(q, variables)},
    }


def _canon_base_field(value: Any, *, field_name: str) -> str | dict[str, Any]:
    if isinstance(value, str):
        _require(value == "Q", f"{field_name} string descriptor currently supports only 'Q'")
        return "Q"
    field = canonicalize_object(value)
    _require(field["type"] in {"number_field", "field_presentation"}, f"{field_name} must be 'Q', number_field, or field_presentation")
    return field


def _base_fields_equal(left: Any, right: Any) -> bool:
    if isinstance(left, str) or isinstance(right, str):
        return left == right
    return _canonical_objects_equal(left, right)


def _canon_algebraic_point(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "algebraic_point.value must be a mapping")
    _require(set(value.keys()) == {"coordinates", "projective"}, "algebraic_point requires coordinates and projective")
    coords, projective = value["coordinates"], value["projective"]
    _require(isinstance(projective, bool), "algebraic_point projective must be boolean")
    _require(isinstance(coords, list) and coords, "algebraic_point coordinates must be a non-empty list")
    canonical = [canonicalize_object(x) for x in coords]
    _require(
        all(x["type"] in {"integer", "rational", "algebraic_number"} for x in canonical),
        "algebraic_point coordinates must be exact scalar objects",
    )
    if projective:
        _require(not all(_is_zero_coefficient(x) for x in canonical), "projective point cannot have all-zero coordinates")
    return {"type": "algebraic_point", "value": {"coordinates": canonical, "projective": projective}}


def _canon_algebraic_curve(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "algebraic_curve.value must be a mapping")
    _require(
        set(value.keys()) == {"base_field", "variables", "equations", "projective"},
        "algebraic_curve requires base_field, variables, equations, projective",
    )
    base_field = _canon_base_field(value["base_field"], field_name="algebraic_curve base_field")
    variables = value["variables"]
    _require(isinstance(variables, list) and variables and all(isinstance(x, str) and x for x in variables), "algebraic_curve variables must be non-empty strings")
    _require(len(set(variables)) == len(variables), "algebraic_curve variables must be unique")
    _require(isinstance(value["projective"], bool), "algebraic_curve projective must be boolean")
    equations = value["equations"]
    _require(isinstance(equations, list) and equations, "algebraic_curve equations must be a non-empty list")
    ceqs = []
    for equation in equations:
        eq = canonicalize_object(equation)
        _require(eq["type"] == "multivariate_polynomial", "algebraic_curve equations must be multivariate_polynomial objects")
        _require(eq["value"]["variables"] == variables, "algebraic_curve equation variable order mismatch")
        ceqs.append(eq)
    ceqs.sort(key=deterministic_json)
    return {
        "type": "algebraic_curve",
        "value": {"base_field": base_field, "variables": list(variables), "equations": ceqs, "projective": value["projective"]},
    }


def _canon_rational_map(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "rational_map.value must be a mapping")
    _require(
        set(value.keys()) == {"source_variables", "target_coordinates", "coordinate_functions"},
        "rational_map requires source_variables, target_coordinates, coordinate_functions",
    )
    source = value["source_variables"]
    target = value["target_coordinates"]
    funcs = value["coordinate_functions"]
    _require(isinstance(source, list) and source and all(isinstance(x, str) and x for x in source), "rational_map source_variables must be non-empty strings")
    _require(len(set(source)) == len(source), "rational_map source_variables must be unique")
    _require(isinstance(target, list) and target and all(isinstance(x, str) and x for x in target), "rational_map target_coordinates must be non-empty strings")
    _require(len(set(target)) == len(target), "rational_map target_coordinates must be unique")
    _require(isinstance(funcs, list) and len(funcs) == len(target), "rational_map needs one coordinate function per target coordinate")
    canonical_funcs = []
    allowed = {"polynomial", "multivariate_polynomial", "rational_function", "multivariate_rational_function"}
    for fn in funcs:
        c = canonicalize_object(fn)
        _require(c["type"] in allowed, "unsupported rational_map coordinate function type")
        if c["type"] in {"multivariate_polynomial", "multivariate_rational_function"}:
            inner = c["value"] if c["type"] == "multivariate_polynomial" else c["value"]["numerator"]["value"]
            _require(inner["variables"] == source, "rational_map coordinate function variable order mismatch")
        canonical_funcs.append(c)
    return {
        "type": "rational_map",
        "value": {"source_variables": list(source), "target_coordinates": list(target), "coordinate_functions": canonical_funcs},
    }


def _canon_divisor(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "divisor.value must be a mapping")
    _require(set(value.keys()) == {"terms"}, "divisor requires terms")
    terms = value["terms"]
    _require(isinstance(terms, list), "divisor terms must be a list")
    combined: list[dict[str, Any]] = []
    for term in terms:
        _require(isinstance(term, Mapping) and set(term.keys()) == {"point", "multiplicity"}, "invalid divisor term")
        point = canonicalize_object(term["point"])
        _require(point["type"] == "algebraic_point", "divisor points must be algebraic_point objects")
        multiplicity = term["multiplicity"]
        _require(_is_int(multiplicity) and multiplicity != 0, "divisor multiplicity must be a nonzero integer")
        for prior in combined:
            if _canonical_objects_equal(prior["point"], point):
                prior["multiplicity"] += multiplicity
                break
        else:
            combined.append({"point": point, "multiplicity": multiplicity})
    combined = [term for term in combined if term["multiplicity"] != 0]
    combined.sort(key=lambda term: deterministic_json(term["point"]))
    return {"type": "divisor", "value": {"terms": combined}}


def _canon_field_automorphism(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "field_automorphism.value must be a mapping")
    _require(set(value.keys()) == {"field", "generator_image"}, "field_automorphism requires field and generator_image")
    field = canonicalize_object(value["field"])
    image = canonicalize_object(value["generator_image"])
    _require(field["type"] in {"number_field", "field_presentation"}, "field_automorphism field must be number_field or field_presentation")
    expected_image_type = "algebraic_number" if field["type"] == "number_field" else "field_element"
    _require(image["type"] == expected_image_type, f"field_automorphism generator_image must be {expected_image_type}")
    _require(_canonical_objects_equal(field, image["value"]["field"]), "field_automorphism generator_image must lie in the same fixed field presentation")
    return {"type": "field_automorphism", "value": {"field": field, "generator_image": image}}


def _canon_function_field(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "function_field.value must be a mapping")
    _require(
        set(value.keys()) == {"constant_field", "transcendental", "generators", "relations", "degree"},
        "function_field requires constant_field, transcendental, generators, relations, degree",
    )
    constant_field = _canon_base_field(value["constant_field"], field_name="function_field constant_field")
    t = value["transcendental"]
    generators = value["generators"]
    _require(isinstance(t, str) and t, "function_field transcendental must be a non-empty string")
    _require(isinstance(generators, list) and all(isinstance(x, str) and x for x in generators), "function_field generators must be strings")
    _require(len(set(generators)) == len(generators) and t not in generators, "function_field generator names must be unique")
    degree = value["degree"]
    _require(degree is None or (_is_int(degree) and degree >= 1), "function_field degree must be a positive integer or None")
    variables = [t, *generators]
    relations = value["relations"]
    _require(isinstance(relations, list), "function_field relations must be a list")
    crelations = []
    for relation in relations:
        c = canonicalize_object(relation)
        _require(c["type"] == "multivariate_polynomial", "function_field relations must be multivariate_polynomial objects")
        _require(c["value"]["variables"] == variables, "function_field relation variable order mismatch")
        crelations.append(c)
    crelations.sort(key=deterministic_json)
    return {
        "type": "function_field",
        "value": {
            "constant_field": constant_field,
            "transcendental": t,
            "generators": list(generators),
            "relations": crelations,
            "degree": degree,
        },
    }

def _canon_number_field(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "number_field.value must be a mapping")
    _require(set(value.keys()) == {"defining_polynomial", "generator"}, "number_field requires defining_polynomial and generator")
    generator = value["generator"]
    _require(isinstance(generator, str) and generator, "number_field generator must be a non-empty string")
    raw_poly = value["defining_polynomial"]
    typ, poly_value = _tag(raw_poly)
    _require(typ == "polynomial", "number_field defining_polynomial must be polynomial")
    poly = _canon_polynomial(poly_value, force_monic=True)
    terms = poly["value"]["terms"]
    _require(terms and terms[-1]["exponent"] >= 1, "number_field defining polynomial must be nonconstant")
    _require(_sympy_poly(poly).is_irreducible, "number_field defining polynomial must be irreducible over Q")
    return {"type": "number_field", "value": {"defining_polynomial": poly, "generator": generator}}


def _field_degree(field: Mapping[str, Any]) -> int:
    return field["value"]["defining_polynomial"]["value"]["terms"][-1]["exponent"]


def _canon_field_element(value: Any, *, typ: str, allowed_fields: set[str]) -> dict[str, Any]:
    _require(isinstance(value, Mapping), f"{typ}.value must be a mapping")
    _require(set(value.keys()) == {"field", "coefficients"}, f"{typ} requires field and coefficients")
    field = canonicalize_object(value["field"])
    _require(field["type"] in allowed_fields, f"{typ} field has an unsupported presentation")
    coeffs = value["coefficients"]
    _require(isinstance(coeffs, list), f"{typ} coefficients must be a list")
    degree = _field_degree(field)
    _require(len(coeffs) <= degree, f"{typ} coefficient vector exceeds field degree")
    canonical_coeffs = []
    for coeff in coeffs:
        c = canonicalize_object(coeff)
        _require(c["type"] in {"integer", "rational"}, f"{typ} coefficients must be rational")
        canonical_coeffs.append(c)
    while len(canonical_coeffs) < degree:
        canonical_coeffs.append({"type": "integer", "value": 0})
    return {"type": typ, "value": {"field": field, "coefficients": canonical_coeffs}}


def _canon_algebraic_number(value: Any) -> dict[str, Any]:
    return _canon_field_element(value, typ="algebraic_number", allowed_fields={"number_field"})


def _canon_field_presentation(value: Any) -> dict[str, Any]:
    """Canonical exact field coordinates whose irreducibility is verifier-owned.

    High-degree normal closures in a mathematical certificate are routinely too
    large for the generic object parser to prove irreducible with SymPy.  This
    representation keeps the defining polynomial and coordinates exact while
    requiring the task-specific verifier to establish that it is a field.
    """

    _require(isinstance(value, Mapping), "field_presentation.value must be a mapping")
    _require(set(value.keys()) == {"defining_polynomial", "generator"}, "field_presentation requires defining_polynomial and generator")
    generator = value["generator"]
    _require(isinstance(generator, str) and generator, "field_presentation generator must be a non-empty string")
    typ, poly_value = _tag(value["defining_polynomial"])
    _require(typ == "polynomial", "field_presentation defining_polynomial must be polynomial")
    poly = _canon_polynomial(poly_value, force_monic=True)
    terms = poly["value"]["terms"]
    _require(terms and terms[-1]["exponent"] >= 1, "field_presentation defining polynomial must be nonconstant")
    return {"type": "field_presentation", "value": {"defining_polynomial": poly, "generator": generator}}


def _canon_field_element_presentation(value: Any) -> dict[str, Any]:
    return _canon_field_element(value, typ="field_element", allowed_fields={"field_presentation"})


def _canon_table(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "table.value must be a mapping")
    _require(set(value.keys()) == {"columns", "rows"}, "table requires columns and rows")
    columns, rows = value["columns"], value["rows"]
    _require(isinstance(columns, list) and all(isinstance(c, str) for c in columns), "table columns must be strings")
    _require(len(columns) == len(set(columns)), "table columns must be unique")
    _require(isinstance(rows, list), "table rows must be a list")
    canonical_rows = []
    for row in rows:
        _require(isinstance(row, list) and len(row) == len(columns), "table row width mismatch")
        canonical_rows.append([canonicalize_object(cell) for cell in row])
    return {"type": "table", "value": {"columns": list(columns), "rows": canonical_rows}}


def _canon_structured_json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        if set(value.keys()) == {"type", "value"} and value.get("type") in OBJECT_TYPES:
            return canonicalize_object(value)
        _require(all(isinstance(k, str) for k in value), "structured_json keys must be strings")
        return {k: _canon_structured_json_value(value[k]) for k in sorted(value)}
    if isinstance(value, list):
        return [_canon_structured_json_value(x) for x in value]
    return _canonical_json_scalar(value)


def _canon_opaque_file(value: Any) -> dict[str, Any]:
    _require(isinstance(value, Mapping), "opaque_file.value must be a mapping")
    _require("sha256" in value, "opaque_file requires sha256")
    _require(set(value.keys()).issubset({"sha256", "media_type", "name"}), "opaque_file has unsupported fields")
    digest = value["sha256"]
    _require(isinstance(digest, str) and len(digest) == 64 and all(c in "0123456789abcdefABCDEF" for c in digest), "opaque_file sha256 must be 64 hex characters")
    result: dict[str, Any] = {"sha256": digest.lower()}
    for key in ("media_type", "name"):
        if key in value:
            _require(isinstance(value[key], str), f"opaque_file {key} must be string")
            result[key] = value[key]
    return {"type": "opaque_file", "value": result}


def canonicalize_object(obj: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and return the canonical JSON-compatible representation."""

    typ, value = _tag(obj)
    if typ == "integer":
        return _canon_integer(value)
    if typ == "rational":
        return _canon_rational(value)
    if typ in {"sequence", "tuple"}:
        return _canon_ordered_collection(typ, value)
    if typ == "finite_set":
        return _canon_finite_set(value)
    if typ == "partition":
        return _canon_partition(value)
    if typ == "permutation":
        return _canon_permutation(value)
    if typ == "permutation_group":
        return _canon_permutation_group(value)
    if typ == "matrix":
        return _canon_matrix(value)
    if typ == "polynomial":
        return _canon_polynomial(value)
    if typ == "multivariate_polynomial":
        return _canon_multivariate_polynomial(value)
    if typ == "rational_function":
        return _canon_rational_function(value)
    if typ == "multivariate_rational_function":
        return _canon_multivariate_rational_function(value)
    if typ == "algebraic_point":
        return _canon_algebraic_point(value)
    if typ == "algebraic_curve":
        return _canon_algebraic_curve(value)
    if typ == "rational_map":
        return _canon_rational_map(value)
    if typ == "divisor":
        return _canon_divisor(value)
    if typ == "field_automorphism":
        return _canon_field_automorphism(value)
    if typ == "function_field":
        return _canon_function_field(value)
    if typ == "number_field":
        return _canon_number_field(value)
    if typ == "algebraic_number":
        return _canon_algebraic_number(value)
    if typ == "field_presentation":
        return _canon_field_presentation(value)
    if typ == "field_element":
        return _canon_field_element_presentation(value)
    if typ == "table":
        return _canon_table(value)
    if typ == "structured_json":
        return {"type": "structured_json", "value": _canon_structured_json_value(value)}
    if typ == "opaque_file":
        return _canon_opaque_file(value)
    raise AssertionError(f"unhandled object type: {typ}")


def opaque_file_from_path(path: str | Path, *, media_type: str | None = None, name: str | None = None) -> dict[str, Any]:
    """Create an opaque_file object whose equality is based on SHA-256 bytes."""

    path = Path(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    value: dict[str, Any] = {"sha256": digest}
    if media_type is not None:
        value["media_type"] = media_type
    if name is not None:
        value["name"] = name
    elif path.name:
        value["name"] = path.name
    return canonicalize_object({"type": "opaque_file", "value": value})
