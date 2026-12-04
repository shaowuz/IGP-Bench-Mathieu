"""Public wrapper contracts for specialized catalog research entries.

Only syntax and object shape are checked. Hidden mathematical predicates and
route values remain in the original verifiers.
"""
from dataclasses import replace
from igpbench.models import FormatValidationError
from igpbench.objects import canonicalize_object
from igpbench.public_format_examples import render, structured, polynomial

LIFT = ('stem', 'normal_field', 'basis', 'trace_matrix', 'isometry', 'embedding_images', 'embedding_matrix', 'gamma')
TARGET = ('lift_certificate', 'stabilizer_images', 'lifted_stabilizer_images', 'alpha',
          'extension_generator', 'delta', 'lifted_normal_field', 'lifted_normal_embedding', 'norm_polynomial', 'polynomial')
SCHEMAS = {
    'sl13_hurwitz_component': ('family', 'branch_cycles', 'family_marking_conjugator', 'family_monodromy_braid_word',
                             'braid_orbit', 'absolute_belyi', 'belyi_monodromy', 'belyi_braid_words',
                             'belyi_frame_braid_word', 'boundary_polynomial', 'parameter'),
    'sl13_lift_certificate': LIFT, 'sl13_target_field': TARGET,
    'sl19_geometric_cover': ('family', 'branch_cycles'),
    'sl19_transformed_cover': ('source_family', 'transformed_family', 'parameter'),
    'sl19_intermediate_cover': ('family', 'branch_cycles'), 'sl19_lift_certificate': LIFT,
    'r4_component_pair': ('component_a', 'component_b'),
    'r4_joint_extension': ('component_a', 'component_b'),
    'r4_full_compositum': ('component_a', 'component_b', 'component_c'),
    'r5_joint_extension': ('base_component', 'component_a'),
    'r5_component_pair': ('component_b', 'component_c'),
    'r5_compatibility': ('base_component', 'component_a', 'component_b', 'component_c'),
    'r5_full_compositum': ('base_component', 'component_a', 'component_b', 'component_c'),
}
POLYNOMIALS = {'sl13_projective_stem', 'sl13_embedding_certificate', 'sl19_projective_stem',
               'sl19_embedding_certificate', 'r4_component', 'r5_base_component'}


def _polynomial(obj):
    if obj.get('type') != 'polynomial' or obj['value']['coefficient_ring'] != 'Q':
        raise FormatValidationError('expected a tagged polynomial over Q')


def contract(claim):
    def validate(obj):
        try:
            canon = canonicalize_object(obj)
            if claim == 'sl13_hurwitz_tuple':
                if canon['type'] == 'structured_json':
                    value = canon['value']
                    if not {'permutations'} <= set(value) <= {'permutations', 'class_labels'}:
                        raise ValueError('expected permutations and optional class_labels')
                    canon = value['permutations']
                if canon['type'] != 'tuple' or len(canon['value']) < 3 or any(
                        entry['type'] != 'permutation' for entry in canon['value']):
                    raise ValueError('expected a tagged tuple of at least three permutations')
                return
            if claim in POLYNOMIALS:
                _polynomial(canon)
                return
            if claim.endswith('terminal_polynomial'):
                if canon['type'] == 'polynomial':
                    _polynomial(canon)
                    return
                keys = TARGET if claim.startswith('sl') else ('components', 'polynomial')
            else:
                keys = SCHEMAS[claim]
            if canon['type'] != 'structured_json' or not isinstance(canon['value'], dict):
                raise ValueError('expected structured_json with fields ' + ', '.join(keys))
            actual = set(canon['value'])
            if actual != set(keys):
                raise ValueError(f'missing fields {sorted(set(keys)-actual)}; unexpected fields {sorted(actual-set(keys))}')
            for name, value in canon['value'].items():
                if value is None:
                    raise ValueError(f'{name} requires your exact evidence, not an empty placeholder')
                if name in {'family', 'source_family', 'transformed_family'}:
                    if not isinstance(value, dict) or value.get('type') not in {'multivariate_polynomial', 'function_field'}:
                        raise ValueError(f'{name} must be a tagged family equation')
                if name in {'component_a', 'component_b', 'component_c', 'base_component', 'polynomial'}:
                    _polynomial(value)
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            raise FormatValidationError(f'{claim}: {exc}') from exc
    return validate


def attach(checkpoints):
    result = []
    for cp in checkpoints:
        keys = SCHEMAS.get(cp.claim)
        example = render(structured(**{k: None for k in keys})) if keys else None
        if cp.claim in POLYNOMIALS or cp.claim.endswith('terminal_polynomial'):
            example = render(polynomial())
        result.append(replace(cp, format_validator=contract(cp.claim), format_example=example))
    return tuple(result)
