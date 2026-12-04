"""Checkpoint 2: explicit model over Q of the reduced Hurwitz curve. Owner: package H.

Interface (fixed by the foundation):

``model_over_q(seed, P, Q, spec) -> VerificationResult`` for genus 0:
``P``, ``Q`` are SymPy Polys over QQ in ``t`` and ``j = P/Q`` is the
claimed map from the reduced Hurwitz curve of the orbit of ``seed`` to the
j-line.  ``verified`` (``certified_band=2``) when the exact passport matches
the braid action (``tasks.generic.hurwitz`` O3 data: degree, cycle types of
gamma_0, gamma_1728, gamma_inf) and the monodromy identity is established
(unique dessin for the passport, or certified continuation with
``run_certified_monodromy`` when ``IGPBENCH_SAGE`` is set); ``refuted`` on a
passport mismatch or an extra branch point; otherwise ``unsupported``.
``model_over_q_curve(seed, curve, j_map, spec)`` for genus >= 1 returns
``unsupported`` in this round.

Seeds with r != 4 branch points give ``unsupported``: the reduced Hurwitz
curve over the j-line is defined for four branch points only (the
foundation test ``test_milestone_task`` fixes this status for r = 3).

Mathematics
-----------
Let P, Q in Q[t] with gcd(P, Q) = 1 (the verifier divides out a common
factor and records it) and d = max(deg P, deg Q) >= 1.  Then j = P/Q is a
morphism P^1_t -> P^1_j of degree d.

Fibres (multiplicities = ramification indices).  For a finite value j0 the
fibre consists of the roots of P - j0 Q in Qbar, each with its multiplicity,
together with the point t = infinity with multiplicity d - deg(P - j0 Q)
when that number is positive.  The fibre over j = infinity consists of the
roots of Q with their multiplicities together with t = infinity with
multiplicity d - deg Q when positive.  (In the coordinate s = 1/t at
infinity, j = Phat(s)/Qhat(s) with Phat = s^d P(1/s), Qhat = s^d Q(1/s), and
ord_{s=0}(Phat - j0 Qhat) = d - deg(P - j0 Q), ord_{s=0} Qhat = d - deg Q.)
Consequently t = infinity lies over j = infinity with multiplicity
deg P - deg Q when deg P > deg Q, over j = 0 with multiplicity deg Q - deg P
when deg P < deg Q, and over j = lc(P)/lc(Q) with multiplicity
d - deg(P - (lc(P)/lc(Q)) Q) when deg P = deg Q.  Multiplicities over Qbar
are read off the squarefree decomposition F = c prod F_i^{e_i}
(``Poly.sqf_list``): every root of F_i is simple, so F_i contributes deg F_i
points of multiplicity e_i.

Passport.  The multiset of multiplicities over 0, 1728, infinity must equal
the cycle type of gamma_0, gamma_1728, gamma_inf of the braid action on the
reduced orbit O/Q'' (``hurwitz.reduced_curve``), as partitions of d.

Branch locus.  The ramification points of j in the affine chart are the
roots of the Wronskian W = P'Q - PQ' (j' = W/Q^2), and t = infinity is a
ramification point exactly when its multiplicity is >= 2.  Hence the branch
locus is contained in {0, 1728, infinity} iff every root of W is a root of
H = P (P - 1728 Q) Q, i.e. sqf(W) divides H, and the point t = infinity is
either unramified or lies over {0, 1728, infinity}.  This is equivalent to
the condition that the discriminant of P(t) - j Q(t) with respect to t, a
polynomial in j, has all its roots in {0, 1728} (the discriminant vanishes
at j0 exactly when the fibre over j0, including t = infinity, has a point
of multiplicity >= 2; ``Disc_d(F) = a_{d-1}^2 Disc_{d-1}(F)`` when the
leading coefficient vanishes), but it is computed with gcds instead of a
resultant of degree 2d - 2.  When extra critical points exist, their
critical values are the roots of Res_t(R(t), P(t) - j Q(t)) where R is the
cofactor sqf(W)/gcd(sqf(W), H); this polynomial in j is factored over Q and
reported.  Riemann-Hurwitz shows that a passport match with genus-0 braid
data already leaves no room for further branch points; the branch-locus
check runs first so that an extra branch point is reported as such.

Monodromy identity.  By the Riemann existence theorem the isomorphism
classes of connected degree-d covers of P^1 branched over {0, 1728,
infinity} (dessins d'enfants) correspond to transitive triples
(sigma_0, sigma_1728, sigma_inf) in Sym(d) with
sigma_0 sigma_1728 sigma_inf = 1 up to simultaneous conjugation, and the
cycle types of the triple are the ramification multiplicities over the
three points (Lando-Zvonkin, Graphs on Surfaces and Their Applications,
Sec. 1.3-1.5).  The monodromy of j = P/Q is such a triple with the model's
passport; so is the braid action (the reduced orbit is a single
<gamma_0, gamma_1728>-orbit).  If the passport admits exactly one dessin the
two triples are conjugate and the model is verified.  Counting is exact:
fix a representative of one cycle type, enumerate the Sym(d)-class of a
second type (size d!/z_lambda, z_lambda = prod l^{m_l} m_l!), derive the
third permutation from the product relation, keep the transitive triples
with the required third type, and count distinct canonical forms
(``tasks.generic.verifier._canonical_labeling``).  The enumerated class must
have at most ``IGPBENCH_DESSIN_CAP`` (default 200000) elements; otherwise the
count is undecided and the certified route is used.

Conventions.  ``_compose(g, h)(i) = g(h(i))``; the tuple relation used
everywhere here is ``_compose(_compose(s0, s1), s2) = identity``.
``hurwitz.reduced_curve`` verifies gamma_0 gamma_1728 gamma_inf = 1 as a
right action (apply gamma_0 first), i.e. gamma_inf o gamma_1728 o gamma_0
= id as functions; therefore the braid triple in the convention of this
module is B = (gamma_0^-1, gamma_1728^-1, gamma_inf^-1).  A model over Q is
defined over R, so its dessin is isomorphic to its mirror image (complex
conjugation carries the monodromy of a loop to the monodromy of the
conjugate loop); the comparison therefore does not depend on the
orientation convention that identifies H_4/Q'' with PSL_2(Z).

Certified continuation (several dessins or count undecided).  The Sage/Arb
helper ``tasks/certified_monodromy_sage.py`` continues the roots of a
polynomial F(u, x) of x-degree <= 64 along lassos around finite branch
points u_i from a base point (straight tail to u_i + r, counterclockwise
circle of radius r, tail back) and returns the inverse transport of each
lasso.  The verifier applies the Moebius map u = -s/(j - j*) with s > 0 and
j* = lc(P)/lc(Q) when deg P = deg Q and that value is not 1728 (so that
the t-degree of F(u, t) = u (P - j* Q)(t) + s Q(t) is d for every u), and
j* = -1 otherwise; it has positive determinant, so it preserves the
orientation of the upper half-plane and the cyclic order of (0, 1728,
infinity) on the real projective line.  The three branch points
u(0) = s/j*, u(1728) = s/(j* - 1728), u(infinity) = 0 are real; s is chosen
so that their minimal gap is 1, the loop radius is 1/8, and the base point
lies above the midpoint of the extreme branch points at height about 1.2
times their distance.  For a base point in the upper half-plane with
straight tails, the lassos in increasing order of the real branch points
compose to the counterclockwise loop around all of them (the boundary of
the simply connected complement of the tails and discs), which is
null-homotopic because u = infinity (j = j*) is not a branch point; hence
the returned permutations satisfy s_1 s_2 s_3 = 1 in list order, which is
checked, and the cyclic-order preservation makes the relabelled triple
(sigma_0, sigma_1728, sigma_inf) satisfy the product relation.  The
certified triple is compared with B up to simultaneous relabeling.

References: Bailey-Fried, Hurwitz monodromy, spin separation and higher
levels of a modular tower (2002), Sec. 2 (reduced Nielsen classes and the
j-line); Lando-Zvonkin, Graphs on Surfaces and Their Applications (2004),
Ch. 1-2 (dessins, passports, Riemann existence theorem); Malle-Matzat,
Inverse Galois Theory, Ch. I Sec. 1 (standard generators of the fundamental
group of the punctured line).
"""

from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from itertools import permutations
from math import factorial
from typing import Any, Iterator, Mapping, Sequence

from sympy import Poly, Rational, resultant, symbols

from igpbench import VerificationResult, VerificationStatus
from tasks.common_verifier import WitnessError, not_verified, run_certified_monodromy, unsupported, verified
from tasks.generic import hurwitz
from tasks.generic.groups import GroupSpec
from tasks.generic.verifier import Perm, _canonical_labeling, _compose, _cycle_type, _hurwitz_move, _inverse

ENV_DESSIN_CAP = "IGPBENCH_DESSIN_CAP"
DEFAULT_DESSIN_CAP = 200_000
# tasks/certified_monodromy_sage.py: Tracker accepts 1 <= degree <= 64 only.
CERTIFIED_MAX_DEGREE = 64
CERTIFIED_PRECISION_BITS = 256
CERTIFIED_RADIUS = Fraction(1, 8)
J_1728 = 1728
POINTS = ("0", "1728", "inf")
T = symbols("t")
J = symbols("j")


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


def _identity(degree: int) -> Perm:
    return tuple(range(1, degree + 1))


def _product(perms: Sequence[Perm]) -> Perm:
    result = _identity(len(perms[0]))
    for perm in perms:
        result = _compose(result, perm)
    return result


def _structure(cycle_type: Sequence[int]) -> dict[str, int]:
    return {str(length): count for length, count in sorted(Counter(cycle_type).items())}


def _transitive(perms: Sequence[Perm], degree: int) -> bool:
    seen = {1}
    stack = [1]
    while stack:
        point = stack.pop()
        for perm in perms:
            image = perm[point - 1]
            if image not in seen:
                seen.add(image)
                stack.append(image)
    return len(seen) == degree


# --------------------------------------------------------------------------
# the braid action on the reduced orbit, as a product-one triple
# --------------------------------------------------------------------------

class BraidActionUnsupported(Exception):
    """The reduced braid action is not available (orbit cap, failed relation)."""


@dataclass(frozen=True)
class BraidAction:
    """Degree, genus and monodromy triple of the reduced Hurwitz curve over the j-line.

    ``triple`` = (gamma_0^-1, gamma_1728^-1, gamma_inf^-1) as 1-based image
    vectors; ``_compose(_compose(t0, t1), t2)`` is the identity (see the module
    docstring for the convention).  ``evidence`` is the ``hurwitz.reduced_curve``
    dictionary.
    """

    degree: int
    genus: int
    triple: tuple[Perm, Perm, Perm]
    evidence: dict[str, Any]

    @property
    def cycle_types(self) -> dict[str, list[int]]:
        return {name: list(_cycle_type(perm)) for name, perm in zip(POINTS, self.triple)}


def _reduced_permutations(orbit: hurwitz._BraidOrbit) -> tuple[int, tuple[list[int], list[int], list[int]]]:
    """(d, (gamma_0, gamma_1728, gamma_inf)) on O/Q'' as 0-based lists; same construction as ``hurwitz.reduced_curve``."""

    q1, q2, q3 = (orbit.action(lambda t, i=i: _hurwitz_move(t, i)) for i in range(3))
    n = orbit.size
    a = hurwitz._mul(q1, hurwitz._inv_list(q3))
    sh = hurwitz._mul(hurwitz._mul(q1, q2), q3)
    b = hurwitz._mul(sh, sh)
    block_of = [-1] * n
    blocks = 0
    for start in range(n):
        if block_of[start] >= 0:
            continue
        block_of[start] = blocks
        stack = [start]
        while stack:
            x = stack.pop()
            for g in (a, b):
                y = g[x]
                if block_of[y] < 0:
                    block_of[y] = blocks
                    stack.append(y)
        blocks += 1

    def induced(p: Sequence[int]) -> list[int]:
        out = [-1] * blocks
        for x in range(n):
            source, target = block_of[x], block_of[p[x]]
            if out[source] < 0:
                out[source] = target
            elif out[source] != target:
                raise RuntimeError("the braid action does not descend to O / Q''")
        return out

    return blocks, (induced(hurwitz._mul(q1, q2)), induced(sh), induced(q2))


def reduced_braid_action(seed: Sequence[Perm], spec: GroupSpec) -> BraidAction:
    """The braid action of the orbit of ``seed`` on O/Q'' (``hurwitz`` O3 data plus the permutations).

    Raises ``BraidActionUnsupported`` when the orbit exceeds ``IGPBENCH_ORBIT_CAP``
    or a relation of the reduced action fails.
    """

    try:
        orbit = hurwitz._BraidOrbit(seed, spec)
    except OverflowError as exc:
        raise BraidActionUnsupported(f"braid orbit exceeds the evaluator cap of {exc.args[0]} inner classes; raise IGPBENCH_ORBIT_CAP") from exc
    try:
        curve = hurwitz.reduced_curve(orbit)
        degree, gammas = _reduced_permutations(orbit)
    except RuntimeError as exc:
        raise BraidActionUnsupported(f"reduced curve not computed: {exc}") from exc
    triple = tuple(_inverse(tuple(x + 1 for x in gamma)) for gamma in gammas)
    if degree != curve["degree"] or _product(triple) != _identity(degree):
        raise BraidActionUnsupported("the reduced permutations disagree with hurwitz.reduced_curve")
    for name, perm in zip(POINTS, triple):
        if _structure(_cycle_type(perm)) != curve[f"cycles_over_{name}"]:
            raise BraidActionUnsupported(f"cycle structure over {name} disagrees with hurwitz.reduced_curve")
    return BraidAction(degree, int(curve["genus"]), (triple[0], triple[1], triple[2]), dict(curve))


# --------------------------------------------------------------------------
# exact passport and branch locus of j = P/Q
# --------------------------------------------------------------------------

def _multiplicities(F: Poly, degree: int) -> list[int]:
    """Multiplicities of the fibre {F = 0} together with t = infinity (d - deg F), sorted decreasingly."""

    if F.is_zero:
        return []
    mults: list[int] = []
    for factor, exponent in F.sqf_list()[1]:
        mults.extend([int(exponent)] * factor.degree())
    if F.degree() < degree:
        mults.append(degree - F.degree())
    return sorted(mults, reverse=True)


def _fraction(value: Any) -> Fraction:
    rational = Rational(value)
    return Fraction(int(rational.p), int(rational.q))


def passport(P: Poly, Q: Poly) -> dict[str, Any]:
    """Reduced numerator/denominator, degree, fibre multiplicities over 0, 1728, infinity and the point t = infinity."""

    common = P.gcd(Q)
    reduced = common.degree() > 0
    if reduced:
        P, Q = P.quo(common), Q.quo(common)
    if P.is_zero:
        return {"P": P, "Q": Q, "degree": 0, "reduced_by": str(common.as_expr()) if reduced else None}
    degree = max(P.degree(), Q.degree())
    if degree == 0:
        return {"P": P, "Q": Q, "degree": 0, "reduced_by": str(common.as_expr()) if reduced else None}
    fibres = {
        "0": _multiplicities(P, degree),
        "1728": _multiplicities(P - J_1728 * Q, degree),
        "inf": _multiplicities(Q, degree),
    }
    if P.degree() > Q.degree():
        infinity = {"over": "inf", "multiplicity": P.degree() - Q.degree(), "rule": "deg P > deg Q: t = infinity lies over j = infinity with multiplicity deg P - deg Q"}
    elif P.degree() < Q.degree():
        infinity = {"over": "0", "multiplicity": Q.degree() - P.degree(), "rule": "deg P < deg Q: t = infinity lies over j = 0 with multiplicity deg Q - deg P"}
    else:
        value = _fraction(P.LC() / Q.LC())
        residual = P - Rational(value.numerator, value.denominator) * Q
        multiplicity = degree - (residual.degree() if not residual.is_zero else 0)
        infinity = {
            "over": "1728" if value == J_1728 else str(value),
            "multiplicity": multiplicity,
            "rule": "deg P = deg Q: t = infinity lies over j = lc(P)/lc(Q) with multiplicity d - deg(P - (lc(P)/lc(Q)) Q)",
        }
    return {
        "P": P,
        "Q": Q,
        "degree": degree,
        "deg_P": P.degree(),
        "deg_Q": Q.degree(),
        "reduced_by": str(common.as_expr()) if reduced else None,
        "multiplicities": fibres,
        "point_at_infinity": infinity,
    }


def branch_locus(P: Poly, Q: Poly, degree: int, infinity: Mapping[str, Any]) -> tuple[bool, dict[str, Any]]:
    """Whether the branch locus of j = P/Q is contained in {0, 1728, infinity}, with the extra critical values."""

    wronskian = P.diff(T) * Q - P * Q.diff(T)
    if wronskian.is_zero:
        return False, {"wronskian_degree": None, "reason": "j is constant"}
    squarefree = wronskian.quo(wronskian.gcd(wronskian.diff(T)))
    allowed = P * (P - J_1728 * Q) * Q
    cofactor = squarefree.quo(squarefree.gcd(allowed)).monic()
    evidence: dict[str, Any] = {
        "wronskian_degree": wronskian.degree(),
        "criterion": "sqf(P'Q - PQ') divides P (P - 1728 Q) Q, and t = infinity is unramified or lies over {0, 1728, infinity}",
        "extra_critical_points": None,
        "extra_branch_values": None,
    }
    ok = True
    if cofactor.degree() > 0:
        ok = False
        values = Poly(resultant(cofactor.as_expr(), P.as_expr() - J * Q.as_expr(), T), J, domain="QQ").monic()
        _unit, factors = values.factor_list()
        evidence["extra_critical_points"] = str(cofactor.as_expr())
        evidence["extra_branch_values"] = {
            "polynomial_in_j": str(values.as_expr()),
            "factors_over_Q": [[str(factor.as_expr()), int(exponent)] for factor, exponent in factors],
        }
    infinity_extra = infinity["multiplicity"] >= 2 and infinity["over"] not in POINTS
    evidence["point_at_infinity_extra_branch"] = infinity_extra
    if infinity_extra:
        ok = False
    return ok, evidence


# --------------------------------------------------------------------------
# exact dessin count for a passport
# --------------------------------------------------------------------------

def _class_size(cycle_type: Sequence[int]) -> int:
    degree = sum(cycle_type)
    centralizer = 1
    for length, count in Counter(cycle_type).items():
        centralizer *= length ** count * factorial(count)
    return factorial(degree) // centralizer


def _representative(cycle_type: Sequence[int]) -> Perm:
    degree = sum(cycle_type)
    image = list(range(1, degree + 1))
    start = 1
    for length in cycle_type:
        points = list(range(start, start + length))
        for index, point in enumerate(points):
            image[point - 1] = points[(index + 1) % length]
        start += length
    return tuple(image)


def _permutations_of_type(cycle_type: Sequence[int], degree: int) -> Iterator[Perm]:
    """Every element of Sym(degree) with the given cycle type, each exactly once.

    The cycle through the smallest unused point is chosen first: its length
    (one choice per distinct remaining length) and the ordered tuple of its
    other points; this parametrises each permutation of the type once.
    """

    counts = Counter(cycle_type)
    image = [0] * (degree + 1)

    def recurse(remaining: list[int]) -> Iterator[Perm]:
        if not remaining:
            yield tuple(image[1:])
            return
        first, rest = remaining[0], remaining[1:]
        for length in sorted(counts):
            if counts[length] == 0:
                continue
            counts[length] -= 1
            if length == 1:
                image[first] = first
                yield from recurse(rest)
            else:
                for others in permutations(rest, length - 1):
                    cycle = (first, *others)
                    for index, point in enumerate(cycle):
                        image[point] = cycle[(index + 1) % length]
                    chosen = set(others)
                    yield from recurse([point for point in rest if point not in chosen])
            counts[length] += 1

    yield from recurse(list(range(1, degree + 1)))


def count_dessins(cycle_types: Sequence[Sequence[int]], cap: int) -> dict[str, Any]:
    """Number of dessins (transitive product-one triples up to simultaneous conjugation) with the passport.

    ``status`` is ``counted`` with ``count``, or ``cap`` when the smallest
    Sym(d)-class among the three types has more than ``cap`` elements.
    """

    types = [tuple(sorted((int(x) for x in ct), reverse=True)) for ct in cycle_types]
    degree = sum(types[0])
    sizes = [_class_size(ct) for ct in types]
    enumerated = min(range(3), key=lambda i: sizes[i])
    fixed = min(i for i in range(3) if i != enumerated)
    derived = ({0, 1, 2} - {enumerated, fixed}).pop()
    evidence: dict[str, Any] = {
        "passport": {name: list(ct) for name, ct in zip(POINTS, types)},
        "class_sizes": {name: size for name, size in zip(POINTS, sizes)},
        "fixed": POINTS[fixed],
        "enumerated": POINTS[enumerated],
        "cap": cap,
        "method": "fixed representative, Sym(d)-class of the enumerated type, third permutation from the product relation, transitive triples up to simultaneous relabeling (_canonical_labeling)",
    }
    if sizes[enumerated] > cap:
        return {"status": "cap", "count": None, **evidence}
    anchor = _representative(types[fixed])
    identity = _identity(degree)
    forms: set[tuple[Perm, ...]] = set()
    candidates = 0
    for element in _permutations_of_type(types[enumerated], degree):
        triple: list[Perm | None] = [None, None, None]
        triple[fixed] = anchor
        triple[enumerated] = element
        if derived == 0:
            triple[0] = _inverse(_compose(triple[1], triple[2]))  # type: ignore[arg-type]
        elif derived == 1:
            triple[1] = _compose(_inverse(triple[0]), _inverse(triple[2]))  # type: ignore[arg-type]
        else:
            triple[2] = _inverse(_compose(triple[0], triple[1]))  # type: ignore[arg-type]
        full = (triple[0], triple[1], triple[2])
        if _cycle_type(full[derived]) != types[derived]:
            continue
        if not _transitive(full[:2], degree):
            continue
        assert _product(full) == identity
        candidates += 1
        forms.add(_canonical_labeling(full, degree)[0])
    return {"status": "counted", "count": len(forms), "transitive_triples_with_fixed_entry": candidates, **evidence}


# --------------------------------------------------------------------------
# certified continuation of j = P/Q as a cover of the j-line
# --------------------------------------------------------------------------

def _rational(value: Fraction) -> list[int]:
    return [int(value.numerator), int(value.denominator)]


def _real_point(value: Fraction) -> list[list[int]]:
    return [_rational(value), [0, 1]]


def _continuation_request(P: Poly, Q: Poly, degree: int) -> tuple[dict[str, Any], tuple[str, str, str]]:
    """Input for ``run_certified_monodromy`` and the point labels of its branch list (increasing real order)."""

    lead_p = _fraction(P.nth(degree)) if P.degree() == degree else Fraction(0)
    lead_q = _fraction(Q.nth(degree)) if Q.degree() == degree else Fraction(0)
    if lead_p and lead_q and lead_p / lead_q != J_1728:
        j_star = lead_p / lead_q
    else:
        j_star = Fraction(-1)
    unscaled = {"0": 1 / j_star, "1728": 1 / (j_star - J_1728), "inf": Fraction(0)}
    gap = min(abs(unscaled[x] - unscaled[y]) for x in POINTS for y in POINTS if x < y)
    scale = 1 / gap
    branches = sorted(((value * scale, name) for name, value in unscaled.items()), key=lambda item: item[0])
    labels = tuple(name for _value, name in branches)
    low, high = branches[0][0], branches[-1][0]
    base_real = (low + high) / 2
    base_imaginary = (high - low) / 4  # in units of sqrt(23): about 1.2 times the spread
    shifted = P - Rational(j_star.numerator, j_star.denominator) * Q
    scaled_q = Q * Rational(scale.numerator, scale.denominator)
    terms: list[list[Any]] = []
    for (exponent,), coefficient in shifted.terms():
        terms.append([1, int(exponent), [_rational(_fraction(coefficient)), [0, 1]]])
    for (exponent,), coefficient in scaled_q.terms():
        terms.append([0, int(exponent), [_rational(_fraction(coefficient)), [0, 1]]])
    request = {
        "degree": degree,
        "terms": terms,
        "base_point": [_rational(base_real), _rational(base_imaginary)],
        "branches": [_real_point(value) for value, _name in branches],
        "radius": _rational(CERTIFIED_RADIUS),
        "precision_bits": CERTIFIED_PRECISION_BITS,
    }
    return request, (labels[0], labels[1], labels[2])


def _certified_triple(P: Poly, Q: Poly, degree: int, expected: Mapping[str, Sequence[int]], label: str) -> tuple[tuple[Perm, Perm, Perm] | None, VerificationResult | None, dict[str, Any]]:
    """The certified monodromy triple (sigma_0, sigma_1728, sigma_inf) of j = P/Q, or the failure result."""

    request, labels = _continuation_request(P, Q, degree)
    evidence: dict[str, Any] = {
        "route": "certified continuation (run_certified_monodromy, Sage/Arb)",
        "moebius": "u = -s/(j - j*), F(u, t) = u (P - j* Q)(t) + s Q(t)",
        "base_point": request["base_point"],
        "branches": {name: point[0] for name, point in zip(labels, request["branches"])},
        "radius": request["radius"],
        "precision_bits": request["precision_bits"],
    }
    continuation = run_certified_monodromy(request, label=label)
    if continuation.status != VerificationStatus.VERIFIED:
        return None, continuation, evidence
    details = dict(continuation.details or {})
    raw = details.get("permutations")
    if not isinstance(raw, list) or len(raw) != 3:
        return None, unsupported("certified continuation did not return three loop permutations"), evidence
    perms = tuple(tuple(int(x) for x in perm) for perm in raw)
    if any(sorted(perm) != list(range(1, degree + 1)) for perm in perms):
        return None, unsupported("certified continuation returned a malformed permutation"), evidence
    if _product(perms) != _identity(degree):
        return None, unsupported("certified lassos do not compose to the identity; the loop geometry is not the documented one"), evidence
    by_label = dict(zip(labels, perms))
    triple = (by_label["0"], by_label["1728"], by_label["inf"])
    for name, perm in zip(POINTS, triple):
        if list(_cycle_type(perm)) != list(expected[name]):
            return None, unsupported(f"certified loop around {name} has cycle type {list(_cycle_type(perm))}, not the fibre multiplicities {list(expected[name])}"), evidence
    if not _transitive(triple[:2], degree):
        return None, unsupported("certified monodromy is not transitive"), evidence
    evidence["continuation"] = {key: value for key, value in details.items() if key != "permutations"}
    evidence["permutations"] = [list(perm) for perm in triple]
    return triple, None, evidence


# --------------------------------------------------------------------------
# checkpoint 2
# --------------------------------------------------------------------------

def _same_dessin(left: Sequence[Perm], right: Sequence[Perm], degree: int) -> bool:
    return _canonical_labeling(left, degree)[0] == _canonical_labeling(right, degree)[0]


def model_over_q(seed: Sequence[Perm], P: Poly, Q: Poly, spec: GroupSpec) -> VerificationResult:
    if len(seed) != 4:
        return unsupported(
            f"the reduced Hurwitz curve over the j-line is defined for four branch points; the seed has r = {len(seed)}",
            tuple_length=len(seed),
        )
    try:
        action = reduced_braid_action(seed, spec)
    except BraidActionUnsupported as exc:
        return unsupported(f"braid action on the reduced orbit unavailable: {exc}")
    braid = {
        "degree": action.degree,
        "genus": action.genus,
        "cycle_types": action.cycle_types,
        "orbit_inner_classes": action.evidence.get("orbit_inner_classes"),
        "klein_four_orbit_sizes": action.evidence.get("klein_four_orbit_sizes"),
        "cusp_widths": action.evidence.get("cusp_widths"),
        "generators": action.evidence.get("generators"),
        "triple_convention": "(gamma_0^-1, gamma_1728^-1, gamma_inf^-1), product one under function composition",
    }
    if action.genus != 0:
        return not_verified(
            f"the reduced Hurwitz curve has genus {action.genus}; a rational map t -> P(t)/Q(t) is a model of a genus-0 curve only",
            braid_action=braid,
        )
    data = passport(P, Q)
    model: dict[str, Any] = {"degree": data["degree"], "reduced_by_gcd": data["reduced_by"]}
    if data["degree"] != action.degree:
        return not_verified(
            f"j = P/Q has degree {data['degree']} but the reduced Hurwitz curve has degree {action.degree} over the j-line",
            braid_action=braid, model=model,
        )
    model.update({
        "deg_P": data["deg_P"], "deg_Q": data["deg_Q"],
        "multiplicities": data["multiplicities"], "point_at_infinity": data["point_at_infinity"],
    })
    ok, locus = branch_locus(data["P"], data["Q"], data["degree"], data["point_at_infinity"])
    if not ok:
        return not_verified(
            "j = P/Q has branch points outside {0, 1728, infinity}",
            braid_action=braid, model=model, branch_locus=locus,
        )
    expected = action.cycle_types
    for name in POINTS:
        if list(data["multiplicities"][name]) != list(expected[name]):
            return not_verified(
                f"ramification over j = {name} is {data['multiplicities'][name]} but gamma_{name} has cycle type {expected[name]}",
                braid_action=braid, model=model, branch_locus=locus,
            )
    cap = _int_env(ENV_DESSIN_CAP, DEFAULT_DESSIN_CAP)
    dessins = count_dessins([expected[name] for name in POINTS], cap)
    degree = action.degree
    if dessins["status"] == "counted":
        if dessins["count"] == 1:
            return verified(
                message="passport and degree match the braid action and the passport admits a unique dessin",
                braid_action=braid, model=model, branch_locus=locus, dessins=dessins,
                monodromy={"method": "unique dessin for the passport: the monodromy of j and the braid action are the only transitive product-one triple with these cycle types up to relabeling"},
            )
        if dessins["count"] == 0:
            return unsupported(
                "no transitive product-one triple has this passport although j realises it; internal inconsistency",
                braid_action=braid, model=model, branch_locus=locus, dessins=dessins,
            )
        reason = f"the passport admits {dessins['count']} dessins"
    else:
        reason = f"the dessin count is undecided (the enumerated class has {dessins['class_sizes'][dessins['enumerated']]} elements, cap {cap})"
    if degree > CERTIFIED_MAX_DEGREE:
        return unsupported(
            f"{reason}; certified continuation supports degree <= {CERTIFIED_MAX_DEGREE} (the Sage helper's limit) but the cover has degree {degree}",
            braid_action=braid, model=model, branch_locus=locus, dessins=dessins,
        )
    triple, failure, continuation = _certified_triple(data["P"], data["Q"], degree, data["multiplicities"], label=f"milestone-hurwitz-model-{spec.name}")
    if triple is None:
        assert failure is not None
        return unsupported(
            f"{reason}; certified continuation did not identify the monodromy: {failure.message}",
            braid_action=braid, model=model, branch_locus=locus, dessins=dessins, continuation=continuation,
        )
    try:
        same = _same_dessin(triple, action.triple, degree)
    except WitnessError as exc:
        return unsupported(f"{reason}; comparison failed: {exc}", braid_action=braid, model=model, dessins=dessins, continuation=continuation)
    if not same:
        return not_verified(
            f"{reason}; the certified monodromy of j is a different dessin from the braid action",
            braid_action=braid, model=model, branch_locus=locus, dessins=dessins, continuation=continuation,
            braid_triple=[list(perm) for perm in action.triple],
        )
    return verified(
        message=f"{reason}; the certified monodromy of j equals the braid action up to relabeling",
        braid_action=braid, model=model, branch_locus=locus, dessins=dessins, continuation=continuation,
        monodromy={"method": "certified continuation (Sage/Arb) compared with the braid action up to simultaneous relabeling"},
    )


def model_over_q_curve(seed: Sequence[Perm], curve: Mapping[str, Any], j_map: Mapping[str, Any], spec: GroupSpec) -> VerificationResult:
    return unsupported("models of positive genus are not verified in this round")


__all__ = [
    "BraidAction", "BraidActionUnsupported", "CERTIFIED_MAX_DEGREE", "DEFAULT_DESSIN_CAP", "ENV_DESSIN_CAP",
    "branch_locus", "count_dessins", "model_over_q", "model_over_q_curve", "passport", "reduced_braid_action",
]
