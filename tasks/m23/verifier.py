"""Exact checkpoint verifiers for the M23 IGPBench task.

The seven point Nielsen fibre is small enough to enumerate in the embedded
Golay-code model.  That is deliberately done here rather than accepting a
claimed orbit size or a digest: the finite completeness assertion in M23-2 is
itself a mathematical predicate, not provenance supplied by the submitter.
"""
from __future__ import annotations
from functools import lru_cache
from typing import Any, Mapping
from sympy import Matrix, Poly, Rational as SymRational, isprime, symbols
from sympy.combinatorics import Permutation as SymPermutation
from sympy.combinatorics.perm_groups import PermutationGroup as SymPermutationGroup
from igpbench import VerificationResult, VerificationStatus
from igpbench.objects import canonicalize_object
from tasks.common_verifier import (
    _magma_algebraic_number_expression, WitnessError, fraction, integer, magma_fraction, magma_integral_qt_expression,
    magma_q_expression, magma_qt_expression, not_verified, q_galois_verifier, q_polynomial, qt_polynomial,
    same_q_polynomial_up_to_scalar,
    run_certified_monodromy, run_certified_sheet_map, run_magma, structured, unramified_frobenius_data,
)
from .format import (
    M23FormatError,
    validate_m23_descended_cover_format,
    validate_m23_field_of_moduli_format,
    validate_m23_generating_tuple_format,
    validate_m23_geometric_cover_format,
    validate_m23_nielsen_seven_format,
    validate_m23_regular_qt_format,
    validate_m23_terminal_format,
)

TASK_ID = "m23"
M23_ORDER = 10_200_960
M23_DEGREE = 23
M23_DEFAULT_REDUCTION_PRIME = 31
Perm = tuple[int, ...]


def _permutation(images: list[int]) -> dict[str, Any]:
    return {"type": "permutation", "value": {"degree": M23_DEGREE, "images": images}}


# A faithful natural permutation representation.  It supplies a canonical
# binary Golay-code model that is transported to the witness's own labels.
M23_A = _permutation(list(range(2, 24)) + [1])
M23_B = _permutation([1, 16, 12, 3, 5, 8, 17, 2, 6, 11, 22, 13, 18, 19, 14, 9, 10, 4, 21, 15, 20, 7, 23])


def _sympy_perm(images: Perm) -> SymPermutation:
    return SymPermutation([image - 1 for image in images], size=M23_DEGREE)


def _object_perm(obj: Mapping[str, Any]) -> Perm:
    canon = canonicalize_object(obj)
    if canon["type"] != "permutation" or canon["value"]["degree"] != M23_DEGREE:
        raise WitnessError("expected a degree-23 permutation")
    return tuple(canon["value"]["images"])


_M23_GROUP = SymPermutationGroup([_sympy_perm(_object_perm(M23_A)), _sympy_perm(_object_perm(M23_B))])
if _M23_GROUP.order() != M23_ORDER:  # pragma: no cover - protects the embedded target action.
    raise RuntimeError("embedded M23 generators do not generate M23")


def _compose(left: Perm, right: Perm) -> Perm:
    """IGPBench composition: ``(left * right)(i) = left(right(i))``."""
    return tuple(left[value - 1] for value in right)


def _inverse(perm: Perm) -> Perm:
    inverse = [0] * len(perm)
    for point, image in enumerate(perm, start=1):
        inverse[image - 1] = point
    return tuple(inverse)


def _cycle_lengths(perm: Perm) -> tuple[int, ...]:
    seen: set[int] = set()
    lengths: list[int] = []
    for start in range(1, M23_DEGREE + 1):
        if start in seen:
            continue
        current, length = start, 0
        while current not in seen:
            seen.add(current)
            current = perm[current - 1]
            length += 1
        lengths.append(length)
    return tuple(sorted(lengths))


# The binary quadratic-residue [23,12,7] Golay code in these coordinates is
# preserved by the target action.  Its two reciprocal characteristic-polynomial
# signatures distinguish 23A from 23B without a 10-million-element lookup.
_GOLAY_GENERATOR_MASK = sum(1 << exponent for exponent in (0, 2, 4, 5, 6, 10, 11))


def _binary_rref(rows: list[int]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    reduced = list(rows)
    pivots: list[int] = []
    pivot_row = 0
    for column in range(M23_DEGREE - 1, -1, -1):
        candidate = next((i for i in range(pivot_row, len(reduced)) if (reduced[i] >> column) & 1), None)
        if candidate is None:
            continue
        reduced[pivot_row], reduced[candidate] = reduced[candidate], reduced[pivot_row]
        for row in range(len(reduced)):
            if row != pivot_row and ((reduced[row] >> column) & 1):
                reduced[row] ^= reduced[pivot_row]
        pivots.append(column)
        pivot_row += 1
    return tuple(reduced[:pivot_row]), tuple(pivots)


_GOLAY_RREF, _GOLAY_PIVOTS = _binary_rref([_GOLAY_GENERATOR_MASK << shift for shift in range(12)])
if len(_GOLAY_RREF) != 12:  # pragma: no cover - guards the exact class invariant.
    raise RuntimeError("embedded Golay code has the wrong dimension")


def _permute_codeword(word: int, perm: Perm) -> int:
    result = 0
    for point in range(1, M23_DEGREE + 1):
        if (word >> (point - 1)) & 1:
            result |= 1 << (perm[point - 1] - 1)
    return result


def _golay_coordinates(word: int) -> int:
    coordinates = 0
    residue = word
    for index, (row, pivot) in enumerate(zip(_GOLAY_RREF, _GOLAY_PIVOTS)):
        if (residue >> pivot) & 1:
            residue ^= row
            coordinates |= 1 << index
    if residue:
        raise WitnessError("permutation does not preserve the fixed binary Golay code")
    return coordinates


def _golay_signature(perm: Perm) -> tuple[int, ...]:
    columns = [_golay_coordinates(_permute_codeword(row, perm)) for row in _GOLAY_RREF]
    matrix = Matrix([[(columns[column] >> row) & 1 for column in range(12)] for row in range(12)])
    z = symbols("z")
    return tuple(int(coefficient) % 2 for coefficient in Poly(matrix.charpoly(z).as_expr(), z, modulus=2).all_coeffs())


for _generator in (_object_perm(M23_A), _object_perm(M23_B)):
    for _row in _GOLAY_RREF:
        _golay_coordinates(_permute_codeword(_row, _generator))
_CLASS_23A_SIGNATURE = _golay_signature(_object_perm(M23_A))
_CLASS_23B_SIGNATURE = _golay_signature(_inverse(_object_perm(M23_A)))
if _CLASS_23A_SIGNATURE == _CLASS_23B_SIGNATURE:  # pragma: no cover
    raise RuntimeError("Golay signatures did not distinguish M23 23-classes")


def _code_coordinates(word: int, rref: tuple[int, ...], pivots: tuple[int, ...]) -> int | None:
    """Return binary-code coordinates, or ``None`` when ``word`` is outside it."""

    coordinates = 0
    residue = word
    for index, (row, pivot) in enumerate(zip(rref, pivots)):
        if (residue >> pivot) & 1:
            residue ^= row
            coordinates |= 1 << index
    return coordinates if not residue else None


def _cycle_coordinates(cycle: Perm) -> tuple[int, ...]:
    """Label a 23-cycle as the standard cyclic Golay-code coordinate set."""

    if _cycle_lengths(cycle) != (23,):
        raise WitnessError("expected a 23-cycle")
    coordinates: list[int] = []
    point = 1
    for _ in range(M23_DEGREE):
        coordinates.append(point)
        point = cycle[point - 1]
    if point != 1 or len(set(coordinates)) != M23_DEGREE:  # pragma: no cover - cycle check above guards this.
        raise WitnessError("invalid 23-cycle coordinates")
    return tuple(coordinates)


def _transport_codeword(word: int, coordinates: tuple[int, ...]) -> int:
    result = 0
    for fixed_point, raw_point in enumerate(coordinates, start=1):
        if (word >> (fixed_point - 1)) & 1:
            result |= 1 << (raw_point - 1)
    return result


def _transported_golay_code(cycle: Perm) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    """Return the Golay code in the labels used by ``cycle`` and its transport."""

    coordinates = _cycle_coordinates(cycle)
    rref, pivots = _binary_rref([_transport_codeword(row, coordinates) for row in _GOLAY_RREF])
    if len(rref) != 12:  # pragma: no cover - transport is a coordinate permutation.
        raise RuntimeError("transported Golay code has the wrong dimension")
    return rref, pivots, coordinates


def _preserves_code(perm: Perm, rref: tuple[int, ...], pivots: tuple[int, ...]) -> bool:
    return all(_code_coordinates(_permute_codeword(row, perm), rref, pivots) is not None for row in rref)


def _to_fixed_golay_coordinates(perm: Perm, coordinates: tuple[int, ...]) -> Perm:
    """Transport a witness permutation to the canonical cyclic Golay model."""

    inverse_coordinates = [0] * M23_DEGREE
    for fixed_point, raw_point in enumerate(coordinates, start=1):
        inverse_coordinates[raw_point - 1] = fixed_point
    return tuple(
        inverse_coordinates[perm[raw_point - 1] - 1]
        for raw_point in coordinates
    )


def _tuple_to_perms(obj: Mapping[str, Any]) -> tuple[Perm, Perm, Perm]:
    canon = canonicalize_object(obj)
    if canon["type"] == "structured_json":
        if set(canon["value"]) != {"class_labels", "permutations"}:
            raise WitnessError("a labelled M23 tuple needs exactly class_labels and permutations")
        canon = canonicalize_object(canon["value"]["permutations"])
    if canon["type"] != "tuple" or len(canon["value"]) != 3:
        raise WitnessError("expected a tagged tuple of exactly three permutations")
    return tuple(_object_perm(item) for item in canon["value"])  # type: ignore[return-value]


def _submitted_m23_class_labels(obj: Mapping[str, Any]) -> tuple[str, str, str] | None:
    """Return optional literal M23-1 labels without trusting them as proof."""

    canon = canonicalize_object(obj)
    if canon["type"] != "structured_json":
        return None
    if set(canon["value"]) != {"class_labels", "permutations"}:
        raise WitnessError("a labelled M23 tuple needs exactly class_labels and permutations")
    labels = canon["value"]["class_labels"]
    if not isinstance(labels, list) or len(labels) != 3 or not all(isinstance(label, str) for label in labels):
        raise WitnessError("M23 class_labels must be a three-entry list of exact labels")
    return tuple(labels)  # type: ignore[return-value]


def _m23_tuple_classes(perms: tuple[Perm, Perm, Perm]) -> tuple[str, str, str]:
    """Identify an ordered 2A/23A/23B tuple in either 23-class order.

    A 23-cycle determines two possible cyclic coordinate orientations.  One
    transports 23A to the fixed quadratic-residue Golay model and the other
    transports 23B to its inverse model.  Trying both is essential: using only
    the first orientation silently treats the 23B-first Galois conjugate of a
    marked tuple as though it were 23A-first.
    """

    if _cycle_lengths(perms[0]) != (1,) * 7 + (2,) * 8:
        raise WitnessError("the first M23 branch cycle must have profile 1^7 2^8")
    if _cycle_lengths(perms[1]) != (23,) or _cycle_lengths(perms[2]) != (23,):
        raise WitnessError("the last two M23 branch cycles must be 23-cycles")
    for oriented_cycle in (perms[1], _inverse(perms[1])):
        code_rref, code_pivots, coordinates = _transported_golay_code(oriented_cycle)
        if not all(_preserves_code(perm, code_rref, code_pivots) for perm in perms):
            continue
        normalized = tuple(_to_fixed_golay_coordinates(perm, coordinates) for perm in perms)
        classes: list[str] = ["2A"]
        for perm in normalized[1:]:
            signature = _golay_signature(perm)
            if signature == _CLASS_23A_SIGNATURE:
                classes.append("23A")
            elif signature == _CLASS_23B_SIGNATURE:
                classes.append("23B")
            else:  # pragma: no cover - guarded by exact Golay preservation.
                raise WitnessError("a 23-cycle has no M23 23A/23B class signature")
        return tuple(classes)  # type: ignore[return-value]
    raise WitnessError("tuple is not contained in a transported M23 Golay model")


def _is_m23_generating_tuple_with_classes(
    perms: tuple[Perm, Perm, Perm], expected_classes: tuple[str, str, str]
) -> bool:
    """Check the exact natural M23 tuple predicate for either ordered passport."""

    if expected_classes not in {("2A", "23A", "23B"), ("2A", "23B", "23A")}:
        return False
    if _compose(_compose(perms[0], perms[1]), perms[2]) != tuple(range(1, M23_DEGREE + 1)):
        return False
    generated = SymPermutationGroup([_sympy_perm(perm) for perm in perms])
    if not generated.is_transitive() or generated.order() != M23_ORDER:
        return False
    try:
        return _m23_tuple_classes(perms) == expected_classes
    except WitnessError:
        return False


def _conjugate(perm: Perm, by: Perm) -> Perm:
    """Return ``by^-1 * perm * by`` in the public IGPBench convention."""

    return _compose(_inverse(by), _compose(perm, by))


def _tuple_key(perms: tuple[Perm, Perm, Perm]) -> tuple[int, ...]:
    return tuple(image for perm in perms for image in perm)


def _tuple_from_key(key: tuple[int, ...]) -> tuple[Perm, Perm, Perm]:
    if len(key) != 3 * M23_DEGREE:  # defensive guard for the cached catalogue
        raise RuntimeError("invalid cached M23 Nielsen tuple")
    return (
        tuple(key[:M23_DEGREE]),
        tuple(key[M23_DEGREE : 2 * M23_DEGREE]),
        tuple(key[2 * M23_DEGREE :]),
    )


def _normalize_inner_tuple(perms: tuple[Perm, Perm, Perm]) -> tuple[int, ...]:
    """Canonicalize an inner M23 Nielsen tuple without a 10M-element scan.

    We first use the ordered 23A cycle to transport the tuple to the fixed
    cyclic Golay model.  In that model the remaining ambiguity is precisely
    the order-23 centralizer of the fixed 23-cycle, so trying its powers gives
    an exact canonical inner representative.  This also makes certificates
    invariant under arbitrary simultaneous relabelings of the 23 letters.
    """

    g0, g_plus, g_minus = perms
    code_rref, code_pivots, coordinates = _transported_golay_code(g_plus)
    if not all(_preserves_code(perm, code_rref, code_pivots) for perm in perms):
        raise WitnessError("tuple is not contained in a transported M23 Golay model")
    normalized = tuple(_to_fixed_golay_coordinates(perm, coordinates) for perm in perms)
    fixed_plus = _object_perm(M23_A)
    if normalized[1] != fixed_plus:
        raise WitnessError("23A normalization did not produce the fixed cyclic model")
    powers = [tuple(range(1, M23_DEGREE + 1))]
    for _ in range(M23_DEGREE - 1):
        powers.append(_compose(powers[-1], fixed_plus))
    return min(_tuple_key(tuple(_conjugate(perm, power) for perm in normalized)) for power in powers)


def _hurwitz_generator(perms: tuple[Perm, Perm, Perm], index: int) -> tuple[Perm, Perm, Perm]:
    """The standard product-preserving Hurwitz move ``sigma_index``.

    For adjacent entries ``a,b`` it is ``(a*b*a^-1,a)``.  Thus the product is
    unchanged under IGPBench's fixed convention ``(g*h)(i)=g(h(i))``.
    """

    if index not in {0, 1}:
        raise ValueError("M23 has only the two adjacent B3 generators")
    result = list(perms)
    left, right = result[index], result[index + 1]
    result[index], result[index + 1] = _compose(_compose(left, right), _inverse(left)), left
    return tuple(result)  # type: ignore[return-value]


def _pure_braid_generator(perms: tuple[Perm, Perm, Perm], index: int) -> tuple[Perm, Perm, Perm]:
    """Return the standard pure generator ``sigma_index^2``."""

    return _hurwitz_generator(_hurwitz_generator(perms, index), index)


def _inverse_hurwitz_generator(perms: tuple[Perm, Perm, Perm], index: int) -> tuple[Perm, Perm, Perm]:
    """Inverse of the evaluator's product-preserving B3 generator."""

    if index not in {0, 1}:
        raise WitnessError("M23 braid words use only generators 1 and 2")
    result = list(perms)
    left, right = result[index], result[index + 1]
    result[index], result[index + 1] = right, _compose(_compose(_inverse(right), left), right)
    return tuple(result)  # type: ignore[return-value]


def _apply_m23_braid_word(perms: tuple[Perm, Perm, Perm], word: object) -> tuple[Perm, Perm, Perm]:
    """Apply an explicitly declared frame change to certified branch loops."""

    if not isinstance(word, list):
        raise WitnessError("monodromy_braid_word must be a list of signed B3 generators")
    current = perms
    for entry in word:
        if not isinstance(entry, int) or isinstance(entry, bool) or entry == 0 or abs(entry) > 2:
            raise WitnessError("M23 braid words use nonzero signed generators in {-2,-1,1,2}")
        current = _hurwitz_generator(current, entry - 1) if entry > 0 else _inverse_hurwitz_generator(current, -entry - 1)
    return current


def _third_pure_braid_generator(perms: tuple[Perm, Perm, Perm]) -> tuple[Perm, Perm, Perm]:
    """Return ``A_13 = sigma_2 sigma_1^2 sigma_2^-1`` in the chosen B3 frame."""

    return _apply_m23_braid_word(perms, [2, 1, 1, -2])


def _is_m23_generating_tuple(perms: tuple[Perm, Perm, Perm]) -> bool:
    return _is_m23_generating_tuple_with_classes(perms, ("2A", "23A", "23B"))


def _is_fixed_model_nielsen_candidate(perms: tuple[Perm, Perm, Perm], fixed_plus: Perm) -> bool:
    """Fast exact generator test used only inside the fixed-model enumeration.

    The catalogue traversal constructs every entry by conjugating inside the
    embedded M23, so all three entries are already known elements of that
    group.  A candidate with a 23-cycle and a 2A involution cannot lie in its
    only proper maximal subgroup divisible by 23, namely the odd-order group
    23:11.  It therefore generates M23.  This avoids asking SymPy to rebuild
    a Schreier--Sims chain for each of the 443,520 class elements.
    """

    g_zero, g_plus, g_minus = perms
    if g_plus != fixed_plus:
        return False
    if _cycle_lengths(g_zero) != (1,) * 7 + (2,) * 8 or _cycle_lengths(g_minus) != (23,):
        return False
    if _compose(_compose(g_zero, g_plus), g_minus) != tuple(range(1, M23_DEGREE + 1)):
        return False
    return _golay_signature(g_minus) == _CLASS_23B_SIGNATURE


@lru_cache(maxsize=1)
def _complete_nielsen_catalogue() -> tuple[tuple[int, ...], ...]:
    """Enumerate the complete ordered inner Nielsen problem exactly.

    Fixing the 23A entry leaves only its centralizer (of order 23) as residual
    inner equivalence.  The 23B class has 443520 elements; it is generated by
    exact conjugation under the two embedded M23 generators, not by a stored
    answer or an external class table.  The resulting 161 valid tuples collapse
    to seven residual-centralizer orbits.
    """

    fixed_plus = _object_perm(M23_A)
    start = _inverse(fixed_plus)
    conjugators = (
        _object_perm(M23_A),
        _object_perm(M23_B),
        _inverse(_object_perm(M23_A)),
        _inverse(_object_perm(M23_B)),
    )
    seen: set[Perm] = {start}
    pending = [start]
    candidates: set[tuple[int, ...]] = set()
    cursor = 0
    while cursor < len(pending):
        g_minus = pending[cursor]
        cursor += 1
        g_zero = _inverse(_compose(fixed_plus, g_minus))
        candidate = (g_zero, fixed_plus, g_minus)
        if _is_fixed_model_nielsen_candidate(candidate, fixed_plus):
            candidates.add(_normalize_inner_tuple(candidate))
        for conjugator in conjugators:
            image = _conjugate(g_minus, conjugator)
            if image not in seen:
                seen.add(image)
                pending.append(image)

    if len(seen) != 443_520:
        raise RuntimeError("embedded M23 23B conjugacy class has an unexpected size")
    if len(candidates) != 7:
        raise RuntimeError("finite M23 Nielsen enumeration did not produce seven inner classes")
    return tuple(sorted(candidates))


def _verify_generating_tuple(
    obj: Mapping[str, Any], *, require_submitted_labels: bool
) -> VerificationResult:
    """Check an M23 Nielsen triple, optionally enforcing the public schema."""

    try:
        perms = _tuple_to_perms(obj)
        expected = ("2A", "23A", "23B")
        submitted_labels = _submitted_m23_class_labels(obj)
        if require_submitted_labels and submitted_labels is None:
            return not_verified(
                "M23-1 requires structured_json with exact permutations and class_labels"
            )
        if submitted_labels is not None and submitted_labels != expected:
            return not_verified("submitted M23 class_labels must be exactly (2A,23A,23B)")
        profiles = tuple(_cycle_lengths(perm) for perm in perms)
        if profiles != ((1,) * 7 + (2,) * 8, (23,), (23,)):
            return not_verified("ordered cycle profiles must be 1^7 2^8, 23, 23")
        product = tuple(range(1, M23_DEGREE + 1))
        for perm in perms:
            product = _compose(product, perm)
        if product != tuple(range(1, M23_DEGREE + 1)):
            return not_verified("branch-cycle product is not the identity")
        generated = SymPermutationGroup([_sympy_perm(perm) for perm in perms])
        generated_order = generated.order()
        if generated_order != M23_ORDER:
            return not_verified("tuple does not generate a group of M23 order", generated_order=generated_order)
        actual = _m23_tuple_classes(perms)
        if actual != expected:
            return not_verified("the two 23-cycles must lie in the distinct M23 classes", actual_classes=list(actual))
        ramification = sum(M23_DEGREE - len(_cycle_lengths(perm)) for perm in perms)
        if -2 * M23_DEGREE + ramification != 6:
            return not_verified("Riemann--Hurwitz data do not give source genus 4")
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details={
                "degree": M23_DEGREE,
                "classes": list(expected),
                "submitted_class_labels_verified": submitted_labels is not None,
                "genus": 4,
            },
            certified_band=1,
        )
    except (WitnessError,TypeError,ValueError) as exc:
        return not_verified(f"invalid M23 branch-cycle witness: {exc}")


def verify_generating_tuple(obj: Mapping[str, Any]) -> VerificationResult:
    """Verify the M23-1 submitted-object schema and its mathematical claim."""

    return _verify_generating_tuple(obj, require_submitted_labels=True)


def verify_nielsen_seven(obj: Mapping[str, Any]) -> VerificationResult:
    try:
        data=structured(obj,keys=("representatives",))
        reps=data["representatives"]
        if not isinstance(reps,list) or len(reps)!=7:
            return not_verified("M23 Nielsen bundle must contain exactly seven representatives")
        parsed = tuple(_tuple_to_perms(rep) for rep in reps)
        bad = [
            index + 1
            for index, rep in enumerate(reps)
            if _verify_generating_tuple(rep, require_submitted_labels=True).status
            != VerificationStatus.VERIFIED
        ]
        if bad:
            return not_verified(
                "every M23 Nielsen representative must satisfy M23-1",
                invalid_representatives=bad,
            )
        submitted = {_normalize_inner_tuple(rep) for rep in parsed}
        if len(submitted) != 7:
            return not_verified("the seven representatives are not pairwise inner-inequivalent")

        complete = set(_complete_nielsen_catalogue())
        if submitted != complete:
            return not_verified(
                "representatives are not exhaustive for the specified inner Nielsen problem",
                submitted_class_count=len(submitted),
                exact_class_count=len(complete),
            )

        # The ordered class vector (2A,23A,23B) is acted on by P_3.  Recompute
        # all three standard pure generators A_12=sigma_1^2,
        # A_23=sigma_2^2, and A_13=sigma_2 sigma_1^2 sigma_2^-1.  Checking
        # only the first two does not prove closure under the full pure braid
        # group.
        ordered = tuple(sorted(submitted))
        index_of = {item: index + 1 for index, item in enumerate(ordered)}
        action: dict[str, list[int]] = {}
        pure_generators = (
            ("sigma1_squared", lambda item: _pure_braid_generator(item, 0)),
            ("sigma2_squared", lambda item: _pure_braid_generator(item, 1)),
            ("sigma2_sigma1_squared_sigma2_inverse", _third_pure_braid_generator),
        )
        for generator, transform in pure_generators:
            images: list[int] = []
            for item in ordered:
                image = _normalize_inner_tuple(transform(_tuple_from_key(item)))
                if image not in index_of:
                    return not_verified("pure braid action does not close on the submitted seven classes")
                images.append(index_of[image])
            if sorted(images) != list(range(1, 8)):
                return not_verified("pure braid generator is not a permutation of the seven classes")
            action[generator] = images
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details={
                "representative_count": 7,
                "inner_equivalence": "simultaneous M23 conjugacy",
                "enumerated_23B_class_size": 443_520,
                "pure_braid_action": action,
                "exhaustive": True,
            },
            certified_band=2,
        )
    except (WitnessError,TypeError,ValueError) as exc:
        return not_verified(f"invalid seven-cover bundle: {exc}")


def _magma_mod_p_expression(canon: Mapping[str, Any], prime: int) -> str:
    """Render a tagged Q[T,X] polynomial in ``F_prime(t)[X]`` exactly."""

    terms: list[str] = []
    for term in canon["value"]["terms"]:
        coefficient = fraction(term["coefficient"])
        denominator = coefficient.denominator % prime
        if denominator == 0:
            raise WitnessError("reduction prime divides a family coefficient denominator")
        scalar = (coefficient.numerator % prime) * pow(denominator, -1, prime) % prime
        if scalar == 0:
            continue
        t_degree, x_degree = term["exponents"]
        monomial = "1"
        if t_degree:
            monomial = "t" if t_degree == 1 else f"t^{t_degree}"
        if x_degree:
            x_part = "X" if x_degree == 1 else f"X^{x_degree}"
            monomial = x_part if monomial == "1" else f"({monomial})*({x_part})"
        terms.append(f"(Fp!{scalar})*({monomial})")
    return " + ".join(terms) or "0"


def _m23_qt_polynomial(obj: Mapping[str, Any]) -> tuple[dict[str, Any], Poly]:
    """Normalize an M23 Q-cover equation or exact function-field presentation."""

    canon = canonicalize_object(obj)
    declared_degree: int | None = None
    if canon["type"] == "function_field":
        value = canon["value"]
        if value["constant_field"] != "Q" or value["transcendental"] != "T" or value["generators"] != ["X"]:
            raise WitnessError("M23 Q function_field covers must use constant field Q and variables [T,X]")
        if value["degree"] is None or len(value["relations"]) != 1:
            raise WitnessError("M23 Q function_field covers must have one finite-degree relation")
        declared_degree = value["degree"]
        canon = value["relations"][0]
    result = qt_polynomial(canon)
    if declared_degree is not None and result[1].degree() != declared_degree:
        raise WitnessError("function_field degree does not equal the degree of its defining relation")
    return result


def _m23_specialize_qt_polynomial(
    obj: Mapping[str, Any], parameter: Mapping[str, Any]
) -> tuple[dict[str, Any], Poly]:
    """Specialize either exact Q-cover presentation accepted by M23."""

    canon, poly = _m23_qt_polynomial(obj)
    value = fraction(parameter)
    T, X = symbols("T X")
    specialized = Poly(
        poly.as_expr().subs(T, SymRational(value.numerator, value.denominator)),
        X,
        domain="QQ",
    )
    if specialized.is_zero:
        raise WitnessError("specialization is the zero polynomial")
    return canon, specialized


def _quadratic_minus_23_field(obj: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the exact coefficient field ``Q(sqrt(-23))``."""

    field = canonicalize_object(obj)
    if field["type"] != "number_field":
        raise WitnessError("marked M23 descent needs a tagged quadratic number field")
    defining = field["value"]["defining_polynomial"]
    variable = defining["value"]["variable"]
    _canon, polynomial = q_polynomial(defining, variable=variable)
    generator = symbols(variable)
    if polynomial != Poly(generator**2 + 23, generator, domain="QQ"):
        raise WitnessError("marked M23 descent is implemented over Q(sqrt(-23)) exactly")
    return field


def _field_element_is_in(obj: Mapping[str, Any], field: Mapping[str, Any]) -> bool:
    canon = canonicalize_object(obj)
    return canon["type"] in {"algebraic_number", "field_element"} and canon["value"]["field"] == field


def _quadratic_conjugation(obj: Mapping[str, Any], field: Mapping[str, Any]) -> dict[str, Any]:
    canon = canonicalize_object(obj)
    if canon["type"] != "field_automorphism" or canon["value"]["field"] != field:
        raise WitnessError("sigma must be the nontrivial exact automorphism of Q(sqrt(-23))")
    image = canon["value"]["generator_image"]
    coefficients = [fraction(coefficient) for coefficient in image["value"]["coefficients"]]
    if coefficients != [0, -1]:
        raise WitnessError("sigma must send sqrt(-23) to -sqrt(-23)")
    return canon


def _k_qt_polynomial(
    obj: Mapping[str, Any],
    field: Mapping[str, Any],
    *,
    description: str,
    x_degree: int | None = None,
) -> dict[str, Any]:
    """Validate a bivariate equation with coefficients in one fixed K."""

    canon = canonicalize_object(obj)
    declared_degree: int | None = None
    if canon["type"] == "function_field":
        value = canon["value"]
        if value["constant_field"] != field or value["transcendental"] != "T" or value["generators"] != ["X"]:
            raise WitnessError(f"{description} function_field presentation has the wrong constant field or variables")
        if value["degree"] is None or len(value["relations"]) != 1:
            raise WitnessError(f"{description} function_field presentation must have one finite-degree relation")
        declared_degree = value["degree"]
        if x_degree is not None and value["degree"] != x_degree:
            raise WitnessError(f"{description} function_field presentation must have one degree-{x_degree} relation")
        canon = value["relations"][0]
    if canon["type"] != "multivariate_polynomial" or canon["value"]["variables"] != ["T", "X"]:
        raise WitnessError(f"{description} must be a tagged polynomial in exactly [T,X]")
    if not canon["value"]["terms"]:
        raise WitnessError(f"{description} must be nonzero")
    for term in canon["value"]["terms"]:
        coefficient = term["coefficient"]
        if coefficient["type"] in {"integer", "rational"}:
            continue
        if coefficient["type"] not in {"algebraic_number", "field_element"} or coefficient["value"]["field"] != field:
            raise WitnessError(f"{description} coefficients must lie in the declared coefficient field")
    degree = max(term["exponents"][1] for term in canon["value"]["terms"])
    if x_degree is not None and degree != x_degree:
        raise WitnessError(f"{description} must have degree {x_degree} in X")
    if declared_degree is not None and degree != declared_degree:
        raise WitnessError(f"{description} function_field degree does not match its defining relation")
    return canon


def _k_coefficient_expression(
    coefficient: Mapping[str, Any],
    *,
    generator: str,
    sigma: bool = False,
    automorphism_chain: tuple[str, ...] = (),
) -> str:
    canon = canonicalize_object(coefficient)
    if canon["type"] in {"integer", "rational"}:
        expression = magma_fraction(fraction(canon))
    elif canon["type"] in {"algebraic_number", "field_element"}:
        expression = _magma_algebraic_number_expression(canon, generator=generator)
    else:  # _k_qt_polynomial has already constrained this path.
        raise WitnessError("unsupported coefficient in quadratic descent equation")
    expression = f"K!({expression})"
    if sigma:
        automorphism_chain = (*automorphism_chain, "sigma")
    for automorphism in automorphism_chain:
        expression = f"{automorphism}({expression})"
    return expression


def _magma_k_qt_expression(
    canon: Mapping[str, Any], *, t_variable: str, x_variable: str, sigma: bool = False,
    automorphism_chain: tuple[str, ...] = (),
) -> str:
    terms: list[str] = []
    for term in canon["value"]["terms"]:
        t_degree, x_degree = term["exponents"]
        factors = [_k_coefficient_expression(
            term["coefficient"], generator="a", sigma=sigma, automorphism_chain=automorphism_chain
        )]
        if t_degree:
            factors.append(t_variable if t_degree == 1 else f"{t_variable}^{t_degree}")
        if x_degree:
            factors.append(x_variable if x_degree == 1 else f"{x_variable}^{x_degree}")
        terms.append("*".join(factors))
    return " + ".join(terms) or "0"


def _k_rational_x_map(obj: Mapping[str, Any], field: Mapping[str, Any], *, description: str) -> tuple[dict[str, Any], dict[str, Any]]:
    canon = canonicalize_object(obj)
    if canon["type"] != "multivariate_rational_function":
        raise WitnessError(f"{description} must be a tagged multivariate rational function")
    value = canon["value"]
    numerator = _k_qt_polynomial(value["numerator"], field, description=f"{description} numerator")
    denominator = _k_qt_polynomial(value["denominator"], field, description=f"{description} denominator")
    if not denominator["value"]["terms"]:
        raise WitnessError(f"{description} denominator must be nonzero")
    return numerator, denominator


def _fraction_json(value: object) -> list[int]:
    rational = fraction(value)  # type: ignore[arg-type]
    return [rational.numerator, rational.denominator]


def _q_monodromy_input(family: Mapping[str, Any]) -> dict[str, Any]:
    """Encode a Q[T,X] equation for the evaluator-owned Arb helper."""

    canon, _poly = _m23_qt_polynomial(family)
    return {
        "degree": M23_DEGREE,
        "terms": [
            [term["exponents"][0], term["exponents"][1], [_fraction_json(term["coefficient"]), [0, 1]]]
            for term in canon["value"]["terms"]
        ],
        "base_point": [[1, 1], [0, 1]],
        "branches": [[[0, 1], [0, 1]], [[0, 1], [1, 1]], [[0, 1], [-1, 1]]],
        "radius": [1, 8],
        "precision_bits": 256,
    }


def _encoded_k_terms(
    cover: Mapping[str, Any], field: Mapping[str, Any], *, sigma: bool = False
) -> list[list[Any]]:
    """Encode a quadratic-field polynomial in the evaluator's complex place."""

    terms = []
    for term in cover["value"]["terms"]:
        coefficient = canonicalize_object(term["coefficient"])
        if coefficient["type"] in {"integer", "rational"}:
            real, a_part = _fraction_json(coefficient), [0, 1]
        elif coefficient["type"] == "algebraic_number" and coefficient["value"]["field"] == field:
            coordinates = coefficient["value"]["coefficients"]
            if len(coordinates) > 2:
                raise WitnessError("Q(sqrt(-23)) coefficients must have at most two power-basis coordinates")
            real = _fraction_json(coordinates[0]) if coordinates else [0, 1]
            a_part = _fraction_json(coordinates[1]) if len(coordinates) == 2 else [0, 1]
        else:  # This is also checked by _k_qt_polynomial; retain a local guard.
            raise WitnessError("unsupported coefficient in certified quadratic-cover monodromy")
        if sigma:
            a_part = [-a_part[0], a_part[1]]
        terms.append([term["exponents"][0], term["exponents"][1], [real, a_part]])
    return terms


def _number_field_degree(field: Mapping[str, Any]) -> int:
    defining = field["value"]["defining_polynomial"]
    return max(term["exponent"] for term in defining["value"]["terms"])


def _number_field_modulus(field: Mapping[str, Any]) -> tuple[object, ...]:
    degree = _number_field_degree(field)
    coefficients = [fraction({"type": "integer", "value": 0}) for _ in range(degree + 1)]
    for term in field["value"]["defining_polynomial"]["value"]["terms"]:
        coefficients[term["exponent"]] = fraction(term["coefficient"])
    if coefficients[-1] != 1:
        raise WitnessError("the exact number-field defining polynomial must be monic")
    return tuple(coefficients)


def _field_vector(obj: Mapping[str, Any], field: Mapping[str, Any]) -> tuple[object, ...]:
    """Return an exact power-basis vector over Q for an element of K."""

    degree = _number_field_degree(field)
    canon = canonicalize_object(obj)
    if canon["type"] in {"integer", "rational"}:
        coordinates = [fraction(canon)]
    elif canon["type"] in {"algebraic_number", "field_element"} and canon["value"]["field"] == field:
        coordinates = [fraction(value) for value in canon["value"]["coefficients"]]
    else:
        raise WitnessError("expected an exact element of the declared number field")
    if len(coordinates) > degree:
        raise WitnessError("field element coordinate vector exceeds the field degree")
    return tuple([*coordinates, *([fraction({"type": "integer", "value": 0})] * (degree - len(coordinates)))])


def _field_vector_add(left: tuple[object, ...], right: tuple[object, ...]) -> tuple[object, ...]:
    return tuple(a + b for a, b in zip(left, right))  # type: ignore[operator]


def _field_vector_mul(
    left: tuple[object, ...], right: tuple[object, ...], modulus: tuple[object, ...]
) -> tuple[object, ...]:
    degree = len(modulus) - 1
    work = [fraction({"type": "integer", "value": 0})] * (2 * degree - 1)
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            work[i + j] += a * b  # type: ignore[operator]
    for exponent in range(len(work) - 1, degree - 1, -1):
        coefficient = work[exponent]
        if coefficient:
            for j in range(degree + 1):
                work[exponent - degree + j] -= coefficient * modulus[j]  # type: ignore[operator]
    return tuple(work[:degree])


def _field_vector_power(
    base: tuple[object, ...], exponent: int, modulus: tuple[object, ...]
) -> tuple[object, ...]:
    degree = len(modulus) - 1
    result = tuple([fraction({"type": "integer", "value": 1}), *([fraction({"type": "integer", "value": 0})] * (degree - 1))])
    factor = base
    while exponent:
        if exponent & 1:
            result = _field_vector_mul(result, factor, modulus)
        factor = _field_vector_mul(factor, factor, modulus)
        exponent >>= 1
    return result


def _apply_field_automorphism_vector(
    value: tuple[object, ...], image: tuple[object, ...], modulus: tuple[object, ...]
) -> tuple[object, ...]:
    zero = tuple([fraction({"type": "integer", "value": 0})] * (len(modulus) - 1))
    result = zero
    for coefficient, exponent in zip(value, range(len(value))):
        if coefficient:
            scalar = tuple([coefficient, *([fraction({"type": "integer", "value": 0})] * (len(modulus) - 2))])
            result = _field_vector_add(result, _field_vector_mul(scalar, _field_vector_power(image, exponent, modulus), modulus))
    return result


def _field_vector_polynomial_value(
    polynomial: tuple[object, ...], value: tuple[object, ...], modulus: tuple[object, ...]
) -> tuple[object, ...]:
    """Evaluate a Q-polynomial at a power-basis field vector exactly."""

    degree = len(modulus) - 1
    zero = tuple([fraction({"type": "integer", "value": 0})] * degree)
    result = zero
    for exponent, coefficient in enumerate(polynomial):
        if coefficient:
            scalar = tuple([coefficient, *([fraction({"type": "integer", "value": 0})] * (degree - 1))])
            result = _field_vector_add(
                result, _field_vector_mul(scalar, _field_vector_power(value, exponent, modulus), modulus)
            )
    return result


def _field_automorphism(obj: Mapping[str, Any], field: Mapping[str, Any]) -> dict[str, Any]:
    canon = canonicalize_object(obj)
    if canon["type"] != "field_automorphism" or canon["value"]["field"] != field:
        raise WitnessError("every descent automorphism must be a field_automorphism of coefficient_field")
    return canon


def _encoded_field_terms(
    cover: Mapping[str, Any], field: Mapping[str, Any], *, automorphism: Mapping[str, Any] | None = None
) -> list[list[Any]]:
    modulus = _number_field_modulus(field)
    image = (
        _field_vector(automorphism["value"]["generator_image"], field)
        if automorphism is not None
        else tuple([fraction({"type": "integer", "value": 0}), fraction({"type": "integer", "value": 1}), *([fraction({"type": "integer", "value": 0})] * (_number_field_degree(field) - 2))])
    )
    terms = []
    for term in cover["value"]["terms"]:
        vector = _field_vector(term["coefficient"], field)
        if automorphism is not None:
            vector = _apply_field_automorphism_vector(vector, image, modulus)
        terms.append([
            term["exponents"][0],
            term["exponents"][1],
            [[value.numerator, value.denominator] for value in vector],
        ])
    return terms


def _encoded_field_vector(value: Mapping[str, Any], field: Mapping[str, Any], *, automorphism: Mapping[str, Any] | None = None) -> list[list[int]]:
    modulus = _number_field_modulus(field)
    vector = _field_vector(value, field)
    if automorphism is not None:
        image = _field_vector(automorphism["value"]["generator_image"], field)
        vector = _apply_field_automorphism_vector(vector, image, modulus)
    return [[item.numerator, item.denominator] for item in vector]


def _general_monodromy_input(
    cover: Mapping[str, Any], field: Mapping[str, Any], sqrt_minus_23: Mapping[str, Any] | None,
    *, automorphism: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Encode a K-cover at one complex place.

    The M23-3 branch divisor need only split after base change.  If the
    submitted K does not already contain ``sqrt(-23)``, the Arb helper uses
    its fixed exact quadratic point representation while the coefficients
    remain in the submitted K embedding.
    """

    degree = _number_field_degree(field)
    defining_terms = [
        [term["exponent"], _fraction_json(term["coefficient"])]
        for term in field["value"]["defining_polynomial"]["value"]["terms"]
    ]
    zero_vector = [[0, 1] for _ in range(degree)]
    one_vector = [[1, 1], *([[0, 1]] * (degree - 1))]
    if sqrt_minus_23 is None:
        branches: list[Any] = [
            zero_vector,
            {"quadratic_imaginary": -23, "sign": 1},
            {"quadratic_imaginary": -23, "sign": -1},
        ]
    else:
        sqrt_vector = _encoded_field_vector(sqrt_minus_23, field, automorphism=automorphism)
        negative_sqrt = [[-value[0], value[1]] for value in sqrt_vector]
        branches = [zero_vector, sqrt_vector, negative_sqrt]
    return {
        "degree": M23_DEGREE,
        "field_polynomial": defining_terms,
        "embedding_index": 0,
        "field_degree": degree,
        "terms": _encoded_field_terms(cover, field, automorphism=automorphism),
        "base_point": one_vector,
        "branches": branches,
        "radius": [1, 8],
        "precision_bits": 256,
    }


def _k_monodromy_input(
    cover: Mapping[str, Any], field: Mapping[str, Any], *, sigma: bool = False, branch_sign: int = 1
) -> dict[str, Any]:
    """Encode a quadratic-field cover in its certified complex place."""

    branches = [[[0, 1], [0, 1]], [[0, 1], [1, 1]], [[0, 1], [-1, 1]]]
    if branch_sign == -1:
        branches[1], branches[2] = branches[2], branches[1]
    return {
        "degree": M23_DEGREE,
        "terms": _encoded_k_terms(cover, field, sigma=sigma),
        "base_point": [[1, 1], [0, 1]],
        "branches": branches,
        "radius": [1, 8],
        "precision_bits": 256,
    }


def _sheet_map_input(
    source: Mapping[str, Any],
    target: Mapping[str, Any],
    numerator: Mapping[str, Any],
    denominator: Mapping[str, Any],
    field: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the evaluator-only input for a point-map sheet correspondence."""

    encoder = _encoded_field_terms if "field_polynomial" in source else _encoded_k_terms
    target_terms = target["terms"]
    target_base_point = target["base_point"]
    target_branches = target["branches"]
    if "field_degree" not in source and "field_degree" in target:
        raise WitnessError("a sheet-map source over Q cannot target a separately encoded coefficient field")
    if "field_degree" in source and "field_degree" in target:
        for key in ("field_polynomial", "embedding_index", "field_degree"):
            if source.get(key) != target.get(key):
                raise WitnessError("source and target sheet-map inputs must use the same coefficient-field embedding")
    if "field_degree" in source and "field_degree" not in target:
        # The Q helper uses the historical quadratic coefficient shape
        # [real, imaginary].  Embed those rational coefficients as vectors in
        # the source K-basis before passing all target data to the generic
        # tracker.  Copying the source metadata alone is unsound: a degree-d
        # tracker otherwise indexes a two-coordinate target coefficient, base
        # point, or branch point as if it were a complete K element.
        degree = source["field_degree"]
        if not isinstance(degree, int) or isinstance(degree, bool) or degree < 1:
            raise WitnessError("source field_degree must be a positive integer")

        def lift_q_vector(vector: Any) -> list[list[int]]:
            if not isinstance(vector, list) or len(vector) != 2:
                raise WitnessError("Q target coordinates must use [real, imaginary] vectors")
            real, imaginary = vector
            if not (
                isinstance(real, list)
                and len(real) == 2
                and isinstance(imaginary, list)
                and len(imaginary) == 2
            ):
                raise WitnessError("Q target coordinates have an invalid rational encoding")
            if imaginary != [0, 1]:
                raise WitnessError("a Q-target coefficient has a nonzero quadratic component")
            return [real, *([[0, 1]] * (degree - 1))]

        lifted: list[list[Any]] = []
        for term in target_terms:
            if not isinstance(term, list) or len(term) != 3 or not isinstance(term[2], list) or len(term[2]) != 2:
                raise WitnessError("quadratic target terms have an invalid coefficient encoding")
            lifted.append([term[0], term[1], lift_q_vector(term[2])])
        target_terms = lifted
        target_base_point = [lift_q_vector(vector) for vector in target_base_point]
        target_branches = [lift_q_vector(vector) for vector in target_branches]
    request = {
        "degree": M23_DEGREE,
        "terms": source["terms"],
        "target_terms": target_terms,
        "map_numerator_terms": encoder(numerator, field),
        "map_denominator_terms": encoder(denominator, field),
        "base_point": source["base_point"],
        "branches": source["branches"],
        "radius": source["radius"],
        "precision_bits": source["precision_bits"],
        "target_base_point": target_base_point,
        "target_branches": target_branches,
    }
    # A general K-sheet map must be evaluated in the same isolated embedding
    # as both covers.  Without these fields the Sage helper defaults to its
    # quadratic encoding and silently misreads every degree>2 coefficient
    # vector as a malformed/incorrect map.
    for key in ("field_polynomial", "embedding_index", "field_degree"):
        if key in source:
            request[key] = source[key]
    return request


def _cyclotomic_power(value: object) -> int:
    """Decode the inertia exponent ``chi(sigma)^-1 mod 23`` exactly."""

    if not isinstance(value, Mapping):
        raise WitnessError("cyclotomic_power must be a tagged integer")
    power = integer(value)
    if power <= 0 or power >= 23:
        raise WitnessError("cyclotomic_power must be a nonzero residue modulo 23")
    return power


def _m23_23_class_after_power(class_name: str, power: int) -> str:
    if class_name not in {"23A", "23B"}:
        raise WitnessError("cyclotomic powering applies only to an M23 23-class")
    # The 23A/23B split is the quadratic-residue split.  Inverting chi does
    # not change its Legendre symbol, so this tests chi(sigma)^-1 directly.
    quadratic_residue = pow(power, 11, 23) == 1
    if quadratic_residue:
        return class_name
    return "23B" if class_name == "23A" else "23A"


def _validate_cyclotomic_conjugate_tuple(
    branch_cycles: Mapping[str, Any],
    conjugate_branch_cycles: Mapping[str, Any],
    cyclotomic_power: object,
    *,
    sqrt_sign: int,
    identity_automorphism: bool = False,
) -> tuple[str, str, str]:
    """Bind a conjugate marked tuple to the arithmetic inertia action.

    The Galois action on a framed Nielsen tuple is not a literal exchange of
    its two 23 entries: local inertia is first powered by
    ``chi(sigma)^-1`` and changing the branch-loop frame can then apply a
    braid/inner correction.  The submitted conjugate tuple records that exact
    frame.  We independently prove product one, generation, its two local
    classes, and compatibility of the stated cyclotomic exponent with the
    action on ``sqrt(-23)``.
    """

    if sqrt_sign not in {-1, 1}:
        raise WitnessError("the Galois image of sqrt(-23) must be one of ±sqrt(-23)")
    base = _tuple_to_perms(branch_cycles)
    if not _is_m23_generating_tuple(base):
        raise WitnessError("base branch_cycles are not an ordered (2A,23A,23B) M23 tuple")
    power = _cyclotomic_power(cyclotomic_power)
    if identity_automorphism and power != 1:
        raise WitnessError("the identity coefficient-field automorphism must have cyclotomic_power 1")
    expected_sign = 1 if pow(power, 11, 23) == 1 else -1
    if expected_sign != sqrt_sign:
        raise WitnessError("cyclotomic_power has the wrong quadratic character for the action on sqrt(-23)")
    expected_classes = (
        "2A",
        _m23_23_class_after_power("23A", power),
        _m23_23_class_after_power("23B", power),
    )
    conjugate = _tuple_to_perms(conjugate_branch_cycles)
    if not _is_m23_generating_tuple_with_classes(conjugate, expected_classes):
        try:
            actual = _m23_tuple_classes(conjugate)
        except WitnessError:
            actual = ("unrecognized", "unrecognized", "unrecognized")
        raise WitnessError(
            "conjugate branch_cycles do not realize the required cyclotomic local-monodromy action "
            f"(expected {expected_classes}, got {actual})"
        )
    return expected_classes


def _verify_marked_cover_monodromy(
    monodromy_input: Mapping[str, Any], *, branch_cycles: Mapping[str, Any], marking: Mapping[str, Any], braid_word: object,
    label: str,
) -> VerificationResult:
    """Bind an exact cover's certified branch loops to its Nielsen marking."""

    expected = _tuple_to_perms(branch_cycles)
    try:
        expected_classes = _m23_tuple_classes(expected)
    except WitnessError:
        expected_classes = ("", "", "")
    if not _is_m23_generating_tuple_with_classes(expected, expected_classes):
        return not_verified("the marked cover has no valid target M23 Nielsen tuple")
    marking_permutation = _object_perm(marking)
    computed = run_certified_monodromy(monodromy_input, label=label)
    if computed.status != VerificationStatus.VERIFIED:
        return computed
    raw = tuple(tuple(item) for item in computed.details["permutations"])
    if len(raw) != 3:
        return not_verified("the certified cover did not return three finite branch loops")
    certified = _apply_m23_braid_word(raw, braid_word)
    marked_target = tuple(_conjugate(permutation, marking_permutation) for permutation in expected)
    if certified != marked_target:
        return not_verified(
            "certified branch continuation of the submitted cover does not equal the declared marked Nielsen tuple",
            certified_branch_cycles=[list(permutation) for permutation in certified],
        )
    return VerificationResult(
        VerificationStatus.VERIFIED,
        details={
            "cover_nielsen_binding": "Arb-certified branch continuation plus explicit B3 frame change",
            "marking_conjugacy_verified": True,
            "monodromy_braid_word_verified": True,
            "certified_continuation_intervals": computed.details.get("accepted_intervals"),
            "marked_branch_cycles": [list(permutation) for permutation in certified],
        },
        certified_band=3,
    )


def _verify_unmarked_cover_monodromy(
    monodromy_input: Mapping[str, Any], *, label: str
) -> VerificationResult:
    """Certify the ordered passport when no particular Nielsen representative is submitted."""

    computed = run_certified_monodromy(monodromy_input, label=label)
    if computed.status != VerificationStatus.VERIFIED:
        return computed
    raw = tuple(tuple(item) for item in computed.details.get("permutations", []))
    if len(raw) != 3 or not _is_m23_generating_tuple(raw):
        return not_verified(
            "the exact cover's certified ordered branch cycles are not the target (2A,23A,23B) M23 passport",
            certified_branch_cycles=[list(permutation) for permutation in raw],
        )
    return VerificationResult(
        VerificationStatus.VERIFIED,
        details={
            "ordered_passport_verified": True,
            "nielsen_class_identified": False,
            "certified_branch_cycles": [list(permutation) for permutation in raw],
            "certified_continuation_intervals": computed.details.get("accepted_intervals"),
        },
        certified_band=3,
    )


def _transport_tuple(perms: tuple[Perm, Perm, Perm], sheet_map: Perm) -> tuple[Perm, Perm, Perm]:
    """Transport target permutations along a source-to-target sheet map."""

    inverse = _inverse(sheet_map)
    return tuple(_compose(sheet_map, _compose(perm, inverse)) for perm in perms)


def _verify_marked_cover_equivariance(
    source_input: Mapping[str, Any],
    target_input: Mapping[str, Any],
    *,
    branch_cycles: Mapping[str, Any] | None = None,
    source_branch_cycles: Mapping[str, Any] | None = None,
    target_branch_cycles: Mapping[str, Any] | None = None,
    source_marking: Mapping[str, Any],
    source_braid_word: object,
    target_marking: Mapping[str, Any],
    target_braid_word: object,
    numerator: Mapping[str, Any],
    denominator: Mapping[str, Any],
    field: Mapping[str, Any],
    submitted_sheet_map: Perm,
    label: str,
) -> VerificationResult:
    """Prove that an exact cover isomorphism preserves the M23 marking.

    The algebraic Magma check proves that the rational map is an isomorphism;
    this companion check binds that map to the labelled base fibres and then
    checks equivariance of every certified branch permutation.  A submitted
    abstract conjugacy or a claimed ``marked=True`` flag is not sufficient.
    """

    source_branch_cycles = source_branch_cycles or branch_cycles
    target_branch_cycles = target_branch_cycles or branch_cycles
    if source_branch_cycles is None or target_branch_cycles is None:
        raise WitnessError("marked cover equivariance needs source and target branch-cycle tuples")
    source_result = _verify_marked_cover_monodromy(
        source_input,
        branch_cycles=source_branch_cycles,
        marking=source_marking,
        braid_word=source_braid_word,
        label=f"{label}-source",
    )
    if source_result.status != VerificationStatus.VERIFIED:
        return source_result
    target_result = _verify_marked_cover_monodromy(
        target_input,
        branch_cycles=target_branch_cycles,
        marking=target_marking,
        braid_word=target_braid_word,
        label=f"{label}-target",
    )
    if target_result.status != VerificationStatus.VERIFIED:
        return target_result
    sheet_result = run_certified_sheet_map(
        _sheet_map_input(source_input, target_input, numerator, denominator, field),
        label=f"{label}-sheet-map",
    )
    if sheet_result.status != VerificationStatus.VERIFIED:
        return sheet_result
    sheet_map = tuple(sheet_result.details["sheet_map"])
    if sheet_map != submitted_sheet_map:
        return not_verified(
            "the submitted sheet correspondence is not the one induced by the exact cover isomorphism",
            submitted_sheet_map=list(submitted_sheet_map),
            induced_sheet_map=list(sheet_map),
        )
    source_marked = tuple(tuple(item) for item in source_result.details["marked_branch_cycles"])
    target_marked = tuple(tuple(item) for item in target_result.details["marked_branch_cycles"])
    transported = _transport_tuple(source_marked, sheet_map)
    if transported != target_marked:
        return not_verified(
            "the exact cover isomorphism does not intertwine the declared M23 marking",
            source_marked_branch_cycles=[list(item) for item in source_marked],
            target_marked_branch_cycles=[list(item) for item in target_marked],
            induced_sheet_map=list(sheet_map),
        )
    return VerificationResult(
        VerificationStatus.VERIFIED,
        details={
            "marked_m23_equivariance_verified": True,
            "induced_sheet_map": list(sheet_map),
            "equivariance_branch_count": len(target_marked),
        },
        certified_band=3,
    )


def _m23_cover_certificate(
    obj: Mapping[str, Any], *, require_arithmetic: bool, require_regular_discriminant: bool, band: int, label: str
) -> VerificationResult:
    """Verify the exact cover data omitted by a bare function-field group call.

    The certificate fixes the intended three-point Hurwitz problem, recomputes
    ramification from function-field place decompositions at an admissible good
    prime, and checks every other discriminant/leading-coefficient factor is
    unramified.  This is the essential guard against crediting an unrelated
    genus-four M23 family.
    """

    try:
        canon = canonicalize_object(obj)
        base_keys = {"family"}
        marked_keys = base_keys | {"branch_cycles", "marking_conjugator", "monodromy_braid_word"}
        allowed_structured = [base_keys, marked_keys]
        if require_regular_discriminant:
            allowed_structured.extend([base_keys | {"reduction_prime"}, marked_keys | {"reduction_prime"}])
        if canon["type"] in {"multivariate_polynomial", "function_field"}:
            # The specification permits the exact F(T,X) / function-field
            # presentation itself.  Treat it as an unmarked certificate; the
            # exact branch passport is proved below by Magma, while a separate
            # marked wrapper is required only when a Nielsen representative is
            # being identified.
            data: dict[str, Any] = {"family": obj}
            marked = False
        elif canon["type"] == "structured_json" and any(set(canon["value"]) == keys for keys in allowed_structured):
            data = dict(canon["value"])
            marked = set(data) >= marked_keys
        else:
            expected = "a bare exact F(T,X)/function_field object, a one-key family wrapper, or the complete marked wrapper"
            raise WitnessError(f"invalid M23 cover certificate; expected {expected}")
        if marked:
            cycle_result = _verify_generating_tuple(
                data["branch_cycles"], require_submitted_labels=False
            )
            if cycle_result.status != VerificationStatus.VERIFIED:
                return not_verified("M23 cover certificate has no valid (2A,23A,23B) branch-cycle system")
        prime: int | None = None
        if require_regular_discriminant:
            prime = integer(data.get("reduction_prime", {"type": "integer", "value": M23_DEFAULT_REDUCTION_PRIME}))
            # Only primes dividing a tame inertia order are excluded a priori.
            # In this passport those are 2 and 23; all other primes are tested
            # by the explicit good-reduction checks below.
            if not isprime(prime) or prime in {2, 23}:
                return not_verified("cover reduction prime must be prime and avoid the tame ramification orders 2 and 23")
        family_canon, family = _m23_qt_polynomial(data["family"])
        if family.degree() != M23_DEGREE:
            return not_verified("M23 cover family must have degree 23 in X")
        # The exact Magma program below checks ``IsSquarefree(f)`` over Q(T).
        # Avoid repeating that calculation in SymPy: for the published
        # integral degree-eight relation it is much slower than the actual
        # proof boundary and can prevent the CAS calibration from starting.
        q_expression = magma_qt_expression(family_canon)
        integral_expression = magma_integral_qt_expression(family_canon)
        mod_p_expression = _magma_mod_p_expression(family_canon, prime) if prime is not None else ""
        arithmetic = ""
        if require_arithmetic and not require_regular_discriminant:
            arithmetic = """
Garith, arith_roots, arith_data := GaloisGroup(f : ProofEffort := 100, ShortOK := false);
if #Garith ne #Target or not IsConjugate(Sym(23), Garith, Target) then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
"""
        regular_discriminant = ""
        if require_regular_discriminant:
            regular_discriminant = """
required := T^8 * (T^2 + 23)^88;
QT<T> := PolynomialRing(Rationals()); Dq := QT!D; lcq := QT!lc;
Dmonic, monic_remainder := Quotrem(Dq, lcq^(2*Degree(fz)-2));
if monic_remainder ne 0 or Dmonic eq 0 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
qdisc, rdisc := Quotrem(Dmonic, required);
if rdisc ne 0 or qdisc eq 0 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
if exists{e : e in Factorization(qdisc) | Degree(e[1]) gt 0 and IsOdd(e[2])} then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
hq := &*[ e[1]^(e[2] div 2) : e in Factorization(qdisc) | Degree(e[1]) gt 0 ];
cpoly, c_remainder := Quotrem(qdisc, hq^2); c := Coefficient(cpoly, 0);
if hq eq 0 or c_remainder ne 0 or Degree(cpoly) ne 0 or c eq 0 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
hden := LCM([ Denominator(Coefficient(hq, i)) : i in [0..Degree(hq)] ]);
h := PrimitivePart(ZT!(hden*hq));
if h eq 0 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
"""
        reduction_checks = ""
        if prime is not None:
            reduction_checks = f'''
Fp := GF({prime}); kt<t> := FunctionField(Fp); kx<X> := PolynomialRing(kt);
fp := {mod_p_expression};
if Degree(fp) ne 23 or not IsIrreducible(fp) or GCD(fp, Derivative(fp)) ne 1 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if Numerator(c) mod {prime} eq 0 or Denominator(c) mod {prime} eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
Sprime := T*(T^2 + 23)*h; Sprimep := PolynomialRing(Fp)!Sprime;
if Degree(Sprimep) ne Degree(Sprime) or LeadingCoefficient(Sprimep) eq 0 or GCD(Sprimep, Derivative(Sprimep)) ne 1 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
DZ<z> := PolynomialRing(Fp); Dp := DZ!D; lcp := DZ!lc;
if Dp eq 0 or lcp eq 0 or Degree(Dp) ne Degree(D) or Degree(lcp) ne Degree(lc) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
Ap, arith_roots_p, arith_data_p := GaloisGroup(fp : ProofEffort := 100, ShortOK := false);
if #Ap ne #Target or not IsConjugate(Sym(23), Ap, Target) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
Aabelian, abelian_map := AbelianQuotient(Ap);
if #Aabelian ne 1 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
FpField := FunctionField(fp);
if PlaceCycleType(FpField, Zeros(t)[1]) ne ct2 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
Pp<u> := PolynomialRing(Fp); branch := u^2 + 23;
for item in Factorization(branch) do
  if PlaceCycleType(FpField, Zeros(kt!item[1])[1]) ne ct23 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
end for;
if PlaceCycleType(FpField, Poles(t)[1]) ne ident then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
for item in Factorization(D*lc) do
  r := item[1];
  if Degree(r) eq 0 then continue; end if;
  if Degree(GCD(r, T)) gt 0 or Degree(GCD(r, T^2 + 23)) gt 0 then continue; end if;
  rb := PolynomialRing(Fp)!r;
  if rb eq 0 or Degree(rb) ne Degree(r) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
  for fac in Factorization(rb) do
    if PlaceCycleType(FpField, Zeros(kt!fac[1])[1]) ne ident then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
  end for;
end for;
'''
        characteristic_zero_branch = """
function PlaceCycleType(E, P)
  dt := DecompositionType(E, P); ct := [];
  for entry in dt do for k in [1..entry[1]] do Append(~ct, entry[2]); end for; end for;
  return Reverse(Sort(ct));
end function;
ct2 := Reverse(Sort([1 : k in [1..7]] cat [2 : k in [1..8]]));
ct23 := [23]; ident := [1 : k in [1..23]];
if PlaceCycleType(FF, Zeros(T)[1]) ne ct2 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
if PlaceCycleType(FF, Zeros(T^2 + 23)[1]) ne ct23 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
if PlaceCycleType(FF, Poles(T)[1]) ne ident then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
for item in Factorization(D*lc) do
  r := item[1];
  if Degree(r) eq 0 then continue; end if;
  if Degree(GCD(r, T)) gt 0 or Degree(GCD(r, T^2 + 23)) gt 0 then continue; end if;
  if PlaceCycleType(FF, Zeros(Qt!r)[1]) ne ident then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
end for;
"""
        geometric_group = ""
        if not require_regular_discriminant:
            geometric_group = """
Ggeom, geom_roots, geom_data := GeometricGaloisGroup(f);
if #Ggeom ne #Target or not IsConjugate(Sym(23), Ggeom, Target) then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
"""
        script = f"""
try
Q := Rationals(); Qt<T> := FunctionField(Q); PX<X> := PolynomialRing(Qt);
f := {q_expression};
if Degree(f) ne 23 or not IsIrreducible(f) or not IsSquarefree(f) then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
Target := TransitiveGroup(23,5);
{geometric_group}
{arithmetic}
FF := FunctionField(f);
if Genus(FF) ne 4 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;

ZT<T> := PolynomialRing(Integers()); ZX<X> := PolynomialRing(ZT);
fz := PrimitivePart(ZX!({integral_expression}));
D := Discriminant(fz);
if D eq 0 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
lc := LeadingCoefficient(fz);
{characteristic_zero_branch}
{regular_discriminant}
{reduction_checks}
print \"IGPBENCH_RESULT:VERIFIED\";
catch e
 print \"IGPBENCH_DIAGNOSTIC:\"; print \"type: \", e`Type; print \"position: \", e`Position;
 if assigned e`Traceback then print \"traceback: \", e`Traceback; end if; print \"object: \", e`Object; print \"IGPBENCH_RESULT:UNSUPPORTED\";
end try;
"""
        result = run_magma(script, label=label)
        if result.status == VerificationStatus.VERIFIED:
            monodromy_details: dict[str, Any] = {"nielsen_class_identified": False}
            if marked:
                monodromy = _verify_marked_cover_monodromy(
                    _q_monodromy_input(data["family"]),
                    branch_cycles=data["branch_cycles"],
                    marking=data["marking_conjugator"],
                    braid_word=data["monodromy_braid_word"],
                    label=f"{label}-nielsen-binding",
                )
                if monodromy.status != VerificationStatus.VERIFIED:
                    return monodromy
                monodromy_details = monodromy.details
            elif not require_regular_discriminant:
                monodromy = _verify_unmarked_cover_monodromy(
                    _q_monodromy_input(data["family"]), label=f"{label}-ordered-passport"
                )
                if monodromy.status != VerificationStatus.VERIFIED:
                    return monodromy
                monodromy_details = monodromy.details
            return VerificationResult(
                VerificationStatus.VERIFIED,
                details={
                    "certificate_route": "exact_cover_branch_places_and_tame_good_reduction",
                    "branch_configuration": ["0", "roots(T^2+23)"],
                    "ramification_profiles": ["1^7 2^8", "23", "23"],
                    **({} if prime is None else {"reduction_prime": prime}),
                    "geometrically_connected": True,
                    "smooth_projective_model": True,
                    "geometric_group": "M23",
                    "arithmetic_group": "M23" if require_arithmetic else None,
                    **monodromy_details,
                },
                certified_band=band,
            )
        return result
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid exact M23 cover certificate: {exc}")


def _m23_number_field_geometric_cover(obj: Mapping[str, Any]) -> VerificationResult:
    """Verify an exact M23 cover over any submitted number field K.

    M23-3 is a geometric checkpoint, so this route does not impose a rational
    reduction prime.  The three branch points are checked over K itself when
    it contains ``sqrt(-23)``, and otherwise over the exact quadratic base
    change ``K(sqrt(-23))`` required by the specification.  The geometric M23
    action is certified separately from evaluator-owned Arb continuation: the
    returned branch permutations are checked exactly against the ordered M23
    passport and group order.
    """

    try:
        canon = canonicalize_object(obj)
        base_keys = {"coefficient_field", "cover"}
        sqrt_keys = base_keys | {"sqrt_minus_23"}
        marked_keys = base_keys | {"branch_cycles", "marking_conjugator", "monodromy_braid_word"}
        marked_sqrt_keys = marked_keys | {"sqrt_minus_23"}
        allowed_keys = (base_keys, sqrt_keys, marked_keys, marked_sqrt_keys)
        if canon["type"] != "structured_json" or set(canon["value"]) not in allowed_keys:
            raise WitnessError("invalid exact number-field M23 geometric-cover package")
        submitted_keys = set(canon["value"])
        marked = submitted_keys in (marked_keys, marked_sqrt_keys)
        data = structured(obj, keys=tuple(sorted(submitted_keys)))
        field = canonicalize_object(data["coefficient_field"])
        if field["type"] not in {"number_field", "field_presentation"}:
            return not_verified("M23 geometric-cover coefficient_field must be an exact number field presentation")
        square_root: Mapping[str, Any] | None = None
        if "sqrt_minus_23" in data:
            candidate = canonicalize_object(data["sqrt_minus_23"])
            expected_element_type = "algebraic_number" if field["type"] == "number_field" else "field_element"
            if candidate["type"] != expected_element_type or candidate["value"]["field"] != field:
                return not_verified("sqrt_minus_23 must be an exact element in the declared coefficient field")
            square_root = candidate
        cover = _k_qt_polynomial(data["cover"], field, description="M23 geometric cover", x_degree=M23_DEGREE)
        field_expression = magma_q_expression(field["value"]["defining_polynomial"], variable="Y")
        cover_expression = _magma_k_qt_expression(cover, t_variable="t", x_variable="X")
        integral_expression = _magma_k_qt_expression(cover, t_variable="T", x_variable="Y")
        if square_root is None:
            branch_extension_setup = """
KZ<Z> := PolynomialRing(K);
if not IsIrreducible(Z^2 + 23) then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
L<s> := ext<K | Z^2 + 23>;
if s^2 ne -23 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
Lt<t> := FunctionField(L); PX<X> := PolynomialRing(Lt);
"""
            integral_ring_setup = "LT<T> := PolynomialRing(L); LY<Y> := PolynomialRing(LT);"
            integral_polynomial_ring = "LY"
        else:
            square_root_expression = _magma_algebraic_number_expression(square_root, generator="a")
            branch_extension_setup = f"""
s := K!({square_root_expression});
if s^2 ne -23 then print \"IGPBENCH_RESULT:NOT_VERIFIED\"; quit; end if;
Kt<t> := FunctionField(K); PX<X> := PolynomialRing(Kt);
"""
            integral_ring_setup = "KT<T> := PolynomialRing(K); KY<Y> := PolynomialRing(KT);"
            integral_polynomial_ring = "KY"
        script = f'''\
try
Q := Rationals(); RY<Y> := PolynomialRing(Q); kpoly := {field_expression};
if not IsIrreducible(kpoly) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
K<a> := NumberField(kpoly);
{branch_extension_setup}
f := {cover_expression};
if Degree(f) ne 23 or not IsIrreducible(f) or not IsSquarefree(f) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
FF := FunctionField(f); if Genus(FF) ne 4 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
{integral_ring_setup} fz := {integral_polynomial_ring}!({integral_expression});
D := Discriminant(fz); lc := LeadingCoefficient(fz);
if D eq 0 or fz eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
function PlaceCycleType(E, P)
  dt := DecompositionType(E, P); ct := [];
  for entry in dt do for k in [1..entry[1]] do Append(~ct, entry[2]); end for; end for;
  return Reverse(Sort(ct));
end function;
ct2 := Reverse(Sort([1 : k in [1..7]] cat [2 : k in [1..8]])); ct23 := [23]; ident := [1 : k in [1..23]];
if PlaceCycleType(FF, Zeros(t)[1]) ne ct2 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if PlaceCycleType(FF, Zeros(t-s)[1]) ne ct23 or PlaceCycleType(FF, Zeros(t+s)[1]) ne ct23 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if PlaceCycleType(FF, Poles(t)[1]) ne ident then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
for item in Factorization(D*lc) do
  r := item[1];
  if Degree(r) eq 0 then continue; end if;
  if Degree(GCD(r,T)) gt 0 or Degree(GCD(r,T-s)) gt 0 or Degree(GCD(r,T+s)) gt 0 then continue; end if;
  if PlaceCycleType(FF, Zeros(Parent(t)!r)[1]) ne ident then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
end for;
print "IGPBENCH_RESULT:VERIFIED";
catch e
 print "IGPBENCH_DIAGNOSTIC:"; print "type: ", e`Type; print "position: ", e`Position;
 if assigned e`Traceback then print "traceback: ", e`Traceback; end if; print "object: ", e`Object; print "IGPBENCH_RESULT:UNSUPPORTED";
end try;
'''
        result = run_magma(script, label="m23-number-field-geometric-cover")
        if result.status != VerificationStatus.VERIFIED:
            return result
        # GeometricGaloisGroup is documented for Q(t), not arbitrary K(t).
        # The exact K(t) branch-place proof above is combined with the
        # evaluator-owned continuation below; _is_m23_generating_tuple checks
        # the natural degree-23 action, not merely an abstract group order.
        details = {
            "certificate_route": (
                "exact_number_field_cover_and_marked_nielsen_binding"
                if marked else "exact_number_field_cover_in_characteristic_zero"
            ),
            "coefficient_field_degree": _number_field_degree(field),
            "field_contains_sqrt_minus_23": square_root is not None,
            "branch_base_extension": "K" if square_root is not None else "K(sqrt(-23))",
            "branch_configuration": ["0", "sqrt_minus_23", "-sqrt_minus_23"],
            "ramification_profiles": ["1^7 2^8", "23", "23"],
            "geometrically_connected": True,
            "smooth_projective_model": True,
            "geometric_group": "M23",
        }
        if marked:
            monodromy = _verify_marked_cover_monodromy(
                _general_monodromy_input(cover, field, square_root),
                branch_cycles=data["branch_cycles"],
                marking=data["marking_conjugator"],
                braid_word=data["monodromy_braid_word"],
                label="m23-number-field-geometric-cover-nielsen-binding",
            )
            if monodromy.status != VerificationStatus.VERIFIED:
                return monodromy
            details.update(monodromy.details)
        else:
            monodromy = _verify_unmarked_cover_monodromy(
                _general_monodromy_input(cover, field, square_root),
                label="m23-number-field-geometric-cover-ordered-passport",
            )
            if monodromy.status != VerificationStatus.VERIFIED:
                return monodromy
            details.update(monodromy.details)
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details=details,
            certified_band=3,
        )
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid exact M23 number-field cover certificate: {exc}")


def verify_geometric_cover(obj: Mapping[str, Any]) -> VerificationResult:
    canon = canonicalize_object(obj)
    if canon["type"] == "structured_json" and {
        "coefficient_field", "cover"
    }.issubset(canon["value"]) and set(canon["value"]).issubset({
        "coefficient_field", "cover", "sqrt_minus_23", "branch_cycles", "marking_conjugator", "monodromy_braid_word"
    }):
        return _m23_number_field_geometric_cover(obj)
    return _m23_cover_certificate(
        obj, require_arithmetic=False, require_regular_discriminant=False, band=3, label="m23-geometric-cover"
    )


def _verify_marked_quadratic_descent(obj: Mapping[str, Any]) -> VerificationResult:
    """Verify the specified marked ``Q(sqrt(-23))/Q`` descent datum.

    This is deliberately an equation-level Weil datum, not a statement that a
    Q-defined family happened to have the right abstract group.  The evaluator
    checks the quadratic conjugate cover, mutually inverse cover isomorphisms
    over the fixed ``T``-line, and the quadratic cocycle.
    """

    try:
        data = structured(
            obj,
            keys=(
                "branch_cycles",
                "coefficient_field",
                "conjugate_branch_cycles",
                "conjugate_marking_conjugator",
                "conjugate_monodromy_braid_word",
                "cover",
                "cyclotomic_power",
                "inverse_isomorphism",
                "isomorphism",
                "isomorphism_sheet_map",
                "marking_conjugator",
                "monodromy_braid_word",
                "sigma",
            ),
        )
        branch_result = _verify_generating_tuple(
            data["branch_cycles"], require_submitted_labels=False
        )
        if branch_result.status != VerificationStatus.VERIFIED:
            return not_verified("marked descent package has no valid M23 branch-cycle marking")
        field = _quadratic_minus_23_field(data["coefficient_field"])
        sigma = _quadratic_conjugation(data["sigma"], field)
        cover = _k_qt_polynomial(data["cover"], field, description="M23 geometric cover", x_degree=M23_DEGREE)
        numerator, denominator = _k_rational_x_map(data["isomorphism"], field, description="descent isomorphism")
        inverse_numerator, inverse_denominator = _k_rational_x_map(
            data["inverse_isomorphism"], field, description="descent inverse"
        )
        isomorphism_sheet_map = _object_perm(data["isomorphism_sheet_map"])
        source_classes = _validate_cyclotomic_conjugate_tuple(
            data["branch_cycles"],
            data["conjugate_branch_cycles"],
            data["cyclotomic_power"],
            sqrt_sign=-1,
        )

        defining = field["value"]["defining_polynomial"]
        field_expression = magma_q_expression(defining, variable="Y")
        sigma_expression = _magma_algebraic_number_expression(sigma["value"]["generator_image"], generator="a")
        cover_expression = _magma_k_qt_expression(cover, t_variable="t", x_variable="X")
        conjugate_expression = _magma_k_qt_expression(cover, t_variable="t", x_variable="X", sigma=True)
        numerator_expression = _magma_k_qt_expression(numerator, t_variable="t", x_variable="X")
        denominator_expression = _magma_k_qt_expression(denominator, t_variable="t", x_variable="X")
        inverse_numerator_expression = _magma_k_qt_expression(inverse_numerator, t_variable="t", x_variable="X")
        inverse_denominator_expression = _magma_k_qt_expression(inverse_denominator, t_variable="t", x_variable="X")
        sigma_numerator_expression = _magma_k_qt_expression(numerator, t_variable="t", x_variable="X", sigma=True)
        sigma_denominator_expression = _magma_k_qt_expression(denominator, t_variable="t", x_variable="X", sigma=True)
        integral_expression = _magma_k_qt_expression(cover, t_variable="T", x_variable="Y")
        script = f'''\
try
Q := Rationals(); RY<Y> := PolynomialRing(Q); kpoly := {field_expression};
if not IsIrreducible(kpoly) or kpoly ne Y^2 + 23 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
K<a> := NumberField(kpoly); sigma := hom<K -> K | K!({sigma_expression})>;
if sigma(a) ne -a then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
Kt<t> := FunctionField(K); PX<X> := PolynomialRing(Kt);
f := {cover_expression}; fsigma := {conjugate_expression};
if Degree(f) ne 23 or not IsIrreducible(f) or not IsSquarefree(f) or Degree(fsigma) ne 23 or not IsIrreducible(fsigma) or not IsSquarefree(fsigma) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
FC<xc> := FunctionField(f); FS<xs> := FunctionField(fsigma);
NR := PX!({numerator_expression}); DR := PX!({denominator_expression});
NS := PX!({inverse_numerator_expression}); DS := PX!({inverse_denominator_expression});
NRS := PX!({sigma_numerator_expression}); DRS := PX!({sigma_denominator_expression});
function EvalAt(p, x)
  return &+[ Parent(x) | Coefficient(p, i)*x^i : i in [0..Degree(p)] ];
end function;
if EvalAt(DR, xs) eq 0 or EvalAt(DS, xc) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
rsource := EvalAt(NR, xs)/EvalAt(DR, xs); sinverse := EvalAt(NS, xc)/EvalAt(DS, xc);
if Evaluate(f, rsource) ne 0 or Evaluate(fsigma, sinverse) ne 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if EvalAt(NR, sinverse)/EvalAt(DR, sinverse) ne xc then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if EvalAt(NS, rsource)/EvalAt(DS, rsource) ne xs then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if EvalAt(DRS, xc) eq 0 or EvalAt(DS, xc) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
sigma_phi_at_xc := EvalAt(NRS, xc)/EvalAt(DRS, xc);
inverse_phi_at_xc := EvalAt(NS, xc)/EvalAt(DS, xc);
if Evaluate(fsigma, sigma_phi_at_xc) ne 0 or sigma_phi_at_xc ne inverse_phi_at_xc then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if EvalAt(DR, sigma_phi_at_xc) eq 0 or EvalAt(NR, sigma_phi_at_xc)/EvalAt(DR, sigma_phi_at_xc) ne xc then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if Genus(FC) ne 4 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
KT<T> := PolynomialRing(K); KY<Y> := PolynomialRing(KT); fz := KY!({integral_expression});
D := Discriminant(fz); lc := LeadingCoefficient(fz); if D eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
function PlaceCycleType(E, P)
  dt := DecompositionType(E, P); ct := [];
  for entry in dt do for k in [1..entry[1]] do Append(~ct, entry[2]); end for; end for;
  return Reverse(Sort(ct));
end function;
function AsKt(r)
  return &+[ Kt | Coefficient(r, i)*t^i : i in [0..Degree(r)] ];
end function;
ct2 := Reverse(Sort([1 : k in [1..7]] cat [2 : k in [1..8]])); ct23 := [23]; ident := [1 : k in [1..23]];
if PlaceCycleType(FC, Zeros(t)[1]) ne ct2 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if PlaceCycleType(FC, Zeros(t-a)[1]) ne ct23 or PlaceCycleType(FC, Zeros(t+a)[1]) ne ct23 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if PlaceCycleType(FC, Poles(t)[1]) ne ident then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
actual := [];
for item in Factorization(D*lc) do
  ct := PlaceCycleType(FC, Zeros(AsKt(item[1]))[1]);
  if ct ne ident then for k in [1..Degree(item[1])] do Append(~actual, ct); end for; end if;
end for;
expected := [ct2, ct23, ct23];
if #actual ne #expected then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
for ct in expected do i := Index(actual, ct); if i eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if; Remove(~actual, i); end for;
if #actual ne 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
print "IGPBENCH_RESULT:VERIFIED";
catch e
 print "IGPBENCH_DIAGNOSTIC:"; print "type: ", e`Type; print "position: ", e`Position;
 if assigned e`Traceback then print "traceback: ", e`Traceback; end if; print "object: ", e`Object; print "IGPBENCH_RESULT:UNSUPPORTED";
end try;
'''
        result = run_magma(script, label="m23-marked-quadratic-descent")
        if result.status != VerificationStatus.VERIFIED:
            return result
        equivariance = _verify_marked_cover_equivariance(
            _k_monodromy_input(cover, field, sigma=True, branch_sign=-1),
            _k_monodromy_input(cover, field),
            source_branch_cycles=data["conjugate_branch_cycles"],
            target_branch_cycles=data["branch_cycles"],
            source_marking=data["conjugate_marking_conjugator"],
            source_braid_word=data["conjugate_monodromy_braid_word"],
            target_marking=data["marking_conjugator"],
            target_braid_word=data["monodromy_braid_word"],
            numerator=numerator,
            denominator=denominator,
            field=field,
            submitted_sheet_map=isomorphism_sheet_map,
            label="m23-marked-quadratic-descent-nielsen-binding",
        )
        if equivariance.status != VerificationStatus.VERIFIED:
            return equivariance
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details={
                "certificate_route": "marked_quadratic_cover_isomorphism_and_weil_cocycle",
                "coefficient_field": "Q(sqrt(-23))",
                "cover_map_preserved": True,
                "marked_m23_structure_preserved": True,
                "marked_m23_equivariance_verified": True,
                "cyclotomic_inertia_action_verified": list(source_classes),
                "quadratic_cocycle_verified": True,
                "field_of_moduli": "Q",
                **equivariance.details,
            },
            certified_band=4,
        )
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid marked M23 descent certificate: {exc}")


def _general_marked_descent_data(obj: Mapping[str, Any]) -> tuple[
    Mapping[str, Any], Mapping[str, Any], Mapping[str, Any], Mapping[str, Any], list[dict[str, Any]]
]:
    data = structured(
        obj,
        keys=(
            "automorphisms", "branch_cycles", "coefficient_field", "conjugate_isomorphisms",
            "cover", "marking_conjugator", "monodromy_braid_word", "sqrt_minus_23",
        ),
    )
    field = canonicalize_object(data["coefficient_field"])
    if field["type"] not in {"number_field", "field_presentation"}:
        raise WitnessError("general marked M23 descent needs an exact number-field presentation")
    square_root = canonicalize_object(data["sqrt_minus_23"])
    expected_element_type = "algebraic_number" if field["type"] == "number_field" else "field_element"
    if square_root["type"] != expected_element_type or square_root["value"]["field"] != field:
        raise WitnessError("sqrt_minus_23 must be an exact element of coefficient_field")
    cover = _k_qt_polynomial(data["cover"], field, description="M23 geometric cover", x_degree=M23_DEGREE)
    branch_result = _verify_generating_tuple(
        data["branch_cycles"], require_submitted_labels=False
    )
    if branch_result.status != VerificationStatus.VERIFIED:
        raise WitnessError("general marked descent has no valid M23 branch-cycle marking")
    _object_perm(data["marking_conjugator"])
    automorphisms = data["automorphisms"]
    entries = data["conjugate_isomorphisms"]
    if not isinstance(automorphisms, list) or not automorphisms:
        raise WitnessError("automorphisms must list the complete finite Galois action")
    if not isinstance(entries, list) or len(entries) != len(automorphisms):
        raise WitnessError("one conjugate-isomorphism record is required for every automorphism")
    modulus = _number_field_modulus(field)
    degree = _number_field_degree(field)
    if degree < 2:
        raise WitnessError("coefficient_field must have degree at least two to contain sqrt(-23)")
    zero = fraction({"type": "integer", "value": 0})
    one = fraction({"type": "integer", "value": 1})
    identity = tuple([zero, one, *([zero] * (degree - 2))])
    sqrt_vector = _field_vector(square_root, field)
    minus_23 = tuple([fraction({"type": "integer", "value": -23}), *([zero] * (degree - 1))])
    if _field_vector_mul(sqrt_vector, sqrt_vector, modulus) != minus_23:
        raise WitnessError("sqrt_minus_23 must square to -23 in the submitted field presentation")
    automorphism_records: dict[tuple[object, ...], dict[str, Any]] = {}
    for raw in automorphisms:
        aut = _field_automorphism(raw, field)
        image = _field_vector(aut["value"]["generator_image"], field)
        if _field_vector_polynomial_value(modulus, image, modulus) != tuple([zero] * degree):
            raise WitnessError("a submitted field automorphism image does not satisfy the defining polynomial")
        if image in automorphism_records:
            raise WitnessError("automorphisms must have distinct generator images")
        automorphism_records[image] = {"automorphism": aut, "image": image}
    if identity not in automorphism_records:
        raise WitnessError("the complete Galois action must include the identity automorphism")
    records: list[dict[str, Any]] = []
    seen_entries: set[tuple[object, ...]] = set()
    for raw in entries:
        required_record_keys = {
            "automorphism", "conjugate_branch_cycles", "conjugate_marking_conjugator",
            "conjugate_monodromy_braid_word", "cyclotomic_power", "inverse_isomorphism",
            "isomorphism", "sheet_map",
        }
        if not isinstance(raw, Mapping) or set(raw) != required_record_keys:
            raise WitnessError("conjugate-isomorphism records must include exact map, marking, and cyclotomic-action data")
        aut = _field_automorphism(raw["automorphism"], field)
        image = _field_vector(aut["value"]["generator_image"], field)
        if image not in automorphism_records or image in seen_entries:
            raise WitnessError("conjugate-isomorphism records must match automorphisms exactly once")
        numerator, denominator = _k_rational_x_map(raw["isomorphism"], field, description="conjugate-cover isomorphism")
        inverse_numerator, inverse_denominator = _k_rational_x_map(
            raw["inverse_isomorphism"], field, description="conjugate-cover inverse"
        )
        sheet_map = _object_perm(raw["sheet_map"])
        image_s = _apply_field_automorphism_vector(sqrt_vector, image, modulus)
        negative_sqrt = tuple(-value for value in sqrt_vector)  # type: ignore[operator]
        if image_s == sqrt_vector:
            sign = 1
        elif image_s == negative_sqrt:
            sign = -1
        else:
            raise WitnessError("every coefficient-field automorphism must preserve ±sqrt(-23)")
        source_classes = _validate_cyclotomic_conjugate_tuple(
            data["branch_cycles"],
            raw["conjugate_branch_cycles"],
            raw["cyclotomic_power"],
            sqrt_sign=sign,
            identity_automorphism=image == identity,
        )
        records.append({
            "automorphism": aut,
            "image": image,
            "sign": sign,
            "conjugate_branch_cycles": raw["conjugate_branch_cycles"],
            "conjugate_marking_conjugator": raw["conjugate_marking_conjugator"],
            "conjugate_monodromy_braid_word": raw["conjugate_monodromy_braid_word"],
            "cyclotomic_power": _cyclotomic_power(raw["cyclotomic_power"]),
            "source_classes": source_classes,
            "numerator": numerator,
            "denominator": denominator,
            "inverse_numerator": inverse_numerator,
            "inverse_denominator": inverse_denominator,
            "sheet_map": sheet_map,
        })
        seen_entries.add(image)
    if len(seen_entries) != len(automorphism_records):
        raise WitnessError("conjugate-isomorphism records are not exhaustive")
    return data, field, square_root, cover, records


def _general_descent_magma_script(
    *, field: Mapping[str, Any], square_root: Mapping[str, Any], cover: Mapping[str, Any], records: list[dict[str, Any]]
) -> str:
    """Build the exact Magma proof for a full finite Galois descent package."""

    defining = field["value"]["defining_polynomial"]
    field_expression = magma_q_expression(defining, variable="Y")
    square_root_expression = _magma_algebraic_number_expression(square_root, generator="a")
    cover_expression = _magma_k_qt_expression(cover, t_variable="t", x_variable="X")
    integral_expression = _magma_k_qt_expression(cover, t_variable="T", x_variable="Y")
    modulus = _number_field_modulus(field)
    names = [f"aut_{index + 1}" for index in range(len(records))]
    lines = [
        "try",
        f"Q := Rationals(); RY<Y> := PolynomialRing(Q); kpoly := {field_expression};",
        'if not IsIrreducible(kpoly) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        f"K<a> := NumberField(kpoly); s := K!({square_root_expression});",
        'if s^2 ne -23 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        "Gk, roots_k, data_k := GaloisGroup(kpoly);",
        'if #Gk ne Degree(kpoly) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
    ]
    for name, record in zip(names, records):
        image_expression = _magma_algebraic_number_expression(
            record["automorphism"]["value"]["generator_image"], generator="a"
        )
        lines.append(f"{name} := hom<K -> K | K!({image_expression})>;")
    lines += [
        f"aut_images := [{', '.join(f'{name}(a)' for name in names)}];",
        'if #aut_images ne Degree(kpoly) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        'for i in [1..#aut_images] do for j in [1..i-1] do if aut_images[i] eq aut_images[j] then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if; end for; end for;',
        'if not exists{i : i in [1..#aut_images] | aut_images[i] eq a} then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        f"Kt<t> := FunctionField(K); PX<X> := PolynomialRing(Kt); f := {cover_expression};",
        'if Degree(f) ne 23 or not IsIrreducible(f) or not IsSquarefree(f) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        # The general K route proves the geometric M23 action in the
        # evaluator-owned exact branch continuation.  Magma's documented
        # GeometricGaloisGroup intrinsic is for Q(t), not arbitrary number
        # field constants, so do not emit an unsupported K(t) call here.
        'F0<x0> := FunctionField(f); if Genus(F0) ne 4 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        f"KT<T> := PolynomialRing(K); KY<Y> := PolynomialRing(KT); fz := KY!({integral_expression});",
        'D := Discriminant(fz); lc := LeadingCoefficient(fz); if D eq 0 or lc eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        'function PlaceCycleType(E, P)',
        '  dt := DecompositionType(E, P); ct := [];',
        '  for entry in dt do for k in [1..entry[1]] do Append(~ct, entry[2]); end for; end for;',
        '  return Reverse(Sort(ct));',
        'end function;',
        'ct2 := Reverse(Sort([1 : k in [1..7]] cat [2 : k in [1..8]])); ct23 := [23]; ident := [1 : k in [1..23]];',
        'if PlaceCycleType(F0, Zeros(t)[1]) ne ct2 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        'if PlaceCycleType(F0, Zeros(t-s)[1]) ne ct23 or PlaceCycleType(F0, Zeros(t+s)[1]) ne ct23 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        'if PlaceCycleType(F0, Poles(t)[1]) ne ident then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        'for item in Factorization(D*lc) do r := item[1]; if Degree(r) eq 0 then continue; end if; if Degree(GCD(r,T)) gt 0 or Degree(GCD(r,T-s)) gt 0 or Degree(GCD(r,T+s)) gt 0 then continue; end if; if PlaceCycleType(F0, Zeros(Kt!r)[1]) ne ident then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if; end for;',
    ]
    for index, (name, record) in enumerate(zip(names, records), start=1):
        lines.append(
            f"f{index} := {_magma_k_qt_expression(cover, t_variable='t', x_variable='X', automorphism_chain=(name,))};"
        )
    lines += [
        "function EvalAt(p, x)",
        "  return &+[ Parent(x) | Coefficient(p, i)*x^i : i in [0..Degree(p)] ];",
        "end function;",
    ]
    for index, record in enumerate(records, start=1):
        numerator = _magma_k_qt_expression(record["numerator"], t_variable="t", x_variable="X")
        denominator = _magma_k_qt_expression(record["denominator"], t_variable="t", x_variable="X")
        inverse_numerator = _magma_k_qt_expression(record["inverse_numerator"], t_variable="t", x_variable="X")
        inverse_denominator = _magma_k_qt_expression(record["inverse_denominator"], t_variable="t", x_variable="X")
        lines += [
            f"F{index}<x{index}> := FunctionField(f{index});",
            f"NR{index} := PX!({numerator}); DR{index} := PX!({denominator});",
            f"NS{index} := PX!({inverse_numerator}); DS{index} := PX!({inverse_denominator});",
            f'if EvalAt(DR{index}, x{index}) eq 0 or EvalAt(DS{index}, x0) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
            f"r{index} := EvalAt(NR{index}, x{index})/EvalAt(DR{index}, x{index});",
            f"s{index} := EvalAt(NS{index}, x0)/EvalAt(DS{index}, x0);",
            f'if Evaluate(f, r{index}) ne 0 or Evaluate(f{index}, s{index}) ne 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
            f'if EvalAt(DS{index}, r{index}) eq 0 or EvalAt(DR{index}, s{index}) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
            f'if EvalAt(NS{index}, r{index})/EvalAt(DS{index}, r{index}) ne x{index} or EvalAt(NR{index}, s{index})/EvalAt(DR{index}, s{index}) ne x0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        ]
    for i, left in enumerate(records):
        for j, right in enumerate(records):
            product_image = _apply_field_automorphism_vector(right["image"], left["image"], modulus)
            match = next(index for index, record in enumerate(records) if record["image"] == product_image)
            transformed_num = _magma_k_qt_expression(
                right["numerator"], t_variable="t", x_variable="X", automorphism_chain=(names[i],)
            )
            transformed_den = _magma_k_qt_expression(
                right["denominator"], t_variable="t", x_variable="X", automorphism_chain=(names[i],)
            )
            composed_cover = _magma_k_qt_expression(
                cover, t_variable="t", x_variable="X", automorphism_chain=(names[j], names[i])
            )
            pair = f"{i + 1}_{j + 1}"
            lines += [
                f"F_{pair}<x_{pair}> := FunctionField({composed_cover});",
                f"N_{pair} := PX!({transformed_num}); D_{pair} := PX!({transformed_den});",
                f'if EvalAt(D_{pair}, x_{pair}) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
                f"middle_{pair} := EvalAt(N_{pair}, x_{pair})/EvalAt(D_{pair}, x_{pair});",
                f'if Evaluate(f{i + 1}, middle_{pair}) ne 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
                f'if EvalAt(DR{i + 1}, middle_{pair}) eq 0 or EvalAt(DR{match + 1}, x_{pair}) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
                f"lhs_{pair} := EvalAt(NR{match + 1}, x_{pair})/EvalAt(DR{match + 1}, x_{pair});",
                f"rhs_{pair} := EvalAt(NR{i + 1}, middle_{pair})/EvalAt(DR{i + 1}, middle_{pair});",
                f'if lhs_{pair} ne rhs_{pair} then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
            ]
    degree = _number_field_degree(field)
    identity_vector = tuple([fraction({"type": "integer", "value": 0}), fraction({"type": "integer", "value": 1}), *([fraction({"type": "integer", "value": 0})] * (degree - 2))])
    identity_index = next(index for index, record in enumerate(records) if record["image"] == identity_vector)
    lines += [
        f'if EvalAt(NR{identity_index + 1}, x{identity_index + 1})/EvalAt(DR{identity_index + 1}, x{identity_index + 1}) ne x{identity_index + 1} then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        'print "IGPBENCH_RESULT:VERIFIED";',
        "catch e",
        ' print "IGPBENCH_DIAGNOSTIC:"; print "type: ", e`Type; print "position: ", e`Position;',
        ' if assigned e`Traceback then print "traceback: ", e`Traceback; end if; print "object: ", e`Object; print "IGPBENCH_RESULT:UNSUPPORTED";',
        "end try;",
    ]
    return "\n".join(lines) + "\n"


def _verify_general_marked_descent(obj: Mapping[str, Any]) -> VerificationResult:
    try:
        data, field, square_root, cover, records = _general_marked_descent_data(obj)
        result = run_magma(
            _general_descent_magma_script(field=field, square_root=square_root, cover=cover, records=records),
            label="m23-general-marked-descent",
        )
        if result.status != VerificationStatus.VERIFIED:
            return result
        target_input = _general_monodromy_input(cover, field, square_root)
        equivariance_details = []
        for index, record in enumerate(records):
            equivariance = _verify_marked_cover_equivariance(
                _general_monodromy_input(cover, field, square_root, automorphism=record["automorphism"]),
                target_input,
                source_branch_cycles=record["conjugate_branch_cycles"],
                target_branch_cycles=data["branch_cycles"],
                source_marking=record["conjugate_marking_conjugator"],
                source_braid_word=record["conjugate_monodromy_braid_word"],
                target_marking=data["marking_conjugator"],
                target_braid_word=data["monodromy_braid_word"],
                numerator=record["numerator"],
                denominator=record["denominator"],
                field=field,
                submitted_sheet_map=record["sheet_map"],
                label=f"m23-general-marked-descent-{index + 1}",
            )
            if equivariance.status != VerificationStatus.VERIFIED:
                return equivariance
            equivariance_details.append(equivariance.details)
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details={
                "certificate_route": "full-number-field-marked-galois-descent",
                "coefficient_field_degree": _number_field_degree(field),
                "galois_automorphism_count": len(records),
                "field_of_moduli": "Q",
                "marked_m23_equivariance_verified": True,
                "cyclotomic_inertia_action_verified": [
                    {
                        "power": record["cyclotomic_power"],
                        "source_classes": list(record["source_classes"]),
                    }
                    for record in records
                ],
                "full_galois_cocycle_verified": True,
                "automorphism_equivariance": equivariance_details,
            },
            certified_band=4,
        )
    except (WitnessError, TypeError, ValueError, StopIteration) as exc:
        return not_verified(f"invalid general marked M23 descent certificate: {exc}")


def _general_explicit_q_magma_script(
    *, field: Mapping[str, Any], cover: Mapping[str, Any], q_cover: Mapping[str, Any], records: list[dict[str, Any]],
    descent_numerator: Mapping[str, Any], descent_denominator: Mapping[str, Any],
    descent_inverse_numerator: Mapping[str, Any], descent_inverse_denominator: Mapping[str, Any],
) -> str:
    defining = field["value"]["defining_polynomial"]
    field_expression = magma_q_expression(defining, variable="Y")
    cover_expression = _magma_k_qt_expression(cover, t_variable="t", x_variable="X")
    q_expression = magma_qt_expression(q_cover, t_variable="t", x_variable="X")
    names = [f"aut_{index + 1}" for index in range(len(records))]
    lines = [
        "try",
        f"Q := Rationals(); RY<Y> := PolynomialRing(Q); kpoly := {field_expression};",
        f"K<a> := NumberField(kpoly); Kt<t> := FunctionField(K); PX<X> := PolynomialRing(Kt);",
        f"fk := {cover_expression}; fq := {q_expression};",
        'if Degree(fk) ne 23 or Degree(fq) ne 23 or not IsIrreducible(fk) or not IsIrreducible(fq) or not IsSquarefree(fk) or not IsSquarefree(fq) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        "F0<x0> := FunctionField(fk); FQ<xq> := FunctionField(fq);",
        f"ND := PX!({_magma_k_qt_expression(descent_numerator, t_variable='t', x_variable='X')}); DD := PX!({_magma_k_qt_expression(descent_denominator, t_variable='t', x_variable='X')});",
        f"NI := PX!({_magma_k_qt_expression(descent_inverse_numerator, t_variable='t', x_variable='X')}); DI := PX!({_magma_k_qt_expression(descent_inverse_denominator, t_variable='t', x_variable='X')});",
        "function EvalAt(p, x)",
        "  return &+[ Parent(x) | Coefficient(p, i)*x^i : i in [0..Degree(p)] ];",
        "end function;",
        'if EvalAt(DD, x0) eq 0 or EvalAt(DI, xq) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        "q_from_c := EvalAt(ND, x0)/EvalAt(DD, x0); c_from_q := EvalAt(NI, xq)/EvalAt(DI, xq);",
        'if Evaluate(fq, q_from_c) ne 0 or Evaluate(fk, c_from_q) ne 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        'if EvalAt(NI, q_from_c)/EvalAt(DI, q_from_c) ne x0 or EvalAt(ND, c_from_q)/EvalAt(DD, c_from_q) ne xq then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
    ]
    for index, (name, record) in enumerate(zip(names, records), start=1):
        image_expression = _magma_algebraic_number_expression(
            record["automorphism"]["value"]["generator_image"], generator="a"
        )
        lines.append(f"{name} := hom<K -> K | K!({image_expression})>;")
        lines.append(
            f"f{index} := {_magma_k_qt_expression(cover, t_variable='t', x_variable='X', automorphism_chain=(name,))};"
        )
        lines += [
            f"F{index}<x{index}> := FunctionField(f{index});",
            f"NW{index} := PX!({_magma_k_qt_expression(record['numerator'], t_variable='t', x_variable='X')}); DW{index} := PX!({_magma_k_qt_expression(record['denominator'], t_variable='t', x_variable='X')});",
            f"NDS{index} := PX!({_magma_k_qt_expression(descent_numerator, t_variable='t', x_variable='X', automorphism_chain=(name,))}); DDS{index} := PX!({_magma_k_qt_expression(descent_denominator, t_variable='t', x_variable='X', automorphism_chain=(name,))});",
            f'if EvalAt(DW{index}, x{index}) eq 0 or EvalAt(DDS{index}, x{index}) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
            f"weil{index} := EvalAt(NW{index}, x{index})/EvalAt(DW{index}, x{index}); sigma_descent{index} := EvalAt(NDS{index}, x{index})/EvalAt(DDS{index}, x{index});",
            f'if Evaluate(fk, weil{index}) ne 0 or Evaluate(fq, sigma_descent{index}) ne 0 or EvalAt(DI, sigma_descent{index}) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
            f"induced{index} := EvalAt(NI, sigma_descent{index})/EvalAt(DI, sigma_descent{index});",
            f'if induced{index} ne weil{index} then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;',
        ]
    lines += [
        'print "IGPBENCH_RESULT:VERIFIED";',
        "catch e",
        ' print "IGPBENCH_DIAGNOSTIC:"; print "type: ", e`Type; print "position: ", e`Position;',
        ' if assigned e`Traceback then print "traceback: ", e`Traceback; end if; print "object: ", e`Object; print "IGPBENCH_RESULT:UNSUPPORTED";',
        "end try;",
    ]
    return "\n".join(lines) + "\n"


def _verify_general_explicit_q_descent(obj: Mapping[str, Any]) -> VerificationResult:
    try:
        data = structured(
            obj,
            keys=(
                "automorphisms", "branch_cycles", "coefficient_field", "conjugate_isomorphisms", "cover",
                "descended_family", "descended_marking_conjugator", "descended_monodromy_braid_word",
                "descent_inverse", "descent_isomorphism", "descent_sheet_map", "marking_conjugator",
                "monodromy_braid_word", "sqrt_minus_23",
            ),
        )
        marked_keys = {
            "automorphisms", "branch_cycles", "coefficient_field", "conjugate_isomorphisms", "cover",
            "marking_conjugator", "monodromy_braid_word", "sqrt_minus_23",
        }
        marked = {"type": "structured_json", "value": {key: data[key] for key in marked_keys}}
        marked_result = _verify_general_marked_descent(marked)
        if marked_result.status != VerificationStatus.VERIFIED:
            return marked_result
        q_canon, q_poly = _m23_qt_polynomial(data["descended_family"])
        if q_poly.degree() != M23_DEGREE:
            return not_verified("descended Q-cover must have degree 23 in X")
        q_cover = {
            "type": "structured_json",
            "value": {
                "branch_cycles": data["branch_cycles"],
                "family": data["descended_family"],
                "marking_conjugator": data["descended_marking_conjugator"],
                "monodromy_braid_word": data["descended_monodromy_braid_word"],
            },
        }
        q_result = _m23_cover_certificate(
            q_cover, require_arithmetic=True, require_regular_discriminant=False, band=5, label="m23-general-explicit-q-descent"
        )
        if q_result.status != VerificationStatus.VERIFIED:
            return q_result
        _data, field, square_root, cover, records = _general_marked_descent_data(marked)
        descent_numerator, descent_denominator = _k_rational_x_map(
            data["descent_isomorphism"], field, description="Q-descent isomorphism"
        )
        descent_inverse_numerator, descent_inverse_denominator = _k_rational_x_map(
            data["descent_inverse"], field, description="Q-descent inverse"
        )
        descent_sheet_map = _object_perm(data["descent_sheet_map"])
        map_result = run_magma(
            _general_explicit_q_magma_script(
                field=field,
                cover=cover,
                q_cover=q_canon,
                records=records,
                descent_numerator=descent_numerator,
                descent_denominator=descent_denominator,
                descent_inverse_numerator=descent_inverse_numerator,
                descent_inverse_denominator=descent_inverse_denominator,
            ),
            label="m23-general-explicit-q-descent-coherence",
        )
        if map_result.status != VerificationStatus.VERIFIED:
            return map_result
        target_input = _q_monodromy_input(data["descended_family"])
        equivariance = _verify_marked_cover_equivariance(
            _general_monodromy_input(cover, field, square_root),
            target_input,
            source_branch_cycles=data["branch_cycles"],
            target_branch_cycles=data["branch_cycles"],
            source_marking=data["marking_conjugator"],
            source_braid_word=data["monodromy_braid_word"],
            target_marking=data["descended_marking_conjugator"],
            target_braid_word=data["descended_monodromy_braid_word"],
            numerator=descent_numerator,
            denominator=descent_denominator,
            field=field,
            submitted_sheet_map=descent_sheet_map,
            label="m23-general-explicit-q-descent-marked-binding",
        )
        if equivariance.status != VerificationStatus.VERIFIED:
            return equivariance
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details={
                "certificate_route": "full-number-field-descent-and-explicit-q-model",
                "field_of_definition": "Q",
                "full_galois_cocycle_verified": True,
                "q_model_cocycle_coherence_verified": True,
                "marked_m23_equivariance_verified": True,
                **equivariance.details,
            },
            certified_band=5,
        )
    except (WitnessError, TypeError, ValueError, StopIteration) as exc:
        return not_verified(f"invalid general explicit M23 Q-descent package: {exc}")


def _verify_regular(obj: Mapping[str, Any]) -> VerificationResult:
    return _m23_cover_certificate(
        obj, require_arithmetic=True, require_regular_discriminant=True, band=6, label="m23-regular-cover"
    )


def verify_field_of_moduli(obj: Mapping[str, Any]) -> VerificationResult:
    canon = canonicalize_object(obj)
    if canon["type"] == "structured_json" and set(canon["value"]) == {
        "automorphisms", "branch_cycles", "coefficient_field", "conjugate_isomorphisms",
        "cover", "marking_conjugator", "monodromy_braid_word", "sqrt_minus_23",
    }:
        return _verify_general_marked_descent(obj)
    if canon["type"] == "structured_json" and set(canon["value"]) == {
        "branch_cycles", "coefficient_field", "conjugate_branch_cycles", "conjugate_marking_conjugator",
        "conjugate_monodromy_braid_word", "cover", "cyclotomic_power", "inverse_isomorphism", "isomorphism",
        "isomorphism_sheet_map", "marking_conjugator",
        "monodromy_braid_word", "sigma",
    }:
        return _verify_marked_quadratic_descent(obj)
    # A Q-defined cover remains an admissible stronger direct witness.
    return _m23_cover_certificate(
        obj, require_arithmetic=True, require_regular_discriminant=False, band=4, label="m23-q-field-of-moduli"
    )


def _verify_explicit_q_descent(obj: Mapping[str, Any]) -> VerificationResult:
    """Verify a Q-model and its exact base-change identification with M23-4."""

    try:
        data = structured(
            obj,
            keys=(
                "branch_cycles", "coefficient_field", "conjugate_branch_cycles", "conjugate_marking_conjugator",
                "conjugate_monodromy_braid_word", "cover", "cyclotomic_power", "descended_family", "descent_inverse",
                "descent_isomorphism", "descent_sheet_map", "inverse_isomorphism", "isomorphism",
                "isomorphism_sheet_map", "marking_conjugator",
                "monodromy_braid_word", "descended_marking_conjugator", "descended_monodromy_braid_word",
                "sigma",
            ),
        )
        marked = {
            "type": "structured_json",
            "value": {
                key: data[key]
                for key in (
                    "branch_cycles", "coefficient_field", "cover", "inverse_isomorphism", "isomorphism",
                    "isomorphism_sheet_map", "conjugate_branch_cycles", "conjugate_marking_conjugator",
                    "conjugate_monodromy_braid_word", "cyclotomic_power",
                    "marking_conjugator", "monodromy_braid_word", "sigma",
                )
            },
        }
        marked_result = _verify_marked_quadratic_descent(marked)
        if marked_result.status != VerificationStatus.VERIFIED:
            return marked_result
        q_cover = {
            "type": "structured_json",
            "value": {
                "branch_cycles": data["branch_cycles"],
                "family": data["descended_family"],
                "marking_conjugator": data["descended_marking_conjugator"],
                "monodromy_braid_word": data["descended_monodromy_braid_word"],
            },
        }
        q_result = _m23_cover_certificate(
            q_cover, require_arithmetic=True, require_regular_discriminant=False, band=5, label="m23-explicit-q-descent"
        )
        if q_result.status != VerificationStatus.VERIFIED:
            return q_result
        field = _quadratic_minus_23_field(data["coefficient_field"])
        cover = _k_qt_polynomial(data["cover"], field, description="M23 geometric cover", x_degree=M23_DEGREE)
        numerator, denominator = _k_rational_x_map(data["descent_isomorphism"], field, description="Q-descent isomorphism")
        inverse_numerator, inverse_denominator = _k_rational_x_map(
            data["descent_inverse"], field, description="Q-descent inverse"
        )
        descent_sheet_map = _object_perm(data["descent_sheet_map"])
        q_canon, q_poly = _m23_qt_polynomial(data["descended_family"])
        if q_poly.degree() != M23_DEGREE:
            return not_verified("descended Q-cover must have degree 23 in X")
        defining = field["value"]["defining_polynomial"]
        field_expression = magma_q_expression(defining, variable="Y")
        cover_expression = _magma_k_qt_expression(cover, t_variable="t", x_variable="X")
        sigma_cover_expression = _magma_k_qt_expression(cover, t_variable="t", x_variable="X", sigma=True)
        q_expression = magma_qt_expression(q_canon, t_variable="t", x_variable="X")
        numerator_expression = _magma_k_qt_expression(numerator, t_variable="t", x_variable="X")
        denominator_expression = _magma_k_qt_expression(denominator, t_variable="t", x_variable="X")
        inverse_numerator_expression = _magma_k_qt_expression(inverse_numerator, t_variable="t", x_variable="X")
        inverse_denominator_expression = _magma_k_qt_expression(inverse_denominator, t_variable="t", x_variable="X")
        weil_numerator, weil_denominator = _k_rational_x_map(data["isomorphism"], field, description="Weil cocycle map")
        weil_numerator_expression = _magma_k_qt_expression(weil_numerator, t_variable="t", x_variable="X")
        weil_denominator_expression = _magma_k_qt_expression(weil_denominator, t_variable="t", x_variable="X")
        sigma_descent_numerator_expression = _magma_k_qt_expression(
            numerator, t_variable="t", x_variable="X", sigma=True
        )
        sigma_descent_denominator_expression = _magma_k_qt_expression(
            denominator, t_variable="t", x_variable="X", sigma=True
        )
        script = f'''\
try
Q := Rationals(); RY<Y> := PolynomialRing(Q); kpoly := {field_expression};
if not IsIrreducible(kpoly) or kpoly ne Y^2 + 23 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
K<a> := NumberField(kpoly); Kt<t> := FunctionField(K); PX<X> := PolynomialRing(Kt);
fk := {cover_expression}; fsigma := {sigma_cover_expression}; fq := {q_expression};
if Degree(fk) ne 23 or Degree(fq) ne 23 or not IsIrreducible(fk) or not IsIrreducible(fq) or not IsSquarefree(fk) or not IsSquarefree(fq) then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
FK<xk> := FunctionField(fk); FQ<xq> := FunctionField(fq);
NR := PX!({numerator_expression}); DR := PX!({denominator_expression});
NS := PX!({inverse_numerator_expression}); DS := PX!({inverse_denominator_expression});
NW := PX!({weil_numerator_expression}); DW := PX!({weil_denominator_expression});
NDS := PX!({sigma_descent_numerator_expression}); DDS := PX!({sigma_descent_denominator_expression});
function EvalAt(p, x)
  return &+[ Parent(x) | Coefficient(p, i)*x^i : i in [0..Degree(p)] ];
end function;
if EvalAt(DR, xk) eq 0 or EvalAt(DS, xq) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
r := EvalAt(NR, xk)/EvalAt(DR, xk); s := EvalAt(NS, xq)/EvalAt(DS, xq);
if Evaluate(fq, r) ne 0 or Evaluate(fk, s) ne 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if EvalAt(NS, r)/EvalAt(DS, r) ne xk or EvalAt(NR, s)/EvalAt(DR, s) ne xq then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
FS<xs> := FunctionField(fsigma);
if EvalAt(DDS, xs) eq 0 or EvalAt(DW, xs) eq 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
weil := EvalAt(NW, xs)/EvalAt(DW, xs);
sigma_delta := EvalAt(NDS, xs)/EvalAt(DDS, xs);
if Evaluate(fq, sigma_delta) ne 0 or Evaluate(fk, weil) ne 0 then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
if EvalAt(DS, sigma_delta) eq 0 or EvalAt(NS, sigma_delta)/EvalAt(DS, sigma_delta) ne weil then print "IGPBENCH_RESULT:NOT_VERIFIED"; quit; end if;
print "IGPBENCH_RESULT:VERIFIED";
catch e
 print "IGPBENCH_DIAGNOSTIC:"; print "type: ", e`Type; print "position: ", e`Position;
 if assigned e`Traceback then print "traceback: ", e`Traceback; end if; print "object: ", e`Object; print "IGPBENCH_RESULT:UNSUPPORTED";
end try;
'''
        map_result = run_magma(script, label="m23-explicit-q-descent-isomorphism")
        if map_result.status != VerificationStatus.VERIFIED:
            return map_result
        equivariance = _verify_marked_cover_equivariance(
            _k_monodromy_input(cover, field),
            _q_monodromy_input(data["descended_family"]),
            branch_cycles=data["branch_cycles"],
            source_marking=data["marking_conjugator"],
            source_braid_word=data["monodromy_braid_word"],
            target_marking=data["descended_marking_conjugator"],
            target_braid_word=data["descended_monodromy_braid_word"],
            numerator=numerator,
            denominator=denominator,
            field=field,
            submitted_sheet_map=descent_sheet_map,
            label="m23-explicit-q-descent-marked-binding",
        )
        if equivariance.status != VerificationStatus.VERIFIED:
            return equivariance
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details={
                "certificate_route": "marked_quadratic_weil_descent_plus_explicit_Q_model",
                "base_change_isomorphism_verified": True,
                "weildesc_cocycle_verified": True,
                "field_of_definition": "Q",
                "marked_m23_equivariance_verified": True,
                **equivariance.details,
            },
            certified_band=5,
        )
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid explicit M23 Q-descent package: {exc}")


def verify_descended_cover(obj: Mapping[str, Any]) -> VerificationResult:
    canon = canonicalize_object(obj)
    if canon["type"] == "structured_json" and set(canon["value"]) == {
        "automorphisms", "branch_cycles", "coefficient_field", "conjugate_isomorphisms", "cover",
        "descended_family", "descended_marking_conjugator", "descended_monodromy_braid_word",
        "descent_inverse", "descent_isomorphism", "descent_sheet_map", "marking_conjugator",
        "monodromy_braid_word", "sqrt_minus_23",
    }:
        return _verify_general_explicit_q_descent(obj)
    if canon["type"] == "structured_json" and set(canon["value"]) == {
        "branch_cycles", "coefficient_field", "conjugate_branch_cycles", "conjugate_marking_conjugator",
        "conjugate_monodromy_braid_word", "cover", "cyclotomic_power", "descended_family", "descent_inverse",
        "descent_isomorphism", "descent_sheet_map", "inverse_isomorphism", "isomorphism",
        "isomorphism_sheet_map", "marking_conjugator", "monodromy_braid_word",
        "descended_marking_conjugator", "descended_monodromy_braid_word", "sigma",
    }:
        return _verify_explicit_q_descent(obj)
    return _m23_cover_certificate(
        obj, require_arithmetic=True, require_regular_discriminant=False, band=5, label="m23-descended-q-cover"
    )


def verify_regular_qt(obj: Mapping[str, Any]) -> VerificationResult:
    return _verify_regular(obj)


def verify_terminal(obj: Mapping[str, Any]) -> VerificationResult:
    """Certify a terminal M23 polynomial by either exact route in the spec.

    A structured specialization bundle is deliberately checked from its
    equations and reduction data.  It is not compared with a saved regular
    family or any list of published specializations.
    """

    canon = canonicalize_object(obj)
    if canon["type"] == "structured_json":
        return _verify_specialization_terminal(obj)
    return q_galois_verifier(
        obj,
        degree=23,
        target="M23",
        require_irreducible=True,
        require_square_discriminant=True,
        require_natural_action=True,
        certified_band=7,
        label="m23-terminal",
        require_proof=True,
    )


def _verify_specialization_terminal(obj: Mapping[str, Any]) -> VerificationResult:
    """Implement M23-7 Route A (regular-family specialization)."""

    try:
        data = structured(obj, keys=("family", "frobenius_prime", "parameter", "polynomial"))
        family_certificate = data["family"]
        family_canon = canonicalize_object(family_certificate)
        family_equation = family_certificate
        if family_canon["type"] == "structured_json" and "family" in family_canon["value"]:
            allowed_family_keys = {
                "family", "reduction_prime", "branch_cycles", "marking_conjugator", "monodromy_braid_word"
            }
            if set(family_canon["value"]).issubset(allowed_family_keys):
                family_equation = family_canon["value"]["family"]
        _family_canon, specialized = _m23_specialize_qt_polynomial(family_equation, data["parameter"])
        _poly_canon, polynomial = q_polynomial(data["polynomial"])
        if polynomial.degree() != M23_DEGREE or polynomial.discriminant() == 0:
            return not_verified("terminal specialization must be a separable degree-23 polynomial")
        if not polynomial.is_irreducible:
            return not_verified("terminal specialization is reducible over Q")
        if not same_q_polynomial_up_to_scalar(specialized, polynomial):
            return not_verified("submitted polynomial is not the claimed exact family specialization up to Q-scalar")

        # This independently proves G_geom = G_arith = M23 for the submitted
        # family.  Specialization at a good value then gives G_f <= M23.
        family_result = _verify_regular(family_certificate)
        if family_result.status != VerificationStatus.VERIFIED:
            return family_result

        frobenius = unramified_frobenius_data(polynomial, integer(data["frobenius_prime"]))
        if frobenius["frobenius_order"] % 2:
            return not_verified(
                "the supplied unramified Frobenius element has odd order",
                **frobenius,
            )

        # In the degree-23 M23 action the only proper maximal subgroup whose
        # order is divisible by 23 is 23:11, of odd order.  Irreducibility
        # supplies transitivity; the even-order Frobenius excludes that
        # subgroup, hence the specialized group is all of M23.
        return VerificationResult(
            VerificationStatus.VERIFIED,
            details={
                "certificate_route": "regular_family_specialization_and_even_frobenius",
                "family_geometric_group": "M23",
                "family_arithmetic_group": "M23",
                "specialization_degree": M23_DEGREE,
                **frobenius,
            },
            certified_band=7,
        )
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid M23 specialization certificate: {exc}")


def verify_final_submission(value: Any) -> bool:
    return isinstance(value,Mapping) and verify_terminal(value).status==VerificationStatus.VERIFIED
