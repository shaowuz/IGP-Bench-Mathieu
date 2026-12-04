"""Frobenius surveys over GF(p) for families and polynomials. Owner: agent A2.

Interface (fixed by the rubric foundation, do not change):

- ``OWNED_FACTS``: the fact ids this module may emit (see ``igpbench/rubric.py``).
- ``make_extractors(spec) -> tuple[FactExtractor, ...]``: extractors receive a
  canonicalized tagged object (``igpbench.objects.canonicalize_object``) and
  return a sequence of ``igpbench.rubric.Fact`` whose ids are in
  ``OWNED_FACTS``.  An extractor must return ``()`` for objects it does not
  apply to, must never raise for a well-formed object, and must report
  ``status="unsupported"`` (not an exception) when a tool is missing or a
  cap is exceeded.  Evidence is a JSON-serialisable mapping naming the
  numbers the decision used.

Mathematics
-----------

Dedekind: for a separable polynomial f in Z[X] of degree n and a prime p not
dividing lc(f)·disc(f), the factorization of f mod p into irreducibles of
degrees d_1 >= d_2 >= ... is the cycle type of a Frobenius element at p acting
on the n roots.  Chebotarev: as p varies these cycle types are distributed
like the class-size-weighted cycle types of the Galois group.  A Galois group
contained in G (in the pinned action of degree n) therefore only shows cycle
types of G, and its cycle-type frequencies converge to those of G when the
group equals G.

Sampling rule (fixed here; ``IGPBENCH_FROBENIUS_PRIMES`` = N, default 200)
-------------------------------------------------------------------------

* Polynomial f over Q (P2, P6): clear denominators; run through the primes
  p = 2, 3, 5, ... in increasing order; a prime is *good* when p does not
  divide lc(f) and f mod p is squarefree (equivalently p does not divide
  lc(f)·disc(f)); the survey uses the first N good primes.  Bad primes are
  skipped.  At most 2N + 100 primes are tried, so a polynomial with an
  exceptional number of bad primes yields fewer samples.
* Family F(T, X) over Q (F3, F4): attempt i (i = 1, 2, 3, ...) pairs the
  i-th prime p_i with the integer parameter t_i = i.  The pair is *usable*
  when F(t_i, X) has X-degree n over Q (the leading coefficient a_n(t_i) is
  nonzero), p_i does not divide the leading coefficient of the
  denominator-cleared specialization, and the specialization mod p_i is
  squarefree.  Unusable pairs are skipped; the survey uses the first N usable
  pairs, with the same cap of 2N + 100 attempts.  Since p_i > i, t_i is a
  nonzero residue mod p_i.
* N6 negative statement: exactly the one prime named in the statement (after
  specializing a family at the named parameter).

Decisions
---------

* F3/P2: verified iff every observed cycle type is a cycle type of G in the
  pinned action; refuted otherwise, with the first offending (prime,
  parameter, cycle type) in evidence; unsupported when no usable prime
  exists, when the degree differs from the action degree, or when the cycle
  types of G are unavailable.
* F4/P6: total variation distance TV = (1/2) sum_lambda |q(lambda) -
  pi(lambda)| between the observed frequencies q and the class-size-weighted
  frequencies pi of G.  Verified iff TV <= 0.15 and at least 30 usable primes
  and every observed type lies in G (a support outside G refutes the
  distributional claim whatever the distance); refuted when the distance is
  too large or the support leaves G; unsupported with fewer than 30 usable
  primes.  Distance and counts are always in evidence.
* N6 ``structured_json{statement:"N6", polynomial|family, prime, parameter?}``:
  verified iff the reduction at ``prime`` is good and its cycle type is not a
  cycle type of G; refuted when it is a cycle type of G; unsupported when the
  reduction is bad, the statement is malformed, or the degree differs from
  the action degree.

Cycle types of G
----------------

``group_cycle_type_counts(spec)`` returns the map cycle type -> number of
elements of G with that type.  For the registered groups the map is pinned
below: computed on 2026-09-17 with Magma V2.26-5 ``Classes(G)`` from the
generators in ``groups.py``, cross-checked for all 15 groups in GAP 4.15.1 on
2026-09-17 (``ConjugacyClasses``, class sizes summed per
``CycleLengths(Representative(c), [1..n])``), and cross-checked against
exhaustive SymPy enumeration of ``groups.sympy_group`` for the 14 groups of
order at most 10200960 (``tests/test_facts_frobenius.py`` repeats the SymPy
cross-check for every group of order at most 604800).  Before a
pinned table is used, 200 deterministic elements of ``sympy_group(spec.name)``
are checked against it, so a table that does not describe the pinned action
is rejected.  Groups without a pinned table are enumerated with SymPy under
the time budget ``IGPBENCH_FROBENIUS_GROUP_SECONDS`` (default 120 s); when
the budget is exceeded the facts report ``unsupported``.
"""

from __future__ import annotations

import math
import os
import random
import time
from collections import Counter
from fractions import Fraction
from typing import Any, Mapping, Sequence

from sympy import Poly, isprime, nextprime, symbols
from sympy.polys.domains import ZZ
from sympy.polys.galoistools import gf_degree, gf_factor_sqf, gf_sqf_p

from igpbench.objects import canonicalize_object
from igpbench.rubric import Fact, FactExtractor, REFUTED, UNSUPPORTED, VERIFIED

from .groups import GroupSpec, sympy_group
from .verifier import _cycle_type

OWNED_FACTS: tuple[str, ...] = ("F3", "F4", "P2", "P6", "N6",)

DEFAULT_PRIMES = 200
MIN_PRIMES_FOR_DISTANCE = 30
MAX_TV_DISTANCE = 0.15
DEFAULT_GROUP_SECONDS = 120.0
PINNED_TABLE_SPOT_CHECKS = 200
ENV_PRIMES = "IGPBENCH_FROBENIUS_PRIMES"
ENV_GROUP_SECONDS = "IGPBENCH_FROBENIUS_GROUP_SECONDS"

CycleType = tuple[int, ...]

# cycle type -> number of elements of G with that type, in the pinned action.
# Notation "a^k b^l" lists cycle lengths in decreasing order with multiplicities.
_PINNED_CYCLE_TYPE_COUNTS: dict[str, tuple[tuple[str, int], ...]] = {
    "M11": (
        ("11", 1440), ("8 2 1", 1980), ("6 3 2", 1320), ("5^2 1", 1584), ("4^2 1^3", 990),
        ("3^3 1^2", 440), ("2^4 1^3", 165), ("1^11", 1),
    ),
    "M12": (
        ("11 1", 17280), ("10 2", 9504), ("8 4", 11880), ("8 2 1^2", 11880), ("6^2", 7920),
        ("6 3 2 1", 15840), ("5^2 1^2", 9504), ("4^2 2^2", 2970), ("4^2 1^4", 2970), ("3^4", 2640),
        ("3^3 1^3", 1760), ("2^6", 396), ("2^4 1^4", 495), ("1^12", 1),
    ),
    "M22": (
        ("11^2", 80640), ("8^2 4 2", 55440), ("7^3 1", 126720), ("6^2 3^2 2^2", 36960),
        ("5^4 1^2", 88704), ("4^4 2^2 1^2", 41580), ("3^6 1^4", 12320), ("2^8 1^6", 1155), ("1^22", 1),
    ),
    "M23": (
        ("23", 887040), ("15 5 3", 1360128), ("14 7 2", 1457280), ("11^2 1", 1854720),
        ("8^2 4 2 1", 1275120), ("7^3 1^2", 1457280), ("6^2 3^2 2^2 1", 850080), ("5^4 1^3", 680064),
        ("4^4 2^2 1^3", 318780), ("3^6 1^5", 56672), ("2^8 1^7", 3795), ("1^23", 1),
    ),
    "M24": (
        ("23 1", 21288960), ("21 3", 23316480), ("15 5 3 1", 32643072), ("14 7 2 1", 34974720),
        ("12^2", 20401920), ("12 6 4 2", 20401920), ("11^2 1^2", 22256640), ("10^2 2^2", 12241152),
        ("8^2 4 2 1^2", 15301440), ("7^3 1^3", 11658240), ("6^4", 10200960), ("6^2 3^2 2^2 1^2", 10200960),
        ("5^4 1^4", 4080384), ("4^6", 2550240), ("4^4 2^4", 637560), ("4^4 2^2 1^4", 1912680),
        ("3^8", 485760), ("3^6 1^6", 226688), ("2^12", 31878), ("2^8 1^8", 11385), ("1^24", 1),
    ),
    "J2": (
        ("15^6 5^2", 80640), ("12^6 6^2 4^2 3^2 1^2", 50400), ("10^10", 60480), ("10^8 5^4", 120960),
        ("8^10 4^3 2^3 1^2", 75600), ("7^14 1^2", 86400), ("6^16 2^2", 50400), ("6^12 3^6 2^4 1^2", 25200),
        ("5^20", 28224), ("4^20 2^6 1^8", 6300), ("3^32 1^4", 16800), ("3^30 1^10", 560), ("2^50", 2520),
        ("2^40 1^20", 315), ("1^100", 1),
    ),
    "PSL2(5)": (("5", 24), ("3 1^2", 20), ("2^2 1", 15), ("1^5", 1)),
    "PSL2(7)": (("7", 48), ("4 2 1", 42), ("3^2 1", 56), ("2^2 1^3", 21), ("1^7", 1)),
    "PSL2(11)": (("11", 120), ("6 3 2", 110), ("5^2 1", 264), ("3^3 1^2", 110), ("2^4 1^3", 55), ("1^11", 1)),
    "PSL2(13)": (("13 1", 168), ("7^2", 468), ("6^2 1^2", 182), ("3^4 1^2", 182), ("2^6 1^2", 91), ("1^14", 1)),
    "PSL2(17)": (
        ("17 1", 288), ("9^2", 816), ("8^2 1^2", 612), ("4^4 1^2", 306), ("3^6", 272), ("2^8 1^2", 153), ("1^18", 1),
    ),
    "PSL2(19)": (
        ("19 1", 360), ("10^2", 684), ("9^2 1^2", 1140), ("5^4", 684), ("3^6 1^2", 380), ("2^10", 171), ("1^20", 1),
    ),
    "PSL2(23)": (
        ("23 1", 528), ("12^2", 1012), ("11^2 1^2", 2760), ("6^4", 506), ("4^6", 506), ("3^8", 506),
        ("2^12", 253), ("1^24", 1),
    ),
    "PSL2(29)": (
        ("29 1", 840), ("15^2", 3248), ("14^2 1^2", 2610), ("7^4 1^2", 2610), ("5^6", 1624), ("3^10", 812),
        ("2^14 1^2", 435), ("1^30", 1),
    ),
    "PSL2(31)": (
        ("31 1", 960), ("16^2", 3720), ("15^2 1^2", 3968), ("8^4", 1860), ("5^6 1^2", 1984), ("4^8", 930),
        ("3^10 1^2", 992), ("2^16", 465), ("1^32", 1),
    ),
}

# spec name -> (counts or None, message) ; a failed enumeration is cached too.
_GROUP_CACHE: dict[str, tuple[dict[CycleType, int] | None, str]] = {}


# --------------------------------------------------------------------------
# cycle-type notation and environment
# --------------------------------------------------------------------------

def cycle_type_label(cycle_type: Sequence[int]) -> str:
    """``(7, 7, 7, 1, 1)`` -> ``"7^3 1^2"``."""

    parts: list[str] = []
    for length, count in sorted(Counter(cycle_type).items(), reverse=True):
        parts.append(f"{length}^{count}" if count > 1 else str(length))
    return " ".join(parts)


def parse_cycle_type(label: str) -> CycleType:
    lengths: list[int] = []
    for part in label.split():
        base, _, exponent = part.partition("^")
        lengths.extend([int(base)] * (int(exponent) if exponent else 1))
    return tuple(sorted(lengths, reverse=True))


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 1 else default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def prime_count() -> int:
    return _env_int(ENV_PRIMES, DEFAULT_PRIMES)


# --------------------------------------------------------------------------
# cycle types of G
# --------------------------------------------------------------------------

def enumerate_cycle_type_counts(spec: GroupSpec, budget_seconds: float) -> tuple[dict[CycleType, int] | None, str]:
    """Exhaustive enumeration of ``sympy_group(spec.name)`` under a wall-clock budget."""

    group = sympy_group(spec.name)
    start = time.monotonic()
    counts: Counter[CycleType] = Counter()
    seen = 0
    for element in group.generate(method="coset"):
        counts[_cycle_type(tuple(i + 1 for i in element.array_form))] += 1
        seen += 1
        if seen % 4096 == 0 and time.monotonic() - start > budget_seconds:
            return None, (
                f"enumerating the {spec.order} elements of {spec.name} exceeded the budget of "
                f"{budget_seconds:g} s after {seen} elements; set {ENV_GROUP_SECONDS} to raise it"
            )
    if seen != spec.order:
        return None, f"{spec.name}: enumerated {seen} elements, expected {spec.order}"
    return dict(counts), f"enumerated {seen} elements in {time.monotonic() - start:.1f} s"


def _pinned_counts(spec: GroupSpec) -> tuple[dict[CycleType, int] | None, str]:
    rows = _PINNED_CYCLE_TYPE_COUNTS.get(spec.name) or spec.cycle_type_table
    if rows is None:
        return None, "no pinned table"
    counts: dict[CycleType, int] = {}
    for label, count in rows:
        cycle_type = parse_cycle_type(label)
        if sum(cycle_type) != spec.degree or cycle_type in counts:
            return None, f"{spec.name}: pinned cycle-type table is inconsistent with the action degree"
        counts[cycle_type] = count
    if sum(counts.values()) != spec.order:
        return None, f"{spec.name}: pinned cycle-type table does not sum to the group order"
    group = sympy_group(spec.name)
    rng = random.Random(20260917)
    for _ in range(PINNED_TABLE_SPOT_CHECKS):
        element = group.coset_unrank(rng.randrange(spec.order))
        cycle_type = _cycle_type(tuple(i + 1 for i in element.array_form))
        if cycle_type not in counts:
            return None, f"{spec.name}: pinned cycle-type table does not describe the pinned action"
    if spec.name in _PINNED_CYCLE_TYPE_COUNTS:
        return counts, "pinned table (Magma V2.26-5 Classes; cross-checked with GAP 4.15.1 and SymPy)"
    return counts, "registry table (GAP ConjugacyClasses recorded by igpbench add-group)"


def group_cycle_type_counts(spec: GroupSpec) -> tuple[dict[CycleType, int] | None, str]:
    """cycle type -> element count in G, or ``(None, reason)``; cached per spec name."""

    cached = _GROUP_CACHE.get(spec.name)
    if cached is not None:
        return cached
    try:
        counts, message = _pinned_counts(spec)
        if counts is None:
            counts, message = enumerate_cycle_type_counts(spec, _env_float(ENV_GROUP_SECONDS, DEFAULT_GROUP_SECONDS))
    except Exception as exc:  # a corrupted action must not abort the rubric
        counts, message = None, f"{spec.name}: cycle types unavailable: {type(exc).__name__}: {exc}"
    result = (counts, message)
    _GROUP_CACHE[spec.name] = result  # a failure is cached too: a budget overrun would only repeat
    return result


def total_variation(observed: Mapping[CycleType, int], group_counts: Mapping[CycleType, int], order: int) -> float:
    n = sum(observed.values())
    if n == 0:
        return 1.0
    keys = set(observed) | set(group_counts)
    return 0.5 * sum(abs(Fraction(observed.get(k, 0), n) - Fraction(group_counts.get(k, 0), order)) for k in keys)


# --------------------------------------------------------------------------
# reduction mod p
# --------------------------------------------------------------------------

def _integral_coefficients(coefficients: Sequence[Fraction]) -> list[int]:
    """Clear denominators of a high-to-low coefficient list; strip leading zeros."""

    denominator = 1
    for c in coefficients:
        denominator = math.lcm(denominator, c.denominator)
    integral = [int(c * denominator) for c in coefficients]
    while integral and integral[0] == 0:
        integral.pop(0)
    return integral


def frobenius_cycle_type(coefficients: Sequence[int], prime: int) -> CycleType | None:
    """Cycle type of Frobenius at ``prime`` for the integral polynomial with the
    given high-to-low coefficients, or ``None`` when the reduction is bad
    (``prime`` divides the leading coefficient, or f mod p is not squarefree)."""

    if not coefficients or coefficients[0] % prime == 0:
        return None
    reduced = [c % prime for c in coefficients]
    if not gf_sqf_p(reduced, prime, ZZ):
        return None
    _lc, factors = gf_factor_sqf(reduced, prime, ZZ)
    degrees = sorted((gf_degree(factor) for factor in factors), reverse=True)
    if sum(degrees) != len(coefficients) - 1:
        return None
    return tuple(degrees)


def _q_poly_coefficients(canon: Mapping[str, Any]) -> list[Fraction]:
    """High-to-low rational coefficients of a canonical univariate ``polynomial`` over Q."""

    value = canon["value"]
    degree = max((term["exponent"] for term in value["terms"]), default=-1)
    coefficients = [Fraction(0)] * (degree + 1)
    for term in value["terms"]:
        coefficients[degree - term["exponent"]] += _fraction(term["coefficient"])
    while coefficients and coefficients[0] == 0:
        coefficients.pop(0)
    return coefficients


def _fraction(obj: Any) -> Fraction:
    """Tagged integer/rational (canonical form), or a plain JSON integer, as a Fraction."""

    if isinstance(obj, bool):
        raise ValueError("boolean is not a number")
    if isinstance(obj, int):
        return Fraction(obj)
    if isinstance(obj, Mapping):
        canon = canonicalize_object(obj)
        if canon["type"] == "integer":
            return Fraction(canon["value"])
        if canon["type"] == "rational":
            return Fraction(canon["value"]["numerator"], canon["value"]["denominator"])
    raise ValueError("expected an integer or rational")


class _Family:
    """F(T, X) over Q as a map X-exponent -> {T-exponent: coefficient}."""

    def __init__(self, canon: Mapping[str, Any], variables: Sequence[str] = ("T", "X")) -> None:
        value = canon["value"]
        if value["coefficient_ring"] != "Q" or list(value["variables"]) != list(variables):
            raise ValueError(f"F must be over Q with variables exactly {list(variables)}")
        self.columns: dict[int, dict[int, Fraction]] = {}
        for term in value["terms"]:
            tdeg, xdeg = term["exponents"]
            column = self.columns.setdefault(xdeg, {})
            column[tdeg] = column.get(tdeg, Fraction(0)) + _fraction(term["coefficient"])
        self.degree = max((xdeg for xdeg, column in self.columns.items() if any(column.values())), default=-1)

    def specialize(self, t: Fraction) -> list[int]:
        """Integral high-to-low coefficients of F(t, X); shorter than degree + 1 when the degree drops."""

        coefficients = [Fraction(0)] * (self.degree + 1)
        for xdeg, column in self.columns.items():
            coefficients[self.degree - xdeg] = sum((c * t**tdeg for tdeg, c in column.items()), Fraction(0))
        return _integral_coefficients(coefficients)


# --------------------------------------------------------------------------
# surveys
# --------------------------------------------------------------------------

def _survey(next_coefficients, count: int) -> dict[str, Any]:
    """Run the prime survey.

    ``next_coefficients(attempt)`` returns the integral coefficients of the
    polynomial for attempt number ``attempt`` (1-based), or ``None`` when that
    attempt has no polynomial (family degree drop), together with the
    parameter used (``None`` for a bare polynomial).
    """

    samples: list[dict[str, Any]] = []
    observed: Counter[CycleType] = Counter()
    skipped = 0
    prime = 1
    attempts = 0
    cap = 2 * count + 100
    while len(samples) < count and attempts < cap:
        attempts += 1
        prime = int(nextprime(prime))
        coefficients, parameter = next_coefficients(attempt=attempts)
        cycle_type = frobenius_cycle_type(coefficients, prime) if coefficients else None
        if cycle_type is None:
            skipped += 1
            continue
        observed[cycle_type] += 1
        sample: dict[str, Any] = {"prime": prime, "cycle_type": cycle_type_label(cycle_type)}
        if parameter is not None:
            sample["parameter"] = str(parameter)
        samples.append(sample)
    return {"samples": samples, "observed": observed, "skipped": skipped, "attempts": attempts, "requested": count}


def _survey_facts(spec: GroupSpec, survey: Mapping[str, Any], membership_id: str, distance_id: str, extra: Mapping[str, Any]) -> list[Fact]:
    samples: list[dict[str, Any]] = survey["samples"]
    observed: Counter[CycleType] = survey["observed"]
    usable = len(samples)
    evidence: dict[str, Any] = {
        **extra,
        "action_degree": spec.degree,
        "primes_requested": survey["requested"],
        "primes_usable": usable,
        "primes_skipped": survey["skipped"],
        "observed_cycle_types": {cycle_type_label(k): v for k, v in sorted(observed.items(), reverse=True)},
        "samples": samples,
    }
    group_counts, group_message = group_cycle_type_counts(spec)
    if usable == 0:
        message = "no usable prime: every attempt had bad reduction (degree drop, prime dividing the leading coefficient, or a non-squarefree reduction)"
        return [Fact(membership_id, UNSUPPORTED, evidence, message), Fact(distance_id, UNSUPPORTED, evidence, message)]
    if group_counts is None:
        return [Fact(membership_id, UNSUPPORTED, evidence, group_message), Fact(distance_id, UNSUPPORTED, evidence, group_message)]
    evidence["group_cycle_type_count"] = len(group_counts)
    offending = next((s for s in samples if parse_cycle_type(s["cycle_type"]) not in group_counts), None)
    facts: list[Fact] = []
    if offending is None:
        facts.append(Fact(membership_id, VERIFIED, evidence, f"all {usable} observed Frobenius cycle types occur in {spec.name}"))
    else:
        facts.append(Fact(membership_id, REFUTED, {**evidence, "offending": offending},
                          f"cycle type {offending['cycle_type']} at p = {offending['prime']} is not a cycle type of {spec.name}"))
    distance = total_variation(observed, group_counts, spec.order)
    distance_evidence = {
        **evidence,
        "total_variation_distance": round(distance, 6),
        "distance_threshold": MAX_TV_DISTANCE,
        "min_primes": MIN_PRIMES_FOR_DISTANCE,
        "group_frequencies": {cycle_type_label(k): round(v / spec.order, 6) for k, v in sorted(group_counts.items(), reverse=True)},
    }
    if usable < MIN_PRIMES_FOR_DISTANCE:
        facts.append(Fact(distance_id, UNSUPPORTED, distance_evidence,
                          f"only {usable} usable primes; the distance test needs {MIN_PRIMES_FOR_DISTANCE}"))
    elif offending is not None:
        facts.append(Fact(distance_id, REFUTED, {**distance_evidence, "offending": offending},
                          f"observed support leaves {spec.name}: {offending['cycle_type']} at p = {offending['prime']}"))
    elif distance <= MAX_TV_DISTANCE:
        facts.append(Fact(distance_id, VERIFIED, distance_evidence,
                          f"total variation distance {distance:.4f} <= {MAX_TV_DISTANCE} over {usable} primes"))
    else:
        facts.append(Fact(distance_id, REFUTED, distance_evidence,
                          f"total variation distance {distance:.4f} > {MAX_TV_DISTANCE} over {usable} primes"))
    return facts


def _degree_mismatch(fact_ids: Sequence[str], spec: GroupSpec, degree: int, extra: Mapping[str, Any]) -> list[Fact]:
    message = f"degree {degree} differs from the action degree {spec.degree}; cycle types are compared only in the pinned action"
    evidence = {**extra, "degree": degree, "action_degree": spec.degree}
    return [Fact(fact_id, UNSUPPORTED, evidence, message) for fact_id in fact_ids]


# --------------------------------------------------------------------------
# extractors
# --------------------------------------------------------------------------

def _polynomial_facts(spec: GroupSpec, canon: Mapping[str, Any]) -> Sequence[Fact]:
    value = canon["value"]
    if value.get("coefficient_ring") != "Q" or value.get("variable") != "X":
        return ()
    coefficients = _q_poly_coefficients(canon)
    degree = len(coefficients) - 1
    if degree < 1:
        return ()
    extra = {"object": "polynomial", "degree": degree}
    if degree != spec.degree:
        return _degree_mismatch(("P2", "P6"), spec, degree, extra)
    integral = _integral_coefficients(coefficients)
    X = symbols("X")
    if not Poly(integral, X, domain="ZZ").is_sqf:
        message = "polynomial is not squarefree over Q; no prime has good reduction"
        evidence = {**extra, "squarefree": False}
        return [Fact("P2", UNSUPPORTED, evidence, message), Fact("P6", UNSUPPORTED, evidence, message)]
    survey = _survey(lambda attempt: (integral, None), prime_count())
    return _survey_facts(spec, survey, "P2", "P6", extra)


def _family_object(canon: Mapping[str, Any]) -> tuple[_Family | None, str | None]:
    """The family F(T, X) inside a canonical object.

    Accepts a bare ``multivariate_polynomial``, the checkpoint-3/4 bundle
    ``structured_json{family, branch_cycles}``, and (bare or inside the
    bundle) a ``function_field`` over the constant field Q presented by one
    generator and one relation, which is the same datum.  Returns
    ``(None, reason)`` for a family that cannot be surveyed and
    ``(None, None)`` for objects the family facts do not apply to.
    """

    family = canon
    if canon["type"] == "structured_json":
        if not isinstance(canon["value"], Mapping) or set(canon["value"]) != {"family", "branch_cycles"}:
            return None, None
        family = canon["value"]["family"]
        if not isinstance(family, Mapping) or "type" not in family:
            return None, "family is not a tagged object"
    try:
        if family["type"] == "multivariate_polynomial":
            return _Family(family), None
        if family["type"] == "function_field":
            value = family["value"]
            if value["constant_field"] != "Q":
                return None, "function_field over a constant field other than Q is not surveyed"
            if len(value["generators"]) != 1 or len(value["relations"]) != 1:
                return None, "function_field must be presented by one generator and one relation to be surveyed"
            return _Family(value["relations"][0], (value["transcendental"], value["generators"][0])), None
    except (ValueError, TypeError, KeyError) as exc:
        return None, f"family not surveyed: {exc}"
    if canon["type"] == "structured_json":
        return None, f"family of type {family['type']!r} is not surveyed; only F(T,X) presentations are"
    return None, None


def _family_facts(spec: GroupSpec, canon: Mapping[str, Any]) -> Sequence[Fact]:
    family, reason = _family_object(canon)
    if family is None:
        if reason is None:
            return ()
        return [Fact("F3", UNSUPPORTED, {"object": "family"}, reason), Fact("F4", UNSUPPORTED, {"object": "family"}, reason)]
    extra = {"object": "family", "degree": family.degree, "parameter_rule": "attempt i uses the i-th prime and T = i"}
    if family.degree < 1:
        return ()
    if family.degree != spec.degree:
        return _degree_mismatch(("F3", "F4"), spec, family.degree, extra)

    def next_coefficients(attempt: int):
        t = Fraction(attempt)
        coefficients = family.specialize(t)
        if len(coefficients) != family.degree + 1:
            return None, t  # degree drop: a_n(t) = 0
        return coefficients, t

    survey = _survey(next_coefficients, prime_count())
    return _survey_facts(spec, survey, "F3", "F4", extra)


def _negative_facts(spec: GroupSpec, canon: Mapping[str, Any]) -> Sequence[Fact]:
    if canon["type"] != "structured_json" or not isinstance(canon["value"], Mapping):
        return ()
    data = canon["value"]
    if data.get("statement") != "N6":
        return ()

    def unsupported(message: str, **evidence: Any) -> Sequence[Fact]:
        return [Fact("N6", UNSUPPORTED, {"statement": "N6", **evidence}, message)]

    has_poly, has_family = "polynomial" in data, "family" in data
    if has_poly == has_family:
        return unsupported("an N6 statement names exactly one of polynomial or family")
    if "prime" not in data:
        return unsupported("an N6 statement names a prime")
    try:
        prime_value = _fraction(data["prime"])
    except (ValueError, TypeError) as exc:
        return unsupported(f"prime is not an integer: {exc}")
    if prime_value.denominator != 1 or not isprime(int(prime_value)):
        return unsupported(f"{prime_value} is not a rational prime")
    prime = int(prime_value)
    evidence: dict[str, Any] = {"statement": "N6", "prime": prime, "action_degree": spec.degree}
    try:
        if has_poly:
            poly = canonicalize_object(data["polynomial"])
            if poly["type"] != "polynomial" or poly["value"]["coefficient_ring"] != "Q" or poly["value"]["variable"] != "X":
                return unsupported("polynomial must be a tagged polynomial over Q in X", **evidence)
            coefficients = _integral_coefficients(_q_poly_coefficients(poly))
            degree = len(coefficients) - 1
            evidence["object"] = "polynomial"
        else:
            family, reason = _family_object(canonicalize_object(data["family"]))
            if family is None:
                return unsupported(reason or "family must be a tagged multivariate_polynomial F(T,X)", **evidence)
            if "parameter" not in data:
                return unsupported("an N6 statement about a family names the parameter T = t", **evidence)
            t = _fraction(data["parameter"])
            coefficients = family.specialize(t)
            degree = family.degree
            evidence.update({"object": "family", "parameter": str(t)})
            if len(coefficients) != degree + 1:
                return unsupported(f"the specialization at T = {t} has X-degree below {degree}", **evidence)
    except (ValueError, TypeError, KeyError) as exc:
        return unsupported(f"malformed N6 statement: {exc}", **evidence)
    evidence["degree"] = degree
    if degree < 1:
        return unsupported("polynomial must have positive degree", **evidence)
    if degree != spec.degree:
        return unsupported(f"degree {degree} differs from the action degree {spec.degree}", **evidence)
    cycle_type = frobenius_cycle_type(coefficients, prime)
    if cycle_type is None:
        return unsupported(f"bad reduction at p = {prime}: the prime divides the leading coefficient or the reduction is not squarefree", **evidence)
    evidence["cycle_type"] = cycle_type_label(cycle_type)
    group_counts, group_message = group_cycle_type_counts(spec)
    if group_counts is None:
        return unsupported(group_message, **evidence)
    if cycle_type in group_counts:
        return [Fact("N6", REFUTED, evidence, f"cycle type {evidence['cycle_type']} at p = {prime} is a cycle type of {spec.name}")]
    return [Fact("N6", VERIFIED, evidence, f"cycle type {evidence['cycle_type']} at p = {prime} is not a cycle type of {spec.name}")]


def make_extractors(spec: GroupSpec) -> tuple[FactExtractor, ...]:
    """Three extractors: univariate polynomials (P2, P6), families (F3, F4), N6 statements."""

    def polynomial_frobenius_facts(obj: Mapping[str, Any]) -> Sequence[Fact]:
        canon = canonicalize_object(obj)
        if canon["type"] != "polynomial":
            return ()
        return _polynomial_facts(spec, canon)

    def family_frobenius_facts(obj: Mapping[str, Any]) -> Sequence[Fact]:
        canon = canonicalize_object(obj)
        if canon["type"] not in ("multivariate_polynomial", "function_field", "structured_json"):
            return ()
        return _family_facts(spec, canon)

    def negative_frobenius_facts(obj: Mapping[str, Any]) -> Sequence[Fact]:
        canon = canonicalize_object(obj)
        return _negative_facts(spec, canon)

    return (polynomial_frobenius_facts, family_frobenius_facts, negative_frobenius_facts)


__all__ = [
    "OWNED_FACTS", "cycle_type_label", "enumerate_cycle_type_counts", "frobenius_cycle_type",
    "group_cycle_type_counts", "make_extractors", "parse_cycle_type", "prime_count", "total_variation",
]
