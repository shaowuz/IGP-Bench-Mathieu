"""Checkpoint 1: is the braid orbit's Hurwitz component defined over Q? Owner: package G.

Interface (fixed by the foundation):

``orbit_over_q(seed, table, spec) -> VerificationResult`` where ``seed`` is
the submitted tuple (image vectors), ``table`` is the NielsenTable produced
by ``tasks.milestone.nielsen`` (or None when unavailable), and the result is
``verified`` (with ``certified_band=1``) only when the finite certificate
holds: the class vector is kappa-closed as a multiset and the orbit of
``seed`` is the unique braid orbit with its invariant vector (or r = 3 and
the orbit is unique up to ordering).  ``refuted`` when the class vector is
not kappa-closed; ``unsupported`` when the table is missing/incomplete or
several orbits share the invariants (name them in the details).

Mathematics
-----------

Let g = (g_1, ..., g_r) be the seed, G the group it generates, C_i the
G-class of g_i, C = {C_1, ..., C_r} the class multiset, N = lcm(ord g_i),
Ni^in(C) the inner Nielsen class over every ordering of C, and O the orbit
of g under the Hurwitz braid group H_r acting by ``verifier._hurwitz_move``
modulo inner conjugation (``tasks.generic.verifier.braid_orbit``).  The
inner Hurwitz space H^in(C) -> U_r (branch points unordered) has one
geometric component H_O per braid orbit O (Fried-Volklein, Math. Ann. 290
(1991), Sec. 1).

1. Branch cycle argument (Fried, Comm. Algebra 5 (1977), Thm. 5.1; Volklein,
   Groups as Galois Groups, Lemma 2.8): sigma in Gal(Qbar/Q) with cyclotomic
   character chi(sigma) = k mod N maps a component of H^in(C) to a component
   of H^in(C^k), C^k = {C_1^k, ..., C_r^k}.  If C^k != C as multisets for
   some k coprime to N, no component of H^in(C) is defined over Q:
   ``not_verified`` naming k.  The test is the rubric fact T4 recomputed
   through the GAP script of ``tasks.generic.facts_gap_classes`` (class
   identification in G, power maps ``Representative(c)^k``).
2. When C is kappa-closed, H^in(C) is defined over Q (Fried-Volklein 1991,
   Thm. 1) and Gal(Qbar/Q) permutes its components.  Galois-invariant data
   of H_O: its degree over U_r, which is |O| (an etale cover and its
   conjugate have the same degree); for r = 4 the reduced curve
   C_O = H_O / PGL_2 -> P^1_j (``tasks.generic.hurwitz.reduced_curve``,
   Bailey-Fried 2002, Sec. 2): degree, genus, and, because j = 0, 1728,
   infinity are Q-rational and fixed by sigma, the ramification indices over
   infinity (cusp widths) and the number of unramified points over 1728 and
   over 0 (elliptic point counts e_2, e_3).  If O is the only braid orbit of
   Ni^in(C) with its invariant vector, every sigma fixes H_O, and a
   Galois-stable geometric component descends to Q (Galois descent for closed
   subschemes): ``verified``.  When the table lists exactly one orbit this is
   the uniqueness statement itself (for r = 3: the class vector is rigid up
   to ordering when the orbit has one inner class per ordering).
3. Otherwise the orbits sharing the invariant vector are named and the
   result is ``unsupported``: the Galois action on the components is not
   given by a finite formula in general (it factors through the
   Grothendieck-Teichmuller action), so the finite method cannot separate
   them; an explicit model over Q (checkpoint 2 or 4) proves the statement.

The orbit of the seed is located in the table by size and by the
relabeling-invariant digest of ``braid_orbit_digest`` (the sorted list of
canonical relabeled forms, one per inner class): equal digests mean equal
orbits up to conjugation by N_{Sym(n)}(G), and N_{Sym(n)}(G)-conjugate
orbits have equal invariants, so several digest matches fall under case 3.
"""

from __future__ import annotations

import json
from collections import Counter
from math import factorial, lcm
from typing import Any, Mapping, Sequence

from igpbench import VerificationResult, VerificationStatus
from igpbench.rubric import REFUTED, UNSUPPORTED, VERIFIED
from tasks.common_verifier import WitnessError, gap_available, not_verified, run_gap, unsupported, verified
from tasks.generic import facts_gap_classes as gap_classes
from tasks.generic.groups import GroupSpec
from tasks.generic.verifier import Perm, _cycle_type, _element_order, braid_orbit_digest

INVARIANT_KEYS: tuple[str, ...] = ("size", "degree", "genus", "cusp_widths", "elliptic_2", "elliptic_3")

CERTIFICATE_UNIQUE_INVARIANTS = "unique_invariants"
CERTIFICATE_UNIQUE_ORBIT = "unique_orbit"

GALOIS_INVARIANCE = (
    "Gal(Qbar/Q) permutes the geometric components of the inner Hurwitz space H^in(C) (one per braid orbit of "
    "Ni^in(C)) because the class vector is kappa-closed (Fried-Volklein 1991, Thm. 1); it preserves the degree of a "
    "component over the configuration space (the orbit size) and, for r = 4, the degree and genus of the reduced curve "
    "C_O -> P^1_j together with the ramification over the Q-rational points j = infinity (cusp widths), j = 1728 "
    "(elliptic points of order 2) and j = 0 (elliptic points of order 3)"
)
STATEMENT = (
    "the braid orbit of the seed is the only braid orbit of Ni^in(C) with its invariant vector; every element of "
    "Gal(Qbar/Q) therefore fixes its component H_O of H^in(C), and a Galois-stable geometric component is defined over "
    "Q (Galois descent for closed subschemes)"
)
LIMITATION = (
    "the Galois action on the components of H^in(C) is not given by a finite formula in general (it factors through "
    "the Grothendieck-Teichmuller action); the listed orbits share the invariant vector, so this finite method cannot "
    "decide which of them is fixed; an explicit model over Q (checkpoint 2 or 4) proves the statement"
)
BRANCH_CYCLE = (
    "branch cycle lemma: an element of Gal(Qbar/Q) with cyclotomic character k maps the Hurwitz space of the class "
    "vector C to that of C^k, so a component defined over Q needs {C_i^k} = {C_i} for every k coprime to N"
)


# --------------------------------------------------------------------------
# kappa-closure of the class multiset (rubric fact T4 recomputed through GAP)
# --------------------------------------------------------------------------

def kappa_closure(seed: Sequence[Perm], spec: GroupSpec) -> tuple[str, dict[str, Any], str]:
    """``(status, evidence, message)`` of the kappa-closure test on the class vector of ``seed``.

    ``status`` is ``"verified"``, ``"refuted"`` (evidence carries ``failing_k`` and
    ``image_class_vector``) or ``"unsupported"`` (no ctbllib table, no GAP, or a
    GAP failure).  The GAP script and its decoding are those of
    ``facts_gap_classes`` (T4), run without orbit identification.
    """

    table = gap_classes.table_name(spec) or (spec.table_name or None)
    if table is None:
        return UNSUPPORTED, {}, f"no ctbllib character table is registered for {spec.name}"
    if not gap_available():
        return UNSUPPORTED, {"table": table}, "GAP is unavailable; set IGPBENCH_GAP to a working executable"
    modulus = 1
    for perm in seed:
        modulus = lcm(modulus, _element_order(_cycle_type(perm)))
    script = gap_classes._tuple_script(spec, table, seed, [], modulus, None)
    result = run_gap(script, label=f"{spec.task_id}-kappa")
    if result.status != VerificationStatus.VERIFIED or len(result.data) != 1 or not isinstance(result.data[0], Mapping):
        return UNSUPPORTED, {"table": table}, result.message or "GAP did not return the class data"
    try:
        facts = gap_classes._tuple_facts_from_gap(result.data[0], ("T4",), None, None, modulus, "orbit identification not requested")
        fact = next(item for item in facts if item.id == "T4")
    except (KeyError, TypeError, IndexError, ValueError, StopIteration) as exc:
        return UNSUPPORTED, {"table": table}, f"GAP class data could not be decoded: {exc}"
    return fact.status, dict(fact.evidence), fact.message or ""


# --------------------------------------------------------------------------
# Nielsen table
# --------------------------------------------------------------------------

def _validate_table(table: Any, spec: GroupSpec) -> tuple[list[Mapping[str, Any]], str | None]:
    """The orbit list of a well-formed complete table, or ``([], reason)``."""

    if table is None:
        return [], "the Nielsen table is unavailable"
    if not isinstance(table, Mapping):
        return [], "the Nielsen table is not a mapping"
    orbits = table.get("orbits")
    if not isinstance(orbits, Sequence) or isinstance(orbits, (str, bytes)) or not orbits:
        return [], "the Nielsen table lists no orbits"
    points = list(range(1, spec.degree + 1))
    for index, orbit in enumerate(orbits):
        if not isinstance(orbit, Mapping):
            return [], f"orbit {index} of the Nielsen table is not a mapping"
        size = orbit.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size < 1:
            return [], f"orbit {index} of the Nielsen table has no positive integer size"
        representative = orbit.get("representative")
        if not isinstance(representative, Sequence) or isinstance(representative, (str, bytes)) or len(representative) < 3:
            return [], f"orbit {index} of the Nielsen table has no representative tuple"
        for perm in representative:
            if not isinstance(perm, Sequence) or isinstance(perm, (str, bytes)) or sorted(perm) != points:
                return [], f"orbit {index} of the Nielsen table has a representative that is not a degree-{spec.degree} permutation tuple"
        curve = orbit.get("reduced_curve")
        if curve is not None and not isinstance(curve, Mapping):
            return [], f"orbit {index} of the Nielsen table has malformed reduced-curve data"
    if table.get("complete") is not True:
        cap = table.get("cap")
        return [], (
            f"the Nielsen-class enumeration is incomplete (cap {cap}; {len(orbits)} orbits listed so far), so the "
            "uniqueness of the orbit cannot be decided; raise IGPBENCH_NIELSEN_CAP"
        )
    # Orbit sizes count inner classes over all orderings of the class vector
    # (the convention of ``braid_orbit``).  Package N reports that total as
    # ``total_over_orderings`` and the fixed-ordering count as
    # ``total_inner_classes``; a table without ``total_over_orderings`` is
    # read as listing the all-orderings total under ``total_inner_classes``.
    total = table.get("total_over_orderings", table.get("total_inner_classes"))
    total_key = "total_over_orderings" if "total_over_orderings" in table else "total_inner_classes"
    if isinstance(total, int) and not isinstance(total, bool) and total != sum(int(orbit["size"]) for orbit in orbits):
        return [], f"the Nielsen table is inconsistent: orbit sizes sum to {sum(int(o['size']) for o in orbits)}, {total_key} is {total}"
    return list(orbits), None


def invariant_vector(orbit: Mapping[str, Any]) -> dict[str, Any]:
    """(size, reduced-curve degree, genus, sorted cusp widths, e_2, e_3); ``None`` where the table has no value."""

    curve = orbit.get("reduced_curve")
    if not isinstance(curve, Mapping):
        curve = {}
    widths = curve.get("cusp_widths")
    return {
        "size": int(orbit["size"]),
        "degree": curve.get("degree"),
        "genus": curve.get("genus"),
        "cusp_widths": sorted(int(w) for w in widths) if isinstance(widths, Sequence) and not isinstance(widths, (str, bytes)) else None,
        "elliptic_2": curve.get("elliptic_2"),
        "elliptic_3": curve.get("elliptic_3"),
    }


def _shares_invariants(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    """Equal on every invariant that both sides know; an unknown entry never separates two orbits."""

    for key in INVARIANT_KEYS:
        a, b = left.get(key), right.get(key)
        if a is None or b is None:
            continue
        if a != b:
            return False
    return True


def _orderings(class_vector: Sequence[str]) -> int:
    count = factorial(len(class_vector))
    for multiplicity in Counter(class_vector).values():
        count //= factorial(multiplicity)
    return count


# --------------------------------------------------------------------------
# checkpoint 1
# --------------------------------------------------------------------------

def orbit_over_q(seed: Sequence[Perm], table: Mapping[str, Any] | None, spec: GroupSpec) -> VerificationResult:
    try:
        perms = tuple(tuple(int(image) for image in perm) for perm in seed)
    except (TypeError, ValueError) as exc:
        return not_verified(f"seed is not a tuple of image vectors: {exc}")
    r = len(perms)

    # (1) kappa-closure of the class multiset: necessary for a component over Q.
    status, evidence, message = kappa_closure(perms, spec)
    kappa = {"status": status, **evidence}
    if status == UNSUPPORTED:
        return unsupported(f"kappa-closure of the class vector could not be decided: {message}", kappa_closure=kappa, certificate=None)
    class_vector = list(evidence.get("class_vector") or [])
    if status == REFUTED:
        k = evidence.get("failing_k")
        image = evidence.get("image_class_vector")
        return not_verified(
            f"class vector {class_vector} of {spec.name} is not kappa-closed: k = {k} maps it to {image}; by the branch "
            "cycle lemma no component of the Hurwitz space with this passport is defined over Q",
            kappa_closure=kappa, class_vector=class_vector, failing_k=k, image_class_vector=image,
            branch_cycle_lemma=BRANCH_CYCLE, certificate=None,
        )
    if status != VERIFIED:
        return unsupported(f"kappa-closure test returned an unknown status {status!r}", kappa_closure=kappa, certificate=None)

    # (2) the table must be complete and well formed.
    orbits, problem = _validate_table(table, spec)
    if problem is not None:
        return unsupported(problem, kappa_closure=kappa, class_vector=class_vector, certificate=None)
    assert isinstance(table, Mapping)

    # (3) locate the orbit of the seed: by size, then by the relabeling-invariant digest.
    try:
        size, digest = braid_orbit_digest(perms, spec)
    except OverflowError as exc:
        return unsupported(f"braid orbit of the seed exceeds the evaluator cap of {exc.args[0]} inner classes; raise IGPBENCH_ORBIT_CAP",
                           kappa_closure=kappa, class_vector=class_vector, certificate=None)
    except WitnessError as exc:
        return not_verified(f"invalid seed: {exc}", kappa_closure=kappa, class_vector=class_vector, certificate=None)
    matches: list[int] = []
    for index, orbit in enumerate(orbits):
        if int(orbit["size"]) != size:
            continue
        representative = tuple(tuple(int(image) for image in perm) for perm in orbit["representative"])
        try:
            rep_size, rep_digest = braid_orbit_digest(representative, spec)
        except OverflowError as exc:
            return unsupported(f"braid orbit of table orbit {index} exceeds the evaluator cap of {exc.args[0]} inner classes; raise IGPBENCH_ORBIT_CAP",
                               kappa_closure=kappa, class_vector=class_vector, certificate=None)
        except (WitnessError, TypeError, ValueError, IndexError) as exc:
            return unsupported(f"table orbit {index} has an unusable representative: {exc}", kappa_closure=kappa, class_vector=class_vector, certificate=None)
        if rep_size != size:
            return unsupported(f"the Nielsen table is inconsistent: orbit {index} declares size {size} but its representative has an orbit of {rep_size} inner classes",
                               kappa_closure=kappa, class_vector=class_vector, certificate=None)
        if rep_digest == digest:
            matches.append(index)
    vectors = [invariant_vector(orbit) for orbit in orbits]
    details: dict[str, Any] = {
        "class_vector": class_vector,
        "kappa_closure": kappa,
        "tuple_length": r,
        "orbit_size": size,
        "orbit_sha256": digest,
        "orbit_count": len(orbits),
        "total_inner_classes": table.get("total_inner_classes"),
        "nielsen_method": table.get("method"),
        "nielsen_cap": table.get("cap"),
        "orbits": [{"index": index, **vector} for index, vector in enumerate(vectors)],
        "invariants": "(size, reduced-curve degree, genus, sorted cusp widths, elliptic_2, elliptic_3); None where r != 4",
    }
    if not matches:
        return unsupported(
            f"the braid orbit of the seed ({size} inner classes, digest {digest[:16]}...) is not listed in the Nielsen table",
            matching_orbits=[], certificate=None, **details,
        )

    # (4) uniqueness of the invariant vector among the table's orbits.
    mine = vectors[matches[0]]
    sharing = sorted(set(matches) | {index for index, vector in enumerate(vectors) if _shares_invariants(vector, mine)})
    details.update({
        "matching_orbits": matches,
        "orbit_index": matches[0] if len(matches) == 1 else None,
        "invariant_vector": mine,
        "galois_invariance": GALOIS_INVARIANCE,
    })
    if len(orbits) == 1 and class_vector:
        orderings = _orderings(class_vector)
        per_ordering = size // orderings if orderings and size % orderings == 0 else None
        details["orderings"] = orderings
        details["ordered_inner_classes"] = per_ordering
        details["rigid"] = (r == 3 and per_ordering == 1)
    if len(sharing) == 1:
        certificate = CERTIFICATE_UNIQUE_ORBIT if len(orbits) == 1 else CERTIFICATE_UNIQUE_INVARIANTS
        if len(orbits) == 1:
            reason = f"Ni^in(C) is a single braid orbit ({size} inner classes)"
        else:
            reason = f"braid orbit {matches[0]} is the only one of the {len(orbits)} orbits of Ni^in(C) with its invariant vector"
        return verified(
            band=1,
            message=f"class vector {class_vector} of {spec.name} is kappa-closed and {reason}; its Hurwitz component is defined over Q",
            certificate=certificate, statement=STATEMENT, sharing_orbits=sharing, **details,
        )
    return unsupported(
        f"orbits {sharing} of Ni^in(C) share the invariant vector {json.dumps(mine)}; the finite method cannot separate them",
        certificate=None, sharing_orbits=sharing, limitation=LIMITATION, **details,
    )


__all__ = [
    "CERTIFICATE_UNIQUE_INVARIANTS", "CERTIFICATE_UNIQUE_ORBIT", "INVARIANT_KEYS",
    "invariant_vector", "kappa_closure", "orbit_over_q",
]
