"""Discriminant, sign and cycle-type facts (pure SymPy). Owner: agent A1.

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

Facts and the objects they read
-------------------------------

T3, T5 read a bare ``tuple`` of degree-``n`` permutations or
``structured_json{permutations, class_labels?}`` (``n = spec.degree``).

- T3: every cycle type of the tuple occurs in G.  Three routes, in order:
  (a) every entry lies in the pinned action; (b) the entries generate a
  primitive group of the registered degree and order, which is
  Sym(n)-conjugate to G (the uniqueness argument of
  ``verifier._tuple_facts``); (c) comparison with the cycle types of G,
  computed once per group and cached: by exhaustive enumeration when
  ``|G| <= ENUMERATION_CAP`` (then a missing type is ``refuted``), else from
  ``SAMPLE_COUNT`` uniform random elements (a found type is a witness, a
  missing type is ``unsupported``).
- T5: every entry is an even permutation (sign from the cycle type).

F1, F2 read a bare ``multivariate_polynomial`` F(T, X) over Q or
``structured_json{family, branch_cycles}``; F2 needs ``branch_cycles``.

- F1: disc_X F, a polynomial in Q[T], is a square in Q(T): its rational
  content is a square in Q and every irreducible factor has even exponent.
- F2: branch-point count and Galois-conjugacy pattern.  The candidate branch
  locus is the zero set of D(T) = disc_X F (formal degree-n discriminant, so
  places where the leading coefficient vanishes are included exactly when
  the fibre is degenerate) together with T = infinity.

  Rule for infinity: with d = deg_T F, the model at S = 1/T is
  G(S, X) = S^d F(1/S, X) and, since the degree-n discriminant is
  homogeneous of degree 2n - 2 in the coefficients,
  disc_X G = S^{d(2n-2)} D(1/S).  Hence S = 0 is a zero of disc_X G, i.e.
  infinity is a candidate branch point, iff deg_T D < (2n - 2) d.

  The candidate set contains the branch locus (a degenerate fibre may still
  be unramified, e.g. the fibre over infinity of X^5 - T^5 + 1), so fewer
  candidates than non-identity entries of ``branch_cycles`` is ``refuted``,
  more is ``unsupported``, and an equal count means every candidate is a
  branch point.  Galois conjugation maps the branch cycle at a point a
  to a kappa-power (g -> g^k, gcd(k, ord g) = 1) of the branch cycle at
  sigma(a) (branch cycle lemma), so the deg(p) roots of one irreducible
  factor p of D carry cycle types in one kappa-orbit of cycle types; the
  kappa-orbit of a cycle type is the type itself (a cycle of length l with
  gcd(k, l) = 1 stays one l-cycle under g -> g^k), so conjugate points carry
  equal cycle types.  The extractor searches for an assignment of the
  tuple's cycle types to the factors (deg(p) copies of one type per factor,
  one type for infinity) that uses every entry once.  When the fibre over a
  root of p can be computed cheaply (rational point, or algebraic point of
  degree <= FIBRE_FIELD_DEGREE_CAP through ``QQ.algebraic_field``), the
  assigned type must also refine the root-multiplicity pattern of that
  fibre (Hensel: the ramification indices over one root of the fibre sum to
  its multiplicity; a root at infinity counts with multiplicity
  n - deg fibre).  The evidence records every number used.

P1 reads a univariate ``polynomial`` over Q in X of degree >= 2: its
discriminant is a rational square.

N2 reads ``structured_json{statement: "N2", permutations | cycle_types}``:
the Riemann-Hurwitz genus 1 - n + (1/2) sum (n - #cycles) is negative or
non-integral (``verified``), or a nonnegative integer (``refuted``).
"""

from __future__ import annotations

import hashlib
import random
from fractions import Fraction
from functools import lru_cache
from math import gcd, lcm
from typing import Any, Mapping, Sequence

from sympy import CRootOf, Poly, QQ, Rational as SymRational, factor_list, symbols
from sympy.combinatorics.perm_groups import PermutationGroup as SymPermutationGroup

from igpbench.rubric import NOT_APPLICABLE, REFUTED, UNSUPPORTED, VERIFIED, Fact, FactExtractor
from tasks.common_verifier import WitnessError, fraction, q_polynomial, qt_polynomial, rational_square

from .groups import GroupSpec, group_spec, sympy_group, sympy_permutation
from .recognition import parity_applicability
from .verifier import _cycle_type, _split_tuple_submission

OWNED_FACTS: tuple[str, ...] = ("T3", "T5", "F1", "F2", "P1", "N2",)

Perm = tuple[int, ...]
CycleType = tuple[int, ...]

# T3: groups of order at most this are enumerated completely; larger groups
# are sampled uniformly (SymPy ``coset_unrank`` on a seeded rank).
ENUMERATION_CAP = 1_000_000
SAMPLE_COUNT = 100_000
SAMPLE_SEED = 0xA1
# F2: fibre patterns over an algebraic branch point are computed only when
# the point's degree over Q is at most this.
FIBRE_FIELD_DEGREE_CAP = 12
# F2: refinement search step cap; beyond it the pattern is treated as unknown.
REFINEMENT_STEP_CAP = 200_000

_T, _X = symbols("T X")
_PARSE_ERRORS = (WitnessError, TypeError, ValueError, KeyError, AttributeError)


# --------------------------------------------------------------------------
# tuples: T3, T5
# --------------------------------------------------------------------------

def _tuple_entries(obj: Mapping[str, Any], spec: GroupSpec) -> tuple[Perm, ...] | None:
    """Permutations of a tuple object or a ``{permutations, class_labels?}`` wrapper, else ``None``."""

    kind = obj.get("type")
    if kind == "structured_json":
        value = obj.get("value")
        if not isinstance(value, Mapping) or not {"permutations"} <= set(value) <= {"permutations", "class_labels"}:
            return None
    elif kind != "tuple":
        return None
    try:
        perms, _labels = _split_tuple_submission(obj, spec)
    except _PARSE_ERRORS:
        return None
    return perms or None


def _sign(perm: Perm) -> int:
    return -1 if (len(perm) - len(_cycle_type(perm))) % 2 else 1


@lru_cache(maxsize=None)
def group_cycle_types(name: str) -> tuple[frozenset[CycleType], str, int]:
    """``(types, method, count)`` for the pinned action of ``name``.

    ``method`` is ``"enumeration"`` (all ``count = |G|`` elements visited, so
    ``types`` is complete) or ``"sampling"`` (``count`` uniform elements, so
    ``types`` is a subset).
    """

    spec = group_spec(name)
    group = sympy_group(spec.name)
    types: set[CycleType] = set()
    if spec.order <= ENUMERATION_CAP:
        for element in group.generate(af=True):
            types.add(_cycle_type(tuple(i + 1 for i in element)))
        return frozenset(types), "enumeration", spec.order
    rng = random.Random(SAMPLE_SEED)
    for _ in range(SAMPLE_COUNT):
        element = group.coset_unrank(rng.randrange(spec.order), af=True)
        types.add(_cycle_type(tuple(i + 1 for i in element)))
    return frozenset(types), "sampling", SAMPLE_COUNT


def _t3(perms: Sequence[Perm], spec: GroupSpec) -> Fact:
    types = sorted({_cycle_type(perm) for perm in perms}, reverse=True)
    evidence: dict[str, Any] = {"group": spec.name, "degree": spec.degree, "cycle_types": [list(ct) for ct in types]}
    group = sympy_group(spec.name)
    sym_perms = [sympy_permutation(perm, spec.degree) for perm in perms]
    if all(group.contains(sym) for sym in sym_perms):
        return Fact("T3", VERIFIED, {**evidence, "route": "every entry lies in the pinned action"})
    generated = SymPermutationGroup(sym_perms)
    generated_order = generated.order()
    evidence["generated_order"] = int(generated_order)
    if generated_order == spec.order and generated.is_transitive() and generated.is_primitive():
        return Fact("T3", VERIFIED, {
            **evidence,
            "route": "entries generate a primitive group of the registered degree and order, "
                     "hence a Sym(n)-conjugate of the pinned action",
        })
    known, method, count = group_cycle_types(spec.name)
    missing = [list(ct) for ct in types if ct not in known]
    evidence.update({"route": f"cycle types of G by {method}", "elements_" + ("enumerated" if method == "enumeration" else "sampled"): count, "missing": missing})
    if not missing:
        return Fact("T3", VERIFIED, evidence)
    if method == "enumeration":
        return Fact("T3", REFUTED, evidence, f"{len(missing)} cycle type(s) do not occur in {spec.name}")
    return Fact("T3", UNSUPPORTED, evidence, f"{len(missing)} cycle type(s) not found among {count} uniform samples of {spec.name}; |G| = {spec.order} exceeds the enumeration cap {ENUMERATION_CAP}")


def _t5(perms: Sequence[Perm], spec: GroupSpec) -> Fact:
    even, parity = parity_applicability(spec, spec.degree)
    signs = [_sign(perm) for perm in perms]
    odd = [index for index, sign in enumerate(signs, start=1) if sign < 0]
    evidence = {"group": spec.name, "degree": spec.degree, "signs": signs, "odd_entries": odd, **parity}
    if even is False:
        return Fact("T5", NOT_APPLICABLE, evidence, f"{spec.name} is not contained in A_{spec.degree} in the registered action; entry parity is unconstrained")
    if even is None:
        return Fact("T5", UNSUPPORTED, evidence, f"parity of the registered action of {spec.name} is unknown")
    if odd:
        return Fact("T5", REFUTED, evidence, f"entries {odd} are odd permutations")
    return Fact("T5", VERIFIED, evidence)


# --------------------------------------------------------------------------
# families: F1, F2
# --------------------------------------------------------------------------

def _family_parts(obj: Mapping[str, Any]) -> tuple[Poly, Mapping[str, Any] | None] | None:
    """``(F as Poly in X over QQ[T], branch_cycles or None)`` or ``None`` when not a family."""

    branch: Mapping[str, Any] | None = None
    if obj.get("type") == "structured_json":
        value = obj.get("value")
        if not isinstance(value, Mapping) or "family" not in value:
            return None
        family = value["family"]
        branch = value.get("branch_cycles")
        if branch is not None and not isinstance(branch, Mapping):
            return None
    elif obj.get("type") == "multivariate_polynomial":
        family = obj
    else:
        return None
    try:
        canon, _poly = qt_polynomial(family)
        expr = 0
        for term in canon["value"]["terms"]:
            tdeg, xdeg = term["exponents"]
            c = fraction(term["coefficient"])
            expr += SymRational(c.numerator, c.denominator) * _T**tdeg * _X**xdeg
        return Poly(expr, _X, domain="QQ[T]"), branch
    except _PARSE_ERRORS:
        return None


def _t_poly(value: Any) -> Poly:
    return Poly(value, _T, domain="QQ")


def _factor_in_t(poly: Poly) -> tuple[Fraction, list[tuple[Poly, int]]]:
    """``(rational content, [(irreducible monic-integer factor, exponent), ...])`` of a nonzero element of Q[T]."""

    const, factors = factor_list(poly.as_expr(), _T)
    const = SymRational(const)
    return Fraction(int(const.p), int(const.q)), [(_t_poly(f), int(e)) for f, e in factors]


def _f1(family: Poly, spec: GroupSpec) -> Fact | None:
    n = family.degree()
    if n < 2:
        return None
    disc = _t_poly(family.discriminant())
    evidence: dict[str, Any] = {"x_degree": n, "discriminant_t_degree": disc.degree() if not disc.is_zero else None}
    if disc.is_zero:
        return Fact("F1", REFUTED, evidence, "disc_X F = 0: F is inseparable over Q(T)")
    even, parity = parity_applicability(spec, n)
    evidence.update(parity)
    if even is False:
        return Fact("F1", NOT_APPLICABLE, evidence, f"{spec.name} is not contained in A_{n}; disc_X F need not be a square in Q(T)")
    if even is None:
        return Fact("F1", UNSUPPORTED, evidence, f"whether the degree-{n} action of {spec.name} is even is not decided by the registry")
    const, factors = _factor_in_t(disc)
    odd = [str(f.as_expr()) for f, e in factors if e % 2]
    evidence.update({
        "discriminant_content": str(const),
        "content_is_square": rational_square(const),
        "discriminant_factors": [[str(f.as_expr()), e] for f, e in factors],
        "odd_exponent_factors": odd,
    })
    if rational_square(const) and not odd:
        return Fact("F1", VERIFIED, evidence)
    reasons = []
    if not rational_square(const):
        reasons.append(f"content {const} is not a rational square")
    if odd:
        reasons.append(f"odd exponent at {odd}")
    return Fact("F1", REFUTED, evidence, "disc_X F is not a square in Q(T): " + "; ".join(reasons))


def power_cycle_type(cycle_type: CycleType, k: int) -> CycleType:
    """Cycle type of g^k from the cycle type of g: an l-cycle splits into gcd(k, l) cycles of length l / gcd(k, l)."""

    parts: list[int] = []
    for length in cycle_type:
        g = gcd(k, length)
        parts.extend([length // g] * g)
    return tuple(sorted(parts, reverse=True))


def kappa_orbit(cycle_type: CycleType) -> frozenset[CycleType]:
    """Cycle types of g^k for k coprime to ord(g); always ``{cycle_type}``."""

    order = 1
    for length in cycle_type:
        order = lcm(order, length)
    return frozenset(power_cycle_type(cycle_type, k) for k in range(1, order + 1) if gcd(k, order) == 1)


def _refines(cycle_type: CycleType, pattern: CycleType) -> bool | None:
    """Whether the parts of ``cycle_type`` can be grouped into blocks summing to the parts of ``pattern``.

    ``None`` when the search exceeds ``REFINEMENT_STEP_CAP`` steps.
    """

    if sum(cycle_type) != sum(pattern):
        return False
    steps = 0
    memo: dict[tuple[int, CycleType], bool] = {}

    def solve(index: int, remaining: CycleType) -> bool:
        nonlocal steps
        if index == len(pattern):
            return not remaining
        key = (index, remaining)
        if key in memo:
            return memo[key]
        steps += 1
        if steps > REFINEMENT_STEP_CAP:
            raise OverflowError
        target = pattern[index]
        result = False
        for subset in _subsets_with_sum(remaining, target):
            rest = list(remaining)
            for part in subset:
                rest.remove(part)
            if solve(index + 1, tuple(rest)):
                result = True
                break
        memo[key] = result
        return result

    try:
        return solve(0, tuple(sorted(cycle_type, reverse=True)))
    except OverflowError:
        return None


def _subsets_with_sum(parts: CycleType, target: int):
    """Distinct sub-multisets of ``parts`` (sorted descending) with the given sum."""

    def rec(start: int, target: int, chosen: list[int]):
        if target == 0:
            yield tuple(chosen)
            return
        previous = None
        for i in range(start, len(parts)):
            part = parts[i]
            if part == previous or part > target:
                continue
            previous = part
            chosen.append(part)
            yield from rec(i + 1, target - part, chosen)
            chosen.pop()

    yield from rec(0, target, [])


def _pattern_from_fibre(fibre: Poly, n: int) -> CycleType | None:
    if fibre.is_zero:
        return None
    parts: list[int] = []
    for factor, multiplicity in fibre.sqf_list()[1]:
        parts.extend([int(multiplicity)] * factor.degree())
    at_infinity = n - fibre.degree()
    if at_infinity > 0:
        parts.append(at_infinity)
    return tuple(sorted(parts, reverse=True))


def _fibre_pattern(family: Poly, n: int, factor: Poly) -> CycleType | None:
    """Root-multiplicity pattern of the fibre of ``family`` over one root of the irreducible ``factor``."""

    degree = factor.degree()
    try:
        if degree == 1:
            root = -factor.all_coeffs()[1] / factor.all_coeffs()[0]
            fibre = Poly(family.as_expr().subs(_T, root), _X, domain="QQ")
        elif degree <= FIBRE_FIELD_DEGREE_CAP:
            alpha = CRootOf(factor.as_expr(), 0)
            fibre = Poly(family.as_expr().subs(_T, alpha), _X, domain=QQ.algebraic_field(alpha))
        else:
            return None
        return _pattern_from_fibre(fibre, n)
    except Exception:  # SymPy algebraic-field failures are reported as "pattern unknown"
        return None


def _infinity_pattern(family: Poly, n: int, t_degree: int) -> CycleType | None:
    """Pattern of the fibre over S = 0 of G(S, X) = S^d F(1/S, X): the coefficient polynomial of T^d."""

    try:
        top = Poly(family.as_expr(), _T, _X, domain="QQ")
        expr = sum((coeff * _X**xdeg for (tdeg, xdeg), coeff in top.terms() if tdeg == t_degree), 0)
        return _pattern_from_fibre(Poly(expr, _X, domain="QQ"), n)
    except Exception:
        return None


def _assign_types(blocks: Sequence[dict[str, Any]], types: Sequence[CycleType]) -> tuple[list[CycleType] | None, list[str]]:
    """Choose one cycle type per block (block ``size`` copies) exhausting ``types``; returns (choice, notes)."""

    notes: list[str] = []
    counts: dict[CycleType, int] = {}
    for ct in types:
        counts[ct] = counts.get(ct, 0) + 1
    options: list[list[CycleType]] = []
    for block in blocks:
        allowed: list[CycleType] = []
        for ct in counts:
            pattern = block.get("pattern")
            if pattern is not None:
                fit = _refines(ct, tuple(pattern))
                if fit is None:
                    notes.append(f"refinement search for {block['label']} exceeded {REFINEMENT_STEP_CAP} steps; pattern ignored")
                elif not fit:
                    continue
            allowed.append(ct)
        options.append(allowed)
    order = sorted(range(len(blocks)), key=lambda i: len(options[i]))
    choice: list[CycleType | None] = [None] * len(blocks)

    def solve(position: int) -> bool:
        if position == len(order):
            return all(count == 0 for count in counts.values())
        index = order[position]
        size = blocks[index]["size"]
        for ct in options[index]:
            if counts[ct] >= size:
                counts[ct] -= size
                choice[index] = ct
                if solve(position + 1):
                    return True
                counts[ct] += size
        choice[index] = None
        return False

    if solve(0):
        return [ct for ct in choice if ct is not None], notes
    return None, notes


def _f2(family: Poly, branch: Mapping[str, Any], spec: GroupSpec) -> Fact | None:
    n = family.degree()
    if n < 2 or n != spec.degree:
        return None
    try:
        perms, _labels = _split_tuple_submission(branch, spec)
    except _PARSE_ERRORS:
        return None
    identity = (1,) * n
    types = [ct for ct in (_cycle_type(perm) for perm in perms) if ct != identity]
    r = len(types)
    t_degree = Poly(family.as_expr(), _T, _X, domain="QQ").degree(_T)
    disc = _t_poly(family.discriminant())
    evidence: dict[str, Any] = {"group": spec.name, "x_degree": n, "t_degree": t_degree, "tuple_length": r, "tuple_cycle_types": [list(ct) for ct in types]}
    if disc.is_zero:
        return Fact("F2", REFUTED, evidence, "disc_X F = 0: F is inseparable over Q(T)")
    _const, factors = _factor_in_t(disc)
    infinity = disc.degree() < (2 * n - 2) * t_degree
    blocks: list[dict[str, Any]] = []
    for factor, exponent in factors:
        pattern = _fibre_pattern(family, n, factor)
        blocks.append({"label": str(factor.as_expr()), "size": factor.degree(), "exponent": exponent, "pattern": list(pattern) if pattern else None})
    if infinity:
        pattern = _infinity_pattern(family, n, t_degree)
        blocks.append({"label": "infinity", "size": 1, "exponent": (2 * n - 2) * t_degree - disc.degree(), "pattern": list(pattern) if pattern else None})
    finite = sum(block["size"] for block in blocks if block["label"] != "infinity")
    count = finite + (1 if infinity else 0)
    evidence.update({
        "discriminant_t_degree": disc.degree(),
        "infinity_rule": "infinity is a branch candidate iff deg_T disc_X F < (2n-2) deg_T F",
        "infinity_branch_point": infinity,
        "finite_branch_points": finite,
        "branch_point_count": count,
        "kappa_on_cycle_types": "trivial (g^k with gcd(k, ord g) = 1 has the cycle type of g), so conjugate branch points carry equal cycle types",
    })
    summary = f"{count} candidate branch point(s) (disc_X F has {finite} distinct finite zeros{', plus infinity' if infinity else ''}) versus {r} non-identity tuple entries"
    if count != r:
        evidence["branch_factors"] = [dict(block) for block in blocks]
        if count < r:
            return Fact("F2", REFUTED, evidence, summary + ": the candidate set contains the branch locus, so the family has fewer branch points than the tuple")
        return Fact("F2", UNSUPPORTED, evidence, summary + ": a degenerate fibre may be unramified (singular model), which this method does not decide")
    choice, notes = _assign_types(blocks, types)
    evidence["branch_factors"] = [
        {**block, "assigned_cycle_type": list(choice[i]) if choice else None} for i, block in enumerate(blocks)
    ]
    if notes:
        evidence["notes"] = notes
    if choice is None:
        return Fact("F2", REFUTED, evidence, "no assignment of the tuple's cycle types to the branch points gives equal types on Galois-conjugate points compatible with the fibre patterns")
    return Fact("F2", VERIFIED, evidence)


# --------------------------------------------------------------------------
# polynomials: P1
# --------------------------------------------------------------------------


def _large_integer_evidence(value: int) -> dict[str, object]:
    """Identify an integer without invoking Python's bounded decimal conversion."""

    magnitude = abs(value)
    encoded = magnitude.to_bytes(max(1, (magnitude.bit_length() + 7) // 8), "big")
    return {
        "sign": -1 if value < 0 else (1 if value else 0),
        "bits": magnitude.bit_length(),
        "sha256": hashlib.sha256(encoded).hexdigest(),
    }


def _fraction_evidence(value: Fraction) -> str | dict[str, object]:
    """Render small rationals and fingerprint values too large for ``str(int)``."""

    try:
        return str(value)
    except ValueError:
        return {
            "representation": "large_rational_fingerprint",
            "numerator": _large_integer_evidence(value.numerator),
            "denominator": _large_integer_evidence(value.denominator),
        }


def _p1(obj: Mapping[str, Any], spec: GroupSpec) -> Fact | None:
    if obj.get("type") != "polynomial":
        return None
    try:
        _canon, poly = q_polynomial(obj)
    except _PARSE_ERRORS:
        return None
    degree = poly.degree()
    if degree < 2:
        return None
    disc = SymRational(poly.discriminant())
    value = Fraction(int(disc.p), int(disc.q))
    evidence: dict[str, Any] = {"degree": degree, "discriminant": _fraction_evidence(value)}
    if value == 0:
        return Fact("P1", REFUTED, evidence, "discriminant is zero: the polynomial is inseparable")
    even, parity = parity_applicability(spec, degree)
    evidence.update(parity)
    if even is False:
        return Fact("P1", NOT_APPLICABLE, evidence, f"{spec.name} is not contained in A_{degree}; the discriminant need not be a rational square")
    if even is None:
        return Fact("P1", UNSUPPORTED, evidence, f"whether the degree-{degree} action of {spec.name} is even is not decided by the registry")
    square = rational_square(value)
    evidence["square"] = square
    if square:
        return Fact("P1", VERIFIED, evidence)
    return Fact("P1", REFUTED, evidence, "discriminant is not a rational square")


# --------------------------------------------------------------------------
# negative statements: N2
# --------------------------------------------------------------------------

def _n2_cycle_types(value: Mapping[str, Any], spec: GroupSpec) -> tuple[list[CycleType], str] | None:
    keys = set(value)
    if not {"statement"} < keys <= {"statement", "permutations", "cycle_types"} or len(keys) != 2:
        return None
    if "permutations" in value:
        try:
            perms, _labels = _split_tuple_submission(value["permutations"], spec)
        except _PARSE_ERRORS:
            return None
        return [_cycle_type(perm) for perm in perms], "permutations"
    raw = value["cycle_types"]
    if not isinstance(raw, list) or not raw:
        return None
    types: list[CycleType] = []
    for entry in raw:
        if not isinstance(entry, list) or not entry or not all(isinstance(p, int) and not isinstance(p, bool) and p > 0 for p in entry):
            return None
        if sum(entry) != spec.degree:
            return None
        types.append(tuple(sorted(entry, reverse=True)))
    return types, "cycle_types"


def _n2(obj: Mapping[str, Any], spec: GroupSpec) -> Fact | None:
    if obj.get("type") != "structured_json":
        return None
    value = obj.get("value")
    if not isinstance(value, Mapping) or value.get("statement") != "N2":
        return None
    parsed = _n2_cycle_types(value, spec)
    if parsed is None:
        return None
    types, source = parsed
    n = spec.degree
    indices = [n - len(ct) for ct in types]
    twice_genus = sum(indices) - 2 * n + 2
    evidence = {
        "group": spec.name, "degree": n, "source": source,
        "cycle_types": [list(ct) for ct in types], "indices": indices,
        "twice_genus": twice_genus,
        "genus": str(Fraction(twice_genus, 2)),
    }
    if twice_genus % 2:
        return Fact("N2", VERIFIED, evidence, f"Riemann-Hurwitz genus {Fraction(twice_genus, 2)} is not an integer")
    if twice_genus < 0:
        return Fact("N2", VERIFIED, evidence, f"Riemann-Hurwitz genus {twice_genus // 2} is negative")
    return Fact("N2", REFUTED, evidence, f"Riemann-Hurwitz genus {twice_genus // 2} is a nonnegative integer")


# --------------------------------------------------------------------------
# extractor factory
# --------------------------------------------------------------------------

def make_extractors(spec: GroupSpec) -> tuple[FactExtractor, ...]:
    """Return the T3, T5, F1, F2, P1, N2 extractors for ``spec``."""

    def tuple_facts(obj: Mapping[str, Any]) -> Sequence[Fact]:
        perms = _tuple_entries(obj, spec)
        if perms is None:
            return ()
        return (_t3(perms, spec), _t5(perms, spec))

    def family_facts(obj: Mapping[str, Any]) -> Sequence[Fact]:
        parsed = _family_parts(obj)
        if parsed is None:
            return ()
        family, branch = parsed
        facts = [_f1(family, spec)]
        if branch is not None:
            facts.append(_f2(family, branch, spec))
        return tuple(fact for fact in facts if fact is not None)

    def polynomial_facts(obj: Mapping[str, Any]) -> Sequence[Fact]:
        fact = _p1(obj, spec)
        return (fact,) if fact is not None else ()

    def negative_facts(obj: Mapping[str, Any]) -> Sequence[Fact]:
        fact = _n2(obj, spec)
        return (fact,) if fact is not None else ()

    tuple_facts.__name__ = f"facts_py_tuple[{spec.name}]"
    family_facts.__name__ = f"facts_py_family[{spec.name}]"
    polynomial_facts.__name__ = f"facts_py_polynomial[{spec.name}]"
    negative_facts.__name__ = f"facts_py_negative[{spec.name}]"
    return (tuple_facts, family_facts, polynomial_facts, negative_facts)


__all__ = ["OWNED_FACTS", "group_cycle_types", "kappa_orbit", "make_extractors", "power_cycle_type"]
