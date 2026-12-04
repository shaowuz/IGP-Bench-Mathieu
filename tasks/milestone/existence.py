"""Checkpoint 3: existence of a regular realization along the route. Owner: package X.

Interface (fixed by the foundation):

``existence(seed, route, payload, spec) -> VerificationResult`` with
``route`` in ``tasks.milestone.objects.ROUTES``.  Route ``rigidity``:
``payload`` is ``{}``.  Route ``rigidity_character_table``: ``seed`` is
empty and ``payload`` is ``{"class_labels": [...]}`` (ctbllib class names of
``spec.table_name``); see the section below.  Route ``four_point``: ``payload`` is
``{"P": Poly, "Q": Poly, "point": (num, den)}`` with ``P``, ``Q`` SymPy
polynomials over Q in ``t`` (the checkpoint-2 model ``j = P(t)/Q(t)`` of the
reduced Hurwitz curve) and ``t0 = num/den`` a rational point.  ``verified``
carries ``certified_band=3`` and evidence naming the theorem and every check
with its value; ``not_verified`` names the failing hypothesis; ``unsupported``
names the hypothesis that the implemented finite method could not decide.
The function never raises on well-formed input.

Route ``rigidity`` (r = 3)
--------------------------

Delegates to the O2 logic of ``tasks.generic.hurwitz`` (``_o2``): (a) the
ordered class vector C = (C_1, C_2, C_3) is rigid, |Ni^in(C)| = 1, by
enumeration; (b) every C_i is rational (g_i^k is G-conjugate to g_i for all k
prime to ord g_i); (c) Z(G) = 1.  Then the rigidity theorem (Belyi, Fried,
Matzat, Thompson; Malle-Matzat, Inverse Galois Theory, Ch. I Sec. 4, Basic
Rigidity Theorem, as cited in ``hurwitz.RIGIDITY_THEOREM``) gives a regular
Galois extension of Q(T) with group G and branch classes C.  A failing
hypothesis gives ``not_verified``; an evaluator cap (``IGPBENCH_CLASS_CAP``,
``IGPBENCH_COSET_CAP``, ``IGPBENCH_NIELSEN_HIT_CAP``) gives ``unsupported``.

Route ``rigidity_character_table`` (r >= 3, no seed)
----------------------------------------------------

Delegates to ``tasks.rigidity.verifier.certify(spec.table_name, class_labels)``:
the same Basic Rigidity Theorem, with |Ni^in(C)| = 1 established from the
ctbllib character table alone (Frobenius count n(C), rationality by power
maps, trivial centre, and a union bound over ``Maxes`` for the non-generating
product-one tuples; the exact decision rule is the docstring of
``tasks/rigidity/verifier.py``).  No tuple is enumerated, so the route also
serves groups whose Nielsen class is beyond the enumeration caps.  A group
without a registered ctbllib table gives ``unsupported``.

Route ``four_point`` (r = 4): the theorem implemented
-----------------------------------------------------

Notation.  G = <g_1, ..., g_4> the registered group, C the multiset of the
G-classes of the g_i, O the braid orbit of the seed in Ni^in(C) (unordered
branch points, inner equivalence: ``verifier.braid_orbit``), H_O the
corresponding connected component of the inner Hurwitz space H^in(C) over
the configuration space U_4 of four unordered points, Q'' = <Q_1 Q_3^-1,
(Q_1 Q_2 Q_3)^2> the Klein four group of ``hurwitz.reduced_curve``, and
C_O = O / Q'' -> P^1_j the reduced Hurwitz curve (degree d) with the
checkpoint-2 model j = P(t)/Q(t) over Q.

**Theorem (four-point lifting criterion, as implemented).**  Assume

  (T1) r = 4 and the seed is a product-one generating 4-tuple of G;
  (T2) Z(G) = 1;
  (T3) the class multiset C is kappa-closed: {C_i^k} = {C_i} as multisets
       for every k prime to N = lcm(ord g_i);
  (T4) the model point: t0 in Q with Q(t0) != 0, j0 = P(t0)/Q(t0) not in
       {0, 1728}, and t0 a simple root of P - j0 Q (t0 is not a ramification
       point of j);
  (T5) the component H_O is defined over Q (checkpoint 1,
       ``galois.orbit_over_q``);
  (T6) j = P/Q is a model over Q of C_O -> P^1_j (checkpoint 2,
       ``hurwitz_model.model_over_q``), and the cover C_O -> P^1_j has
       trivial deck group (the centraliser in Sym(d) of the monodromy group
       <gamma_0, gamma_1728, gamma_inf> is trivial), so that every Q-model of
       C_O over P^1_j is Q-isomorphic over P^1_j to the canonical one and
       t0 is a Q-rational point of H_O / PGL_2;
  (T7) Q'' acts freely on O (every Q''-orbit on O has size 4), so the
       stabiliser in PGL_2(Qbar) of every point of H_O over j not in
       {0, 1728} is trivial;
  (T8) some class C_i of C is rational and occurs exactly once in C.

Then there is a G-cover X -> P^1_Q defined over Q whose geometric point lies
in H_O, hence a regular Galois extension of Q(T) with group G and branch
classes C.

Proof (the argument the checks certify).  (i) By (T2) H^in(C) is a fine
moduli space for G-covers of P^1 and the field of moduli of a G-cover is a
field of definition (Fried-Volklein 1991, Debes-Douai 1997, as cited for
exactly this use in IGP-working ``knowledge/strategy.md``, section
"Four-point arithmetic lane", paragraph "Configuration space and Hurwitz
space", and its reference table row 7^(4)).  (ii) The stabiliser in PGL_2 of
a set D of four points with j(D) not in {0, 1728} is the Klein four group
V_4(D) of Mobius transformations inducing the double transpositions of D;
V_4(D) acts on the fibre of H_O over D through Q'' (Bailey-Fried 2002,
Sec. 2, as recorded in ``tasks/generic/hurwitz.py``: "the Klein four group
Q'' acts on O through the double transpositions of the four branch
points"), so a Q''-orbit of size xi on O is a PGL_2-orbit with stabiliser of
order 4/xi.  Under (T8) no double transposition fixes the unique point
carrying C_i, so the stabiliser is trivial; (T7) records the same fact on O.
(iii) Let p in C_O(Q) be the point t0 (well defined by (T5), (T6)) and
p~ in H_O(Qbar) a lift, a G-cover f: X -> P^1 over Qbar.  For sigma in G_Q,
sigma(p~) lies over p, so f^sigma = f o a_sigma for a unique a_sigma in
PGL_2(Qbar); uniqueness gives the cocycle relation, and (a_sigma) defines a
Q-form C of P^1 (a conic) such that the G-cover f': X -> C has field of
moduli Q; by (i) f' is defined over Q.  (iv) The branch cycle lemma
(Malle-Matzat I.4.2 as cited in ``knowledge/strategy.md``; Debes, Hurwitz
spaces and Inverse Galois Theory, Sec. 1.3.1, as quoted in Sz8-working
``qpoint on Sz(8)/refs/cusp-bcl.md`` Sec. 4.2: Galois raises inertia
classes to their chi(tau)^-1 power) applied to f' over Q: the branch point
carrying the rational class C_i of multiplicity one is fixed by G_Q, so
C(Q) is nonempty and C is isomorphic to P^1_Q.  (v) X is geometrically
irreducible, so Q(X)/Q(T) is regular with group G.  (T3) is the necessary
condition of the same lemma; it is checked separately so that a class
vector excluded by the branch cycle lemma is reported ``not_verified``
without the checkpoint-1 enumeration.

What IGP-working does, and what this module takes from it.  IGP-working's
four-point lane (``engine/tool_impl/four_point_*.py``,
``knowledge/strategy.md``, ``skills/four-point-configuration/SKILL.md``)
never passes from a rational point of a reduced Hurwitz curve to a
realization by a theorem: it constructs the cover explicitly (Hensel lifting
and rational recognition of chart coefficients, ``four_point_lift.py``,
``four_point_family.py``) and certifies the explicit family
(``four_point_final_verify.py``).  The only lifting statement in its
documents is Proposition 2.4 of ``knowledge/strategy.md`` (lifting for the
configuration type tau_{2|1|1}: two rational singleton classes at 0 and
infinity, a rational repeated class on a quadratic scheme; "every Q-point of
H^red(C) over j_0 lifts to a G-cover over Q (the two vertical torsors are
isomorphic and the lower one is trivial)"), recorded by
``four_point_problem.configuration_types`` as ``lifting: automatic`` for
t211 and ``check_required`` for the other types.  The theorem above is the
same torsor argument with the trivialisation of the lower torsor replaced by
the forced rational branch point of (T8) (its Lemma 4.1 "forced rational
places" is the same branch-cycle-lemma mechanism); IGP-working checks
Z(G) = 1, N_{S_n}(rho(G)) = rho(G), the G_Q-equivariant class map
c(sigma p) = c(p)^{epsilon(sigma)^-1} (Definition 3.1) and the kappa-fixed
chamber counts (Proposition 3.3/3.6, a real-descent screen that is not
implemented here because it is neither necessary nor sufficient for a
Q-point).  The M23-working notes (``M23-working/docs/orbit_q_rational_point_notes.tex``,
criterion "Acceptable inner lift certificates" (d), principle "Trivial
center is not enough") name Cadoret, Lifting results for rational points on
Hurwitz moduli spaces, Israel J. Math. 164 (2008) 19-59, as the literature
source for the general r = 4 reduced-to-inner lifting criterion; that paper
was not consulted for this module, and no statement number of it is used.
Malle-Matzat, Inverse Galois Theory, Ch. III Sec. 7 and Debes-Fried,
Nonrigid constructions in Galois theory, Pacific J. Math. 163 (1994), were
named by the work package as background and were not consulted (unverified).

Checks and outcomes
-------------------

Each hypothesis is one finite computation; the evidence lists all of them
with their values.

  (T1) length of the seed: ``not_verified`` otherwise.
  (T2) SymPy ``center().order()``: ``not_verified`` when Z(G) != 1.
  (T3) exact, in the generated group with ``hurwitz._GroupTools`` (class
       rationality per entry; conjugacy of g_i^k with the entries for every
       unit k mod N; all-rational vectors are closed without further tests):
       ``not_verified`` with the failing k when the multiset moves,
       ``unsupported`` when a conjugacy test exceeds the evaluator caps.
       When GAP and a ctbllib table are available the classes are also
       named through ``facts_gap_classes`` (fact T4); a disagreement with
       the exact computation gives ``unsupported``.
  (T4) exact SymPy evaluation: ``not_verified`` for j0 in {0, 1728, inf}
       or a multiple root.
  (T5) ``nielsen.enumerate_nielsen_class`` then ``galois.orbit_over_q``:
       their verdict is propagated (``unsupported`` until package G/N land).
  (T6) ``hurwitz_model.model_over_q``: verdict propagated; deck group by
       propagation of a candidate sheet map through the monodromy
       generators (``unsupported`` when nontrivial: the Q-structure of the
       model is then determined only up to twist).
  (T7) ``hurwitz.reduced_curve``: ``klein_four_orbit_sizes`` must be
       {"4": d}; otherwise ``unsupported`` (the PGL_2-stabiliser of the
       point t0 is not identified); braid orbit beyond
       ``IGPBENCH_ORBIT_CAP`` gives ``unsupported``.
  (T8) from the rationality and conjugacy data of (T3): ``unsupported``
       when no rational class has multiplicity one (the conic of step (iii)
       is not known to have a Q-point; configuration types {A,A,B,B} and
       {A,A,A,A}).
"""

from __future__ import annotations

import os
from collections import Counter
from fractions import Fraction
from math import gcd, lcm
from typing import Any, Mapping, Sequence

from sympy import Poly, Rational as SymRational

from igpbench import VerificationResult, VerificationStatus
from igpbench.objects import canonicalize_object
from igpbench.rubric import REFUTED, UNSUPPORTED, VERIFIED
from tasks.common_verifier import gap_available, not_verified, unsupported, verified
from tasks.generic import facts_gap_classes, facts_gap_tables, hurwitz
from tasks.generic.groups import GroupSpec
from tasks.generic.verifier import Perm, _cycle_type, _element_order, _hurwitz_move
from tasks.rigidity import verifier as rigidity_verifier

from . import galois, hurwitz_model, nielsen

FOUR_POINT_THEOREM = (
    "four-point lifting criterion (r = 4): Z(G) = 1, kappa-closed class multiset C, component H_O of the inner "
    "Hurwitz space defined over Q (checkpoint 1), a Q-model of the reduced curve C_O = H_O/PGL_2 -> P^1_j with "
    "trivial deck group (checkpoint 2), the Klein four group Q'' acting freely on O, and a rational class of "
    "multiplicity one in C; then every Q-point of C_O off j in {0, 1728, inf} is the image of a G-cover of P^1_Q "
    "over Q, i.e. a regular Galois extension of Q(T) with group G and branch classes C.  Assembled in the module "
    "docstring of tasks/milestone/existence.py from the fine-moduli and field-of-moduli statements of "
    "Fried-Volklein (1991) and Debes-Douai (1997) as cited in IGP-working knowledge/strategy.md (four-point lane), "
    "the Klein-four description of the PGL_2-stabiliser (Bailey-Fried 2002, via tasks/generic/hurwitz.py) and the "
    "branch cycle lemma"
)

BRANCH_CYCLE_RULE = (
    "branch cycle lemma: sigma in G_Q maps the branch point carrying class C to a point carrying C^(chi(sigma)^-1); "
    "the class multiset of a cover over Q is kappa-closed, and a rational class of multiplicity one is carried by a "
    "G_Q-fixed branch point"
)

HYPOTHESES: tuple[str, ...] = (
    "T1 r = 4", "T2 Z(G) = 1", "T3 kappa-closed class multiset", "T4 point off {0, 1728, inf} and unramified",
    "T5 component H_O defined over Q (checkpoint 1)", "T6 model of C_O over Q with trivial deck group (checkpoint 2)",
    "T7 Klein four group Q'' acts freely on O", "T8 rational class of multiplicity one",
)


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------

def existence(seed: Sequence[Perm], route: str, payload: Mapping[str, Any], spec: GroupSpec) -> VerificationResult:
    """Checkpoint-3 certificate along ``route``; see the module docstring."""

    try:
        perms = tuple(tuple(int(i) for i in p) for p in seed)
        if route == "rigidity":
            return _rigidity(perms, spec)
        if route == "rigidity_character_table":
            return _rigidity_character_table(payload, spec)
        if route == "four_point":
            return _four_point(perms, payload, spec)
    except Exception as exc:  # the contract forbids raising on well-formed input
        return unsupported(f"existence verifier failed on route {route!r}: {type(exc).__name__}: {exc}", route=route)
    return unsupported(f"existence certificate route {route!r} is not implemented", route=route)


# --------------------------------------------------------------------------
# route: rigidity
# --------------------------------------------------------------------------

def _rigidity(perms: tuple[Perm, ...], spec: GroupSpec) -> VerificationResult:
    if len(perms) != 3:
        return not_verified(f"the rigidity route needs three branch cycles; the seed has r = {len(perms)}", route="rigidity", tuple_length=len(perms))
    fact = hurwitz._o2(perms, spec, None)
    evidence: dict[str, Any] = {
        "route": "rigidity",
        "theorem": hurwitz.RIGIDITY_THEOREM,
        "hypotheses": ["|Ni^in(C)| = 1 (rigid ordered class vector)", "every class C_i rational", "Z(G) = 1"],
        "group": spec.name,
        **{k: v for k, v in fact.evidence.items() if k != "theorem"},
    }
    if fact.status == VERIFIED:
        return verified(band=3, message=f"{spec.name}: rigid rational class vector of a group with trivial centre; regular realization over Q(T) by the rigidity theorem", **evidence)
    if fact.status == REFUTED:
        return not_verified(f"rigidity hypothesis fails: {fact.message}", **evidence)
    return unsupported(f"rigidity hypothesis undecided: {fact.message}", **evidence)


# --------------------------------------------------------------------------
# route: rigidity_character_table
# --------------------------------------------------------------------------

def _rigidity_character_table(payload: Mapping[str, Any], spec: GroupSpec) -> VerificationResult:
    route = "rigidity_character_table"
    try:
        labels = rigidity_verifier.parse_labels(list(payload.get("class_labels") or []))
    except Exception as exc:
        return not_verified(f"invalid class_labels for route {route}: {exc}", route=route, group=spec.name)
    table = spec.table_name or facts_gap_tables.table_name(spec)
    if not table:
        return unsupported(f"no ctbllib character table is registered for {spec.name}; route {route} needs one", route=route, group=spec.name, class_labels=labels)
    result = rigidity_verifier.certify(table, labels)
    details = {"route": route, "group": spec.name, **dict(result.details or {})}
    band = 3 if result.status == VerificationStatus.VERIFIED else None
    return VerificationResult(result.status, message=f"{spec.name}: {result.message}", details=details, certified_band=band)


# --------------------------------------------------------------------------
# route: four_point
# --------------------------------------------------------------------------

def _fraction_text(value: Any) -> str:
    fraction = Fraction(int(value.p), int(value.q)) if isinstance(value, SymRational) else Fraction(value)
    return str(fraction.numerator) if fraction.denominator == 1 else f"{fraction.numerator}/{fraction.denominator}"


def _point_checks(p: Poly, q: Poly, num: int, den: int) -> tuple[dict[str, Any], str | None]:
    """(T4): j0 = P(t0)/Q(t0) off {0, 1728, inf} and t0 a simple root of P - j0 Q."""

    if den == 0:
        return {"t0": f"{num}/0"}, "the point has denominator 0"
    t0 = SymRational(num, den)
    evidence: dict[str, Any] = {"t0": _fraction_text(t0)}
    q_value = q.eval(t0)
    if q_value == 0:
        evidence["j0"] = "inf"
        return evidence, "Q(t0) = 0: the point lies over j = infinity (a cusp)"
    j0 = SymRational(p.eval(t0)) / SymRational(q_value)
    evidence["j0"] = _fraction_text(j0)
    if j0 == 0 or j0 == 1728:
        return evidence, f"j0 = {evidence['j0']} is an elliptic point of the j-line; the theorem needs j0 not in {{0, 1728}}"
    fibre = (p - j0 * q).as_poly(p.gens[0], domain="QQ")
    if fibre.is_zero:
        evidence["fibre_multiplicity"] = None
        return evidence, "P - j0 Q is identically zero: j is constant"
    multiplicity = 0
    derivative = fibre
    while derivative.eval(t0) == 0:
        multiplicity += 1
        derivative = derivative.diff(p.gens[0])
        if derivative.is_zero:
            break
    evidence["fibre_multiplicity"] = multiplicity
    if multiplicity != 1:
        return evidence, f"t0 is a ramification point of j: (P - j0 Q) vanishes to order {multiplicity} at t0"
    return evidence, None


def _class_data(perms: tuple[Perm, ...], spec: GroupSpec) -> tuple[dict[str, Any], str | None, str | None]:
    """(T3) and the input of (T8): rationality, conjugacy pattern and kappa-closure of the class multiset.

    Returns ``(evidence, refutation, undecided)``.
    """

    tools = hurwitz._GroupTools(perms, spec)
    orders = [_element_order(_cycle_type(g)) for g in perms]
    rationality = [tools.class_rationality(g) for g in perms]
    cache: dict[tuple[Perm, Perm], bool | None] = {}

    def conjugate(x: Perm, y: Perm) -> bool | None:
        key = (x, y)
        if key not in cache:
            verdict, _method = tools.conjugate(x, y)
            cache[key] = verdict
        return cache[key]

    class_ids: list[int] = []
    representatives: list[int] = []
    for i, g in enumerate(perms):
        found: int | None = None
        for cid, rep_index in enumerate(representatives):
            verdict = conjugate(perms[rep_index], g)
            if verdict is None:
                return {"class_rationality": rationality, "element_orders": orders}, None, f"conjugacy of entries {rep_index + 1} and {i + 1} undecided within the evaluator caps"
            if verdict:
                found = cid
                break
        if found is None:
            found = len(representatives)
            representatives.append(i)
        class_ids.append(found)
    multiplicity = Counter(class_ids)
    entries = [
        {
            "position": i + 1,
            "cycle_type": list(_cycle_type(g)),
            "order": orders[i],
            "class_id": class_ids[i],
            "multiplicity": multiplicity[class_ids[i]],
            "rational": rationality[i]["rational"],
        }
        for i, g in enumerate(perms)
    ]
    modulus = 1
    for order in orders:
        modulus = lcm(modulus, order)
    units = [k for k in range(2, modulus) if gcd(k, modulus) == 1]
    evidence: dict[str, Any] = {
        "entries": entries,
        "class_rationality": rationality,
        "N": modulus,
        "k_tested": units,
        "distinct_classes": len(representatives),
        "method": "conjugacy in the generated group (hurwitz._GroupTools): class of g_i^k located among the entries for every unit k mod N",
    }
    if any(r["rational"] is None for r in rationality):
        return evidence, None, "class rationality undecided within the evaluator caps"
    if all(r["rational"] for r in rationality):
        evidence["kappa_closed"] = True
        evidence["kappa_reason"] = "every class is rational, so C^k = C entrywise for every unit k"
        return evidence, None, None
    base = Counter(class_ids)
    for k in units:
        image: list[int] = []
        for i, g in enumerate(perms):
            power = hurwitz._power(g, k)
            target: int | None = None
            for cid, rep_index in enumerate(representatives):
                verdict = conjugate(perms[rep_index], power)
                if verdict is None:
                    return evidence, None, f"conjugacy of g_{i + 1}^{k} with entry {rep_index + 1} undecided within the evaluator caps"
                if verdict:
                    target = cid
                    break
            if target is None:
                evidence.update({"kappa_closed": False, "failing_k": k, "image_class_ids": image + [None]})
                return evidence, f"k = {k} maps the class of entry {i + 1} outside the class multiset: not kappa-closed", None
            image.append(target)
        if Counter(image) != base:
            evidence.update({"kappa_closed": False, "failing_k": k, "image_class_ids": image})
            return evidence, f"k = {k} maps the class multiset {class_ids} to {image}: not kappa-closed", None
    evidence["kappa_closed"] = True
    evidence["kappa_reason"] = "the position map C_i -> C_i^k permutes the class multiset for every unit k mod N"
    return evidence, None, None


def _gap_class_names(perms: tuple[Perm, ...], spec: GroupSpec) -> dict[str, Any] | None:
    """Optional GAP identification (facts_gap_classes T4): ctbllib class names and its kappa verdict."""

    if facts_gap_classes.table_name(spec) is None or not gap_available():
        return None
    obj = canonicalize_object({"type": "tuple", "value": [spec.permutation_object(p) for p in perms]})
    try:
        extractor, _n3 = facts_gap_classes.make_extractors(spec)
        facts = {fact.id: fact for fact in extractor(obj)}
    except Exception as exc:  # GAP protocol failures are reported, never raised
        return {"status": "unsupported", "message": f"{type(exc).__name__}: {exc}"}
    t4 = facts.get("T4")
    if t4 is None:
        return {"status": "unsupported", "message": "GAP returned no T4 fact"}
    out: dict[str, Any] = {"status": t4.status, "message": t4.message}
    for key in ("table", "class_vector", "failing_k", "image_class_vector", "identification"):
        if key in t4.evidence:
            out[key] = t4.evidence[key]
    return out


def _reduced_action(orbit: hurwitz._BraidOrbit) -> tuple[int, list[list[int]]]:
    """Degree d and the permutations gamma_0, gamma_1728, gamma_inf on O / Q'' (conventions of ``hurwitz.reduced_curve``)."""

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
        stack = [start]
        block_of[start] = blocks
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

    return blocks, [induced(hurwitz._mul(q1, q2)), induced(sh), induced(q2)]


def _deck_group_order(generators: Sequence[Sequence[int]], degree: int) -> int:
    """Order of the centraliser in Sym(degree) of the transitive group <generators>: the deck group of the cover."""

    count = 0
    for image in range(degree):
        phi = {0: image}
        stack = [0]
        consistent = True
        while stack and consistent:
            s = stack.pop()
            for g in generators:
                t, u = g[s], g[phi[s]]
                known = phi.get(t)
                if known is None:
                    phi[t] = u
                    stack.append(t)
                elif known != u:
                    consistent = False
                    break
        if consistent and len(phi) == degree and len(set(phi.values())) == degree:
            count += 1
    return count


def _component_over_q(perms: tuple[Perm, ...], spec: GroupSpec) -> VerificationResult:
    """(T5): checkpoint 1 through packages N and G."""

    cap_text = os.environ.get(nielsen.ENV_CAP)
    cap = int(cap_text) if cap_text and cap_text.isdigit() else None
    try:
        table = nielsen.enumerate_nielsen_class(perms, spec, cap)
    except nielsen.NielsenUnsupported as exc:
        return unsupported(f"Nielsen class not enumerated: {exc}")
    return galois.orbit_over_q(perms, table, spec)


def _four_point(perms: tuple[Perm, ...], payload: Mapping[str, Any], spec: GroupSpec) -> VerificationResult:
    evidence: dict[str, Any] = {"route": "four_point", "theorem": FOUR_POINT_THEOREM, "hypotheses": list(HYPOTHESES), "group": spec.name}
    checks: dict[str, Any] = {}
    evidence["checks"] = checks

    # T1
    checks["T1"] = {"tuple_length": len(perms)}
    if len(perms) != 4:
        return not_verified(f"the four-point route needs four branch cycles; the seed has r = {len(perms)}", **evidence)

    # T4 (cheap and decisive; reported before the group computations)
    try:
        p: Poly = payload["P"]
        q: Poly = payload["Q"]
        num, den = payload["point"]
        point_evidence, point_failure = _point_checks(p, q, int(num), int(den))
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return not_verified(f"four-point payload is malformed: {exc}", **evidence)
    checks["T4"] = point_evidence
    evidence["point"] = point_evidence
    if point_failure is not None:
        return not_verified(f"point hypothesis fails: {point_failure}", **evidence)

    # T2
    tools = hurwitz._GroupTools(perms, spec)
    try:
        centre = int(tools.group.center().order())
    except Exception as exc:
        checks["T2"] = {"centre_order": None}
        return unsupported(f"centre computation failed: {exc}", **evidence)
    checks["T2"] = {"centre_order": centre}
    if centre != 1:
        return not_verified(f"Z(G) has order {centre}; the theorem needs a trivial centre", **evidence)

    # T3 (+ optional GAP naming)
    class_evidence, refutation, undecided = _class_data(perms, spec)
    gap_names = _gap_class_names(perms, spec)
    checks["T3"] = {**class_evidence, "gap": gap_names}
    if refutation is not None:
        if gap_names is not None and gap_names.get("status") == VERIFIED:
            return unsupported(f"exact kappa computation ({refutation}) disagrees with GAP T4 (kappa-closed); not decided", **evidence)
        return not_verified(f"class multiset excluded by the branch cycle lemma: {refutation}", **evidence)
    if undecided is not None:
        # GAP's T4 may settle the closure only when the conjugacy pattern of the entries (needed by T8) was decided.
        if "entries" in class_evidence and gap_names is not None and gap_names.get("status") in (VERIFIED, REFUTED):
            checks["T3"]["decided_by"] = "GAP T4"
            if gap_names["status"] == REFUTED:
                return not_verified(f"class multiset excluded by the branch cycle lemma (GAP T4): {gap_names.get('message')}", **evidence)
        else:
            return unsupported(f"kappa-closure undecided (hypothesis T3): {undecided}", **evidence)
    elif gap_names is not None and gap_names.get("status") == REFUTED:
        return unsupported("exact kappa computation (closed) disagrees with GAP T4 (refuted); not decided", **evidence)
    if gap_names is not None and gap_names.get("class_vector"):
        evidence["class_vector"] = list(gap_names["class_vector"])
    else:
        evidence["class_vector"] = [f"class of order {e['order']}, cycle type {e['cycle_type']}" for e in class_evidence["entries"]]

    # T8 (uses the T3 data; decided before the expensive checks)
    entries = class_evidence["entries"]
    singletons = [e for e in entries if e["rational"] is True and e["multiplicity"] == 1]
    checks["T8"] = {
        "rational_singletons": [e["position"] for e in singletons],
        "multiplicities": [e["multiplicity"] for e in entries],
        "rule": BRANCH_CYCLE_RULE,
    }
    evidence["branch_configuration"] = {
        "forced_rational_branch_points": [
            {"position": e["position"], "class": evidence["class_vector"][e["position"] - 1]} for e in singletons
        ],
        "other_branch_points": "permuted by G_Q compatibly with the class map c(sigma b) = c(b)^(chi(sigma)^-1); no further constraint is needed",
        "rule": BRANCH_CYCLE_RULE,
    }
    if not singletons:
        return unsupported(
            "no rational class of multiplicity one: the conic of the descended cover is not known to have a Q-point "
            f"(multiplicities {[e['multiplicity'] for e in entries]}); hypothesis T8 not checkable from the object",
            **evidence,
        )

    # T7 and the deck group of T6
    try:
        orbit = hurwitz._BraidOrbit(perms, spec)
    except OverflowError as exc:
        checks["T7"] = {"orbit_cap": int(exc.args[0])}
        return unsupported(f"braid orbit exceeds the evaluator cap of {exc.args[0]} inner classes (IGPBENCH_ORBIT_CAP); hypotheses T6/T7 not decided", **evidence)
    try:
        curve = hurwitz.reduced_curve(orbit)
        degree, gammas = _reduced_action(orbit)
    except RuntimeError as exc:
        checks["T7"] = {"orbit_inner_classes": orbit.size}
        return unsupported(f"reduced curve not computed: {exc}", **evidence)
    evidence["reduced_curve"] = {key: curve[key] for key in ("degree", "genus", "orbit_inner_classes", "klein_four_orbit_sizes", "cycles_over_0", "cycles_over_1728", "cycles_over_inf")}
    free = curve["klein_four_orbit_sizes"] == {"4": curve["degree"]}
    checks["T7"] = {"klein_four_orbit_sizes": curve["klein_four_orbit_sizes"], "free": free, "orbit_inner_classes": orbit.size}
    if not free:
        return unsupported(
            f"the Klein four group Q'' does not act freely on O (orbit sizes {curve['klein_four_orbit_sizes']}); "
            "the PGL_2-stabiliser of the point t0 is not identified; hypothesis T7 not decided",
            **evidence,
        )
    deck = _deck_group_order(gammas, degree)
    checks["T6"] = {"degree": degree, "deck_group_order": deck}
    if deck != 1:
        return unsupported(
            f"the cover C_O -> P^1_j has a deck group of order {deck}; the Q-structure of the model is determined only up to twist; hypothesis T6 not decided",
            **evidence,
        )

    # T5: checkpoint 1
    component = _component_over_q(perms, spec)
    checks["T5"] = {"status": component.status.value, "message": component.message, "details": dict(component.details or {})}
    if component.status == VerificationStatus.NOT_VERIFIED:
        return not_verified(f"component H_O is not certified over Q (checkpoint 1): {component.message}", **evidence)
    if component.status != VerificationStatus.VERIFIED:
        return unsupported(f"component H_O defined over Q not decided (checkpoint 1): {component.message}", **evidence)

    # T6: checkpoint 2
    model = hurwitz_model.model_over_q(perms, p, q, spec)
    checks["T6"].update({"status": model.status.value, "message": model.message, "details": dict(model.details or {})})
    if model.status == VerificationStatus.NOT_VERIFIED:
        return not_verified(f"j = P/Q is not a certified model of C_O (checkpoint 2): {model.message}", **evidence)
    if model.status != VerificationStatus.VERIFIED:
        return unsupported(f"model of C_O over Q not decided (checkpoint 2): {model.message}", **evidence)

    evidence["conclusion"] = (
        f"{spec.name} has a regular realization over Q(T) with four branch points and branch classes {evidence['class_vector']}: "
        f"the Q-point t0 = {point_evidence['t0']} of C_O over j0 = {point_evidence['j0']} lifts to a G-cover of P^1_Q"
    )
    return verified(band=3, message=f"{spec.name}: four-point lifting criterion verified at t0 = {point_evidence['t0']}, j0 = {point_evidence['j0']}", **evidence)


__all__ = ["BRANCH_CYCLE_RULE", "FOUR_POINT_THEOREM", "HYPOTHESES", "existence"]
