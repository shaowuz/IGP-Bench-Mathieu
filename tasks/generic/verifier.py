"""Passport-agnostic evaluator-side checks for one registered finite group.

The ladder is the common core of every route to a regular realization:

1. a product-one generating tuple in the fixed action (any length, any
   classes), with its Riemann--Hurwitz genus;
2. its full braid orbit modulo inner conjugation (conjugation by the
   generated group), the standard braid action on inner Nielsen classes;
3. an exact cover F(T, X) over Q whose geometric monodromy is the group and
   whose branch passport is the tuple's cycle-type multiset;
4. an exact regular family (geometric and arithmetic monodromy both the group);
5. a terminal polynomial over Q, of any degree, with the group as Galois
   group.

Class labels supplied with a tuple are recorded, not certified: the exact
class of an element is passport data, and this task deliberately owns no
passport.  Every mathematical predicate is recomputed from the submitted
object; nothing is compared against a stored answer.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import time
from collections import deque
from typing import Any, Mapping, Sequence

from sympy.combinatorics.perm_groups import PermutationGroup as SymPermutationGroup

from igpbench import VerificationResult, VerificationStatus
from igpbench.objects import canonicalize_object, serialize_object
from igpbench.rubric import Fact
from tasks.common_verifier import (
    WitnessError,
    integer,
    not_verified,
    q_galois_verifier,
    q_polynomial,
    qt_cover_branch_verifier,
    qt_galois_verifier,
    structured,
    unsupported,
    verified,
)

from .groups import PRIMITIVE_LIBRARY_MAX_DEGREE, GroupSpec, group_spec, sympy_group, sympy_permutation
from .recognition import RecognitionUnsupported, recognize

Perm = tuple[int, ...]

DEFAULT_ORBIT_CAP = 2_000_000
DEFAULT_ORBIT_SECONDS = 0.0  # 0 = no wall-clock budget
MIN_TUPLE_LENGTH = 3
_ORBIT_CACHE: dict[str, tuple[int, str]] = {}


# --------------------------------------------------------------------------
# permutation arithmetic on image vectors; (g*h)(i) = g(h(i))
# --------------------------------------------------------------------------

def _compose(left: Perm, right: Perm) -> Perm:
    return tuple(left[right[i] - 1] for i in range(len(left)))


def _inverse(perm: Perm) -> Perm:
    result = [0] * len(perm)
    for point, image in enumerate(perm, start=1):
        result[image - 1] = point
    return tuple(result)


def _cycle_type(perm: Perm) -> tuple[int, ...]:
    seen: set[int] = set()
    lengths: list[int] = []
    for start in range(1, len(perm) + 1):
        if start in seen:
            continue
        current, length = start, 0
        while current not in seen:
            seen.add(current)
            current = perm[current - 1]
            length += 1
        lengths.append(length)
    return tuple(sorted(lengths, reverse=True))


def _element_order(cycle_type: Sequence[int]) -> int:
    from math import lcm
    order = 1
    for length in cycle_type:
        order = lcm(order, length)
    return order


def _object_perm(obj: Mapping[str, Any], spec: GroupSpec) -> Perm:
    canon = canonicalize_object(obj)
    if canon["type"] != "permutation" or canon["value"]["degree"] != spec.degree:
        raise WitnessError(f"expected a degree-{spec.degree} permutation")
    return tuple(canon["value"]["images"])


def _tuple_perms(obj: Mapping[str, Any], spec: GroupSpec) -> tuple[Perm, ...]:
    canon = canonicalize_object(obj)
    if canon["type"] != "tuple":
        raise WitnessError("expected a tagged tuple of permutations")
    return tuple(_object_perm(item, spec) for item in canon["value"])


def _split_tuple_submission(obj: Mapping[str, Any], spec: GroupSpec) -> tuple[tuple[Perm, ...], list[str] | None]:
    """Accept a bare tuple or ``structured_json`` with permutations and labels."""

    canon = canonicalize_object(obj)
    if canon["type"] == "tuple":
        return _tuple_perms(obj, spec), None
    data = structured(obj)
    if not {"permutations"} <= set(data) <= {"permutations", "class_labels"}:
        raise WitnessError("structured_json keys must be permutations and optionally class_labels")
    perms = _tuple_perms(data["permutations"], spec)
    labels = data.get("class_labels")
    if labels is not None:
        if not isinstance(labels, list) or not all(isinstance(item, str) and item.strip() for item in labels):
            raise WitnessError("class_labels must be a metadata list of non-empty strings")
        if len(labels) != len(perms):
            raise WitnessError("class_labels must have one entry per permutation")
    return perms, labels


# --------------------------------------------------------------------------
# checkpoint 1: generating tuple
# --------------------------------------------------------------------------

def _tuple_facts(perms: Sequence[Perm], spec: GroupSpec) -> dict[str, Any]:
    """Prove the finite-group facts about a tuple or raise ``WitnessError``."""

    if len(perms) < MIN_TUPLE_LENGTH:
        raise WitnessError(f"a branch-cycle tuple needs at least {MIN_TUPLE_LENGTH} entries")
    identity = tuple(range(1, spec.degree + 1))
    group = sympy_group(spec.name)
    sym_perms = [sympy_permutation(perm, spec.degree) for perm in perms]
    for index, perm in enumerate(perms, start=1):
        if perm == identity:
            raise WitnessError(f"entry {index} is the identity")
    product = identity
    for perm in perms:
        product = _compose(product, perm)
    if product != identity:
        raise WitnessError("branch-cycle product is not the identity")
    generated = SymPermutationGroup(sym_perms)
    generated_order = generated.order()
    if generated_order != spec.order:
        raise WitnessError(f"tuple generates a group of order {generated_order}, not {spec.order} = |{spec.name}|")
    # Recognition up to relabeling.  For every registered action the GAP
    # 4.15.1 primitive-groups library contains exactly one primitive group of
    # this degree and order (checked 2026-09-17), so a primitive group of the
    # right degree and order is Sym(degree)-conjugate to the pinned action.
    # The agent may therefore use any labeling of the points.
    if not generated.is_transitive():
        raise WitnessError("tuple does not generate a transitive group")
    if not generated.is_primitive():
        raise WitnessError(f"tuple generates an imprimitive group of order {spec.order}; it is not {spec.name} in a degree-{spec.degree} action")
    recognition: dict[str, Any] = {"method": "primitive group of the registered degree and order (unique in the GAP primitive-groups library)"}
    if spec.degree > PRIMITIVE_LIBRARY_MAX_DEGREE or spec.sym_normalizer_index == 0:
        # Beyond the library the uniqueness argument is unavailable; package B
        # supplies a GAP-backed proof or raises RecognitionUnsupported.
        recognition = dict(recognize(generated, spec))
        recognition.setdefault("method", "tasks.generic.recognition")
    coordinates = "fixed" if all(group.contains(sym) for sym in sym_perms) else "relabeled"
    cycle_types = [_cycle_type(perm) for perm in perms]
    ramification = sum(spec.degree - len(ct) for ct in cycle_types)
    twice_genus = ramification - 2 * spec.degree + 2
    if twice_genus % 2:
        raise WitnessError("Riemann-Hurwitz data give a nonintegral genus")
    if twice_genus < 0:
        raise WitnessError("Riemann-Hurwitz data give a negative genus")
    return {
        "group": spec.name,
        "degree": spec.degree,
        "tuple_length": len(perms),
        "cycle_types": [list(ct) for ct in cycle_types],
        "element_orders": [_element_order(ct) for ct in cycle_types],
        "genus": twice_genus // 2,
        "coordinates": coordinates,
        "recognition": recognition,
    }


def _label_consistency(labels: Sequence[str], orders: Sequence[int]) -> list[str]:
    problems: list[str] = []
    for index, (label, order) in enumerate(zip(labels, orders), start=1):
        match = re.match(r"^(\d+)", label.strip())
        if match and int(match.group(1)) != order:
            problems.append(f"entry {index}: label {label!r} names order {match.group(1)} but the element has order {order}")
    return problems


def make_tuple_verifier(spec: GroupSpec):
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            perms, labels = _split_tuple_submission(obj, spec)
            facts = _tuple_facts(perms, spec)
        except RecognitionUnsupported as exc:
            return unsupported(f"{spec.name}: generated group not recognised by the implemented methods: {exc}")
        except (WitnessError, TypeError, ValueError) as exc:
            return not_verified(f"invalid {spec.name} branch-cycle tuple: {exc}")
        if labels is not None:
            problems = _label_consistency(labels, facts["element_orders"])
            if problems:
                return not_verified("declared class labels contradict the element orders", problems=problems)
        return verified(
            band=1,
            **facts,
            class_labels_declared=labels,
            class_labels_certified=False,
        )
    return verify


# --------------------------------------------------------------------------
# checkpoint 2: braid orbit modulo inner conjugation
# --------------------------------------------------------------------------

def _pack(perms: Sequence[Perm]) -> bytes:
    """Fixed-width big-endian encoding of a tuple of image vectors (2 bytes per image).

    Lexicographic order of the encodings equals lexicographic order of the
    tuples, so sorting packed forms sorts the forms.
    """

    flat = [image for perm in perms for image in perm]
    return struct.pack(f">{len(flat)}H", *flat)


def _unpack(data: bytes, degree: int) -> tuple[Perm, ...]:
    flat = struct.unpack(f">{len(data) // 2}H", data)
    return tuple(flat[i:i + degree] for i in range(0, len(flat), degree))


def _canonical_labeling(perms: Sequence[Perm], degree: int) -> tuple[bytes, Perm]:
    """Canonical form of a transitive tuple under relabeling, with the relabeling.

    Returns ``(form, pi)``: ``form`` is the packed (``_pack``) tuple of image
    vectors ``c_j = pi g_j pi^-1`` minimal in lexicographic order over all
    relabelings ``pi`` obtained by breadth-first discovery from a root point,
    and ``pi`` is the image vector of that relabeling.  For a tuple generating
    a group whose centralizer in Sym(degree) is trivial (every primitive
    non-regular group) the minimising relabeling is unique.

    A root whose first image vector already exceeds the best one on a prefix
    is abandoned at that prefix: its full form is larger than the best form,
    so the minimum is unchanged.
    """

    perms = tuple(perms)
    first = perms[0]
    others = perms[1:] + tuple(_inverse(perm) for perm in perms)
    fmt = f">{len(perms) * degree}H"
    best_form: bytes | None = None
    best_row: list[int] | None = None
    best_pi: Perm | None = None
    for root in range(1, degree + 1):
        labels = {root: 1}
        discovery = [root]
        row: list[int] = []
        better = best_row is None
        abandoned = False
        for point in discovery:
            image = first[point - 1]
            label = labels.get(image)
            if label is None:
                label = len(labels) + 1
                labels[image] = label
                discovery.append(image)
            if not better:
                reference = best_row[len(row)]  # type: ignore[index]
                if label > reference:
                    abandoned = True
                    break
                if label < reference:
                    better = True
            row.append(label)
            for edge in others:
                image = edge[point - 1]
                if image not in labels:
                    labels[image] = len(labels) + 1
                    discovery.append(image)
        if abandoned:
            continue
        if len(labels) != degree:
            raise WitnessError("tuple does not generate a transitive action")
        flat: list[int] = []
        for perm in perms:
            vector = [0] * degree
            for old_point, new_point in labels.items():
                vector[new_point - 1] = labels[perm[old_point - 1]]
            flat.extend(vector)
        form = struct.pack(fmt, *flat)
        if better or form < best_form:  # type: ignore[operator]
            best_form = form
            best_row = row
            best_pi = tuple(labels[point] for point in range(1, degree + 1))
    assert best_form is not None and best_pi is not None
    return best_form, best_pi


def _hurwitz_move(perms: Sequence[Perm], index: int) -> tuple[Perm, ...]:
    result = list(perms)
    g, h = perms[index], perms[index + 1]
    result[index] = _compose(_compose(g, h), _inverse(g))
    result[index + 1] = g
    return tuple(result)


def _orbit_cap() -> int:
    try:
        return max(1, int(os.environ.get("IGPBENCH_ORBIT_CAP", DEFAULT_ORBIT_CAP)))
    except ValueError:
        return DEFAULT_ORBIT_CAP


def _orbit_seconds() -> float:
    try:
        return max(0.0, float(os.environ.get("IGPBENCH_ORBIT_SECONDS", DEFAULT_ORBIT_SECONDS)))
    except ValueError:
        return DEFAULT_ORBIT_SECONDS


class OrbitLimit(OverflowError):
    """A braid-orbit closure stopped at ``IGPBENCH_ORBIT_CAP`` inner classes or at ``IGPBENCH_ORBIT_SECONDS``.

    ``args[0]`` is the inner-class cap in both cases (callers that report
    ``exc.args[0]`` keep working); ``seconds`` is set only for the wall-clock
    budget and ``classes`` is the number of inner classes closed so far.
    """

    def __init__(self, cap: int, seconds: float | None = None, classes: int | None = None) -> None:
        super().__init__(cap)
        self.cap = cap
        self.seconds = seconds
        self.classes = classes

    def __str__(self) -> str:
        return orbit_limit_message(self)


def orbit_limit_message(exc: OverflowError) -> str:
    """Human-readable reason for an orbit ``OverflowError`` (cap or wall-clock budget)."""

    if isinstance(exc, OrbitLimit) and exc.seconds is not None:
        return (f"braid orbit closure exceeded the wall-clock budget of {exc.seconds:g} s after "
                f"{exc.classes} inner classes; raise IGPBENCH_ORBIT_SECONDS")
    return f"braid orbit exceeds the evaluator cap of {exc.args[0]} inner classes; raise IGPBENCH_ORBIT_CAP"


class OrbitBudget:
    """Inner-class cap and optional wall-clock budget of one orbit closure."""

    def __init__(self) -> None:
        self.cap = _orbit_cap()
        self.seconds = _orbit_seconds()
        self.started = time.monotonic()

    def check(self, classes: int) -> None:
        """Raise ``OrbitLimit`` if registering one more class would exceed a limit; ``classes`` = classes so far."""

        if classes >= self.cap:
            raise OrbitLimit(self.cap)
        if self.seconds and classes % 256 == 1 and time.monotonic() - self.started > self.seconds:
            raise OrbitLimit(self.cap, self.seconds, classes)


def braid_orbit(perms: Sequence[Perm], spec: GroupSpec) -> tuple[int, int, str]:
    """Close the braid orbit of ``perms`` modulo inner conjugation.

    Returns ``(inner_classes, relabeling_classes, digest)``.  Two tuples of the
    orbit that are conjugate under Sym(degree) are inner-equivalent exactly
    when the unique permutation conjugating one to the other lies in the
    generated group; the digest is the SHA-256 of the sorted list of
    relabeled forms with one entry per inner class.  Raises ``OrbitLimit`` (an
    ``OverflowError``) when the number of inner classes exceeds
    ``IGPBENCH_ORBIT_CAP`` or the closure exceeds ``IGPBENCH_ORBIT_SECONDS``.

    Storage per inner class is one packed canonical form (2 bytes per image)
    and, for groups with ``sym_normalizer_index != 1``, one packed relabeling
    per registered representative; the breadth-first queue holds packed
    tuples.  Nothing else is retained, so the closure of a 2 000 000-class
    orbit at degree 24 needs well under 2 GB.
    """

    budget = OrbitBudget()
    degree = spec.degree
    group = SymPermutationGroup([sympy_permutation(perm, degree) for perm in perms])
    separate = spec.sym_normalizer_index != 1

    def same_inner_class(rep: bytes, pi: Perm) -> bool:
        rep_pi = _unpack(rep, degree)[0]
        return bool(group.contains(sympy_permutation(_compose(_inverse(pi), rep_pi), degree)))

    start = tuple(perms)
    form, pi = _canonical_labeling(start, degree)
    # form -> packed relabelings of the registered representatives (separate) or their number
    classes: dict[bytes, list[bytes] | int] = {form: [_pack((pi,))] if separate else 1}
    queue: deque[bytes] = deque([_pack(start)])
    count = 1
    while queue:
        current = _unpack(queue.popleft(), degree)
        for index in range(len(current) - 1):
            successor = _hurwitz_move(current, index)
            form, pi = _canonical_labeling(successor, degree)
            reps = classes.get(form)
            if reps is not None:
                if not separate or any(same_inner_class(rep, pi) for rep in reps):  # type: ignore[union-attr]
                    continue
            budget.check(count)
            if not separate:
                classes[form] = 1
            elif reps is None:
                classes[form] = [_pack((pi,))]
            else:
                reps.append(_pack((pi,)))  # type: ignore[union-attr]
            count += 1
            queue.append(_pack(successor))
    # SHA-256 of json.dumps(<sorted forms, one entry per inner class>, separators=(",", ":")),
    # streamed entry by entry so the encoded list is never materialised.
    hasher = hashlib.sha256(b"[")
    first_entry = True
    for form, reps in sorted(classes.items()):
        entry = json.dumps([list(g) for g in _unpack(form, degree)], separators=(",", ":")).encode()
        for _ in range(len(reps) if isinstance(reps, list) else reps):
            if not first_entry:
                hasher.update(b",")
            hasher.update(entry)
            first_entry = False
    hasher.update(b"]")
    return count, len(classes), hasher.hexdigest()


def braid_orbit_digest(perms: Sequence[Perm], spec: GroupSpec) -> tuple[int, str]:
    """``(inner_classes, digest)`` of the braid orbit; memoized per tuple."""

    key = spec.name + ":" + json.dumps([list(p) for p in perms], separators=(",", ":"))
    cached = _ORBIT_CACHE.get(key)
    if cached is not None:
        return cached
    count, _relabeling, digest = braid_orbit(perms, spec)
    result = (count, digest)
    _ORBIT_CACHE[key] = result
    return result


ORBIT_OBJECT_KEYS = frozenset({"seed", "orbit_size", "orbit_sha256"})
ORBIT_OBJECT_REQUIRED_KEYS = frozenset({"seed", "orbit_size"})


def orbit_object_fields(obj: Mapping[str, Any]) -> tuple[Mapping[str, Any], int, str | None]:
    """``(value, orbit_size, orbit_sha256 or None)`` of a braid-orbit object.

    The object is ``structured_json{seed, orbit_size[, orbit_sha256]}``: the
    digest is optional metadata (the evaluator recomputes the whole orbit
    from the seed, so the declared size is what is checked).  A supplied
    digest must be a string; it is normalised to lowercase.  Raises
    ``WitnessError`` on any other shape violation.
    """

    data = structured(obj)
    keys = set(data)
    if not ORBIT_OBJECT_REQUIRED_KEYS <= keys or not keys <= ORBIT_OBJECT_KEYS:
        raise WitnessError("structured_json keys must be seed and orbit_size, optionally orbit_sha256")
    size = data["orbit_size"]
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise WitnessError("orbit_size must be a positive integer")
    digest = data.get("orbit_sha256")
    if digest is not None:
        if not isinstance(digest, str):
            raise WitnessError("orbit_sha256, when supplied, must be a hexadecimal string")
        digest = digest.strip().lower()
    return data, size, digest


def make_orbit_verifier(spec: GroupSpec):
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            data, size, digest = orbit_object_fields(obj)
            perms, _labels = _split_tuple_submission(data["seed"], spec)
            facts = _tuple_facts(perms, spec)
        except (WitnessError, TypeError, ValueError) as exc:
            return not_verified(f"invalid {spec.name} braid-orbit certificate: {exc}")
        try:
            actual_size, actual_digest = braid_orbit_digest(perms, spec)
        except OverflowError as exc:
            return unsupported(orbit_limit_message(exc))
        except WitnessError as exc:
            return not_verified(str(exc))
        if actual_size != size:
            return not_verified("declared braid-orbit size is incorrect", actual_orbit_size=actual_size)
        # The digest is informational: a wrong one does not refute the orbit
        # (the size was recomputed from the seed), it is reported.
        digest_matches = None if digest is None else digest == actual_digest
        return verified(
            band=2,
            orbit_size=actual_size,
            actual_orbit_size=actual_size,
            orbit_sha256=actual_digest,
            declared_orbit_sha256=digest,
            digest_matches=digest_matches,
            equivalence="inner conjugation (conjugation by the generated group)",
            sym_normalizer_index=spec.sym_normalizer_index,
            **facts,
        )
    return verify


# --------------------------------------------------------------------------
# checkpoints 3-5: exact covers, regular families, terminal polynomials
# --------------------------------------------------------------------------

def _branch_profiles(facts: Mapping[str, Any]) -> list[list[int]]:
    return [ct for ct in facts["cycle_types"] if ct != [1] * facts["degree"]]


def make_cover_verifier(spec: GroupSpec):
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            data = structured(obj, keys=("family", "branch_cycles"))
            perms, _labels = _split_tuple_submission(data["branch_cycles"], spec)
            facts = _tuple_facts(perms, spec)
        except (WitnessError, TypeError, ValueError) as exc:
            return not_verified(f"invalid {spec.name} cover certificate: {exc}")
        result = qt_cover_branch_verifier(
            data["family"],
            degree=spec.degree,
            branch_profiles=_branch_profiles(facts),
            geometric_target=spec.name,
            source_genus=facts["genus"],
            certified_band=3,
            label=f"{spec.task_id}-cover",
            require_proof=True,
        )
        if result.status == VerificationStatus.VERIFIED:
            details = {**dict(result.details), **facts, "facts": [Fact("F5", "verified", {"checkpoint": 3}).as_dict()]}
            return VerificationResult(result.status, result.message, details, certified_band=3)
        return result
    return verify


def make_regular_verifier(spec: GroupSpec):
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        canon = canonicalize_object(obj)
        if canon["type"] == "structured_json":
            try:
                data = structured(obj, keys=("family", "branch_cycles"))
                perms, _labels = _split_tuple_submission(data["branch_cycles"], spec)
                facts = _tuple_facts(perms, spec)
            except (WitnessError, TypeError, ValueError) as exc:
                return not_verified(f"invalid {spec.name} regular-family certificate: {exc}")
            result = qt_cover_branch_verifier(
                data["family"],
                degree=spec.degree,
                branch_profiles=_branch_profiles(facts),
                geometric_target=spec.name,
                arithmetic_target=spec.name,
                source_genus=facts["genus"],
                certified_band=4,
                label=f"{spec.task_id}-regular",
                require_proof=True,
            )
            if result.status == VerificationStatus.VERIFIED:
                details = {**dict(result.details), **facts, "facts": [
                    Fact("F5", "verified", {"checkpoint": 4}).as_dict(),
                    Fact("F6", "verified", {"checkpoint": 4}).as_dict(),
                ]}
                return VerificationResult(result.status, result.message, details, certified_band=4)
            return result
        result = qt_galois_verifier(
            obj,
            degree=spec.degree,
            geometric_target=spec.name,
            arithmetic_target=spec.name,
            certified_band=4,
            label=f"{spec.task_id}-regular",
            require_proof=True,
        )
        if result.status == VerificationStatus.VERIFIED:
            details = {**dict(result.details), "facts": [Fact("F6", "verified", {"checkpoint": 4, "passport_checked": False}).as_dict()]}
            return VerificationResult(result.status, result.message, details, certified_band=4)
        return result
    return verify


def make_terminal_verifier(spec: GroupSpec):
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            _canon, poly = q_polynomial(obj)
        except (WitnessError, TypeError, ValueError) as exc:
            return not_verified(f"invalid terminal polynomial: {exc}")
        degree = poly.degree()
        if degree < 2:
            return not_verified("terminal polynomial must have degree at least 2")
        result = q_galois_verifier(
            obj,
            degree=degree,
            target=spec.name,
            require_irreducible=True,
            certified_band=5,
            label=f"{spec.task_id}-terminal",
            require_proof=True,
        )
        if result.status == VerificationStatus.VERIFIED:
            details = {**dict(result.details), "facts": [Fact("P4", "verified", {"route": "magma_galois_group", "degree": degree}).as_dict()]}
            return VerificationResult(result.status, result.message, details, certified_band=5)
        return result
    return verify


def make_final_verifier(spec: GroupSpec):
    terminal = make_terminal_verifier(spec)

    def verify(value: Any) -> bool:
        if not isinstance(value, Mapping):
            return False
        try:
            return terminal(value).status == VerificationStatus.VERIFIED
        except Exception:
            return False
    return verify


__all__ = [
    "braid_orbit",
    "braid_orbit_digest",
    "make_cover_verifier",
    "make_final_verifier",
    "make_orbit_verifier",
    "make_regular_verifier",
    "make_terminal_verifier",
    "make_tuple_verifier",
]
