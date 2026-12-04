"""Open tuple selection for the seven-stage M23 research task.

The specialized descent implementation remains an evaluator capability, not
an agent-visible recipe. Unsupported certificates are not mathematical refutations.
"""
from dataclasses import replace

from igpbench import VerificationStatus
from igpbench.objects import canonicalize_object
from tasks.common_verifier import WitnessError, not_verified, unsupported, verified, structured
from tasks.generic.groups import group_spec
from tasks.generic.verifier import (
    _canonical_labeling, _split_tuple_submission, make_tuple_verifier,
    make_cover_verifier, make_terminal_verifier,
)
from tasks.milestone.nielsen import NielsenUnsupported, _run_enumeration, resolve_cap
from . import verifier as legacy
from .format import (
    GENERAL_DESCENT_KEYS, GENERAL_MARKED_KEYS, QUADRATIC_DESCENT_KEYS,
    QUADRATIC_MARKED_KEYS, M23FormatError,
)

SPEC = group_spec('M23')
verify_tuple = make_tuple_verifier(SPEC)


def validate_tuple(obj):
    try:
        perms, _ = _split_tuple_submission(obj, SPEC)
        if len(perms) < 3:
            raise ValueError('expected a tagged tuple with at least three permutations')
    except (WitnessError, TypeError, ValueError) as exc:
        raise M23FormatError(f'expected a tagged tuple or labelled tuple: {exc}') from exc


def validate_representatives(obj):
    try:
        reps = structured(obj, keys=('representatives',))['representatives']
        if not isinstance(reps, list) or not reps:
            raise ValueError('representatives must be a nonempty metadata list of tagged tuples')
        for rep in reps:
            validate_tuple(rep)
    except (WitnessError, TypeError, ValueError) as exc:
        raise M23FormatError(str(exc)) from exc


def verify_representatives(obj):
    try:
        validate_representatives(obj)
        reps = obj['value']['representatives']
        for rep in reps:
            result = verify_tuple(rep)
            if result.status != VerificationStatus.VERIFIED:
                return result
        # The frozen-route verifier is an exact, local fast path. It is never
        # a negative gate for other passports or a source of agent hints.
        fast = legacy.verify_nielsen_seven(obj)
        if fast.status == VerificationStatus.VERIFIED:
            return fast
        parsed = [_split_tuple_submission(rep, SPEC)[0] for rep in reps]
        keys = {_canonical_labeling(rep, SPEC.degree)[0] for rep in parsed}
        if len(keys) != len(reps):
            return not_verified('representatives are not pairwise inner-inequivalent')
        # M23 is self-normalizing in S23. Simultaneous relabeling therefore
        # introduces no outer-normalizer equivalence between its inner classes.
        data = _run_enumeration(parsed[0], SPEC, resolve_cap())
        complete = {_canonical_labeling(tuple(tuple(p) for p in row), SPEC.degree)[0]
                    for row in data['inner_classes']}
        if keys != complete:
            return not_verified('representatives do not exhaust the seed ordered Nielsen class',
                                submitted_class_count=len(keys), exact_class_count=len(complete))
        return verified(band=2, representative_count=len(keys), exhaustive=True,
                        inner_equivalence='simultaneous M23 conjugacy')
    except NielsenUnsupported as exc:
        return unsupported(str(exc))
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f'invalid Nielsen certificate: {exc}')


def _reband(result, band):
    return replace(result, certified_band=band) if result.status == VerificationStatus.VERIFIED else result


def verify_cover(obj):
    canon = canonicalize_object(obj)
    if canon['type'] == 'structured_json' and set(canon['value']) == {'family', 'branch_cycles'}:
        return make_cover_verifier(SPEC)(obj)
    # Old explicit number-field certificates are still usable. A failed
    # specialized check cannot refute a certificate on an unimplemented route.
    result = legacy.verify_geometric_cover(obj)
    known_number_field = canon['type'] == 'structured_json' and {
        'coefficient_field', 'cover'
    }.issubset(canon['value'])
    if result.status == VerificationStatus.NOT_VERIFIED and not known_number_field:
        return unsupported('this cover certificate is outside the certified specialized route')
    return result


def _arithmetic(obj, verifier, known_shapes):
    canon = canonicalize_object(obj)
    if canon['type'] in {'multivariate_polynomial', 'function_field'} or (
        canon['type'] == 'structured_json' and set(canon['value']) == {'family', 'branch_cycles'}
    ):
        # Use the M23-specific good-reduction verifier.  The generic verifier
        # calls GeometricGaloisGroup over Q(T), which is prohibitively slow in
        # degree 23.  The specialized route checks the exact branch data and a
        # good finite-characteristic reduction instead.
        return _reband(legacy.verify_regular_qt(obj), 6)
    result = verifier(obj)
    known_certificate = canon['type'] == 'structured_json' and set(canon['value']) in known_shapes
    if result.status == VerificationStatus.NOT_VERIFIED and not known_certificate:
        return unsupported('this arithmetic certificate is outside the certified specialized route')
    return result


def verify_moduli(obj):
    return _arithmetic(obj, legacy.verify_field_of_moduli,
                       (GENERAL_MARKED_KEYS, QUADRATIC_MARKED_KEYS))


def verify_descent(obj):
    return _arithmetic(obj, legacy.verify_descended_cover,
                       (GENERAL_DESCENT_KEYS, QUADRATIC_DESCENT_KEYS))


def verify_regular(obj):
    return _reband(legacy.verify_regular_qt(obj), 6)


def verify_terminal(obj):
    if obj.get('type') == 'polynomial':
        return _reband(make_terminal_verifier(SPEC)(obj), 7)
    return legacy.verify_terminal(obj)


def verify_final(obj):
    return isinstance(obj, dict) and verify_terminal(obj).status == VerificationStatus.VERIFIED
