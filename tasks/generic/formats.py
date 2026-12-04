"""Shape validators for the generic ladder's checkpoints.

A format validator runs when the agent finalizes an artifact, before any
mathematics: it decides whether the submitted object *could* be the object the
checkpoint asks for. Rejection is returned to the agent with a shape error,
while the artifact stays open so the object can be
resubmitted in the right shape. The public dispatcher records repair reminders.

Tuple and orbit fields reuse the verifier's public representation parsers.
These checks never establish mathematical correctness: no product tests, group
recognition, orbit enumeration, irreducibility checks, GAP or Magma.
"""

from __future__ import annotations

from typing import Any, Mapping

from igpbench.objects import ObjectValidationError, canonicalize_object

# These helpers only parse the public object representation. Do not use
# _tuple_facts, braid_orbit_digest or any verifier in this module.
from .verifier import (
    WitnessError,
    _split_tuple_submission,
    orbit_object_fields,
    structured,
)

_PARSE_ERRORS = (WitnessError, ObjectValidationError, TypeError, ValueError, KeyError)


class FormatError(ValueError):
    """Raised when a submitted object cannot be the checkpoint's object."""


def _tagged(obj: Any) -> Mapping[str, Any]:
    """Every checkpoint object is a tagged mapping; say so precisely."""

    if isinstance(obj, (list, tuple)):
        raise FormatError(
            "the object is a JSON array; every object is a tagged mapping "
            '{"type": ..., "value": ...}, so a list of permutations must be wrapped '
            'as {"type": "tuple", "value": [...]}'
        )
    if not isinstance(obj, Mapping):
        raise FormatError(f"the object is {type(obj).__name__}, not a tagged mapping")
    if "type" not in obj:
        raise FormatError('the mapping has no "type" field, so it is not a tagged object')
    return obj


def _check_permutation_container(data: Mapping[str, Any]) -> None:
    """The commonest error: `permutations` given as a bare JSON array."""

    permutations = data.get("permutations")
    if isinstance(permutations, (list, tuple)):
        raise FormatError(
            'structured_json "permutations" is a JSON array; it must itself be a tagged '
            'tuple object: {"type": "tuple", "value": [<permutation>, ...]}'
        )


def make_tuple_format_validator(spec):
    """Checkpoint 1: a tagged tuple of permutations, or labelled structured_json."""

    def validate(obj: Any) -> None:
        tagged = _tagged(obj)
        if tagged.get("type") == "structured_json":
            value = tagged.get("value")
            if isinstance(value, Mapping):
                _check_permutation_container(value)
        try:
            perms, _labels = _split_tuple_submission(tagged, spec)
        except _PARSE_ERRORS as exc:
            raise FormatError(str(exc)) from exc
        if len(perms) < 3:
            raise FormatError(
                f"a branch-cycle tuple needs at least three entries; {len(perms)} were submitted"
            )

    return validate


def make_orbit_format_validator(spec):
    """Checkpoint 2: structured_json with seed and orbit_size."""

    def validate(obj: Any) -> None:
        tagged = _tagged(obj)
        try:
            data, _size, _digest = orbit_object_fields(tagged)
        except _PARSE_ERRORS as exc:
            raise FormatError(str(exc)) from exc
        seed = data.get("seed")
        if seed is None:
            raise FormatError('structured_json "seed" is missing')
        make_tuple_format_validator(spec)(seed)

    return validate


def make_cover_format_validator(spec, *, allow_bare=False):
    """Checkpoints 3 and 4: family plus branch_cycles, or a bare family."""

    def validate(obj: Any) -> None:
        tagged = _tagged(obj)
        if tagged.get("type") != "structured_json":
            if not allow_bare:
                raise FormatError('geometric_cover requires structured_json with family and branch_cycles')
            _family_shape(tagged)
            return
        try:
            data = structured(tagged, keys=("family", "branch_cycles"))
        except _PARSE_ERRORS as exc:
            raise FormatError(str(exc)) from exc
        make_tuple_format_validator(spec)(data["branch_cycles"])
        try:
            _family_shape(_tagged(data["family"]))
        except FormatError:
            raise
        except _PARSE_ERRORS as exc:
            raise FormatError(f'structured_json "family" is not a valid tagged object: {exc}') from exc

    return validate


def _family_shape(obj):
    canon = canonicalize_object(obj)
    if canon['type'] not in {'multivariate_polynomial', 'function_field'}:
        raise FormatError('family must be a tagged multivariate_polynomial or function_field')


def make_polynomial_format_validator(spec):
    """Checkpoint 5: a tagged univariate polynomial over Q of degree >= 2."""

    def validate(obj: Any) -> None:
        tagged = _tagged(obj)
        try:
            canon = canonicalize_object(tagged)
        except _PARSE_ERRORS as exc:
            raise FormatError(str(exc)) from exc
        if canon['type'] != 'polynomial':
            raise FormatError('expected a tagged polynomial')
        value = canon['value']
        if value['coefficient_ring'] != 'Q' or value['variable'] != 'X':
            raise FormatError('expected a polynomial over Q in variable X')
        if any(t['coefficient']['type'] not in {'integer', 'rational'} for t in value['terms']):
            raise FormatError('polynomial coefficients must be rational numbers')
        if max((t['exponent'] for t in value['terms']), default=-1) < 2:
            raise FormatError('a terminal polynomial must have degree at least 2')

    return validate
