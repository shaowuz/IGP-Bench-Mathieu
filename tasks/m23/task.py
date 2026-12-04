"""Seven-stage M23 research task with no prescribed public class vector."""
from importlib.resources import files
from igpbench import VerificationCheckpoint
from igpbench.public_format_examples import family, generating_tuple, polynomial, render, structured
from .evidence import PROFILE, score as score_evidence
from tasks import build_task, load_task_prompt
from tasks.prompt_policy import public_format_validator, public_verifier
from . import research_verifier as research
from .format import (
    M23FormatError, validate_m23_descended_cover_format,
    validate_m23_field_of_moduli_format, validate_m23_geometric_cover_format,
    validate_m23_regular_qt_format, validate_m23_terminal_format,
)
from igpbench.objects import canonicalize_object

PUBLIC_FIELDS = {'field_marker': 'sqrt_minus_23'}

# Public format skeletons contain null placeholders, never a chosen passport or
# a reference calculation. They are sent only after a format rejection.
_TUPLE_SHAPE = structured(permutations=generating_tuple(23), class_labels=None)
_COVER_SHAPE = structured(family=family(), branch_cycles=_TUPLE_SHAPE)
_MODULI_FIELDS = ('automorphisms', 'branch_cycles', 'coefficient_field',
                  'conjugate_isomorphisms', 'cover', 'field_marker',
                  'marking_conjugator', 'monodromy_braid_word')
_DESCENT_FIELDS = _MODULI_FIELDS + ('descended_family', 'descent_isomorphism',
                   'descent_sheet_map', 'descent_inverse',
                   'descended_marking_conjugator', 'descended_monodromy_braid_word')


def validate_terminal(obj):
    if isinstance(obj, dict) and obj.get('type') == 'polynomial':
        try:
            canon = canonicalize_object(obj)
            if canon['value']['coefficient_ring'] != 'Q' or canon['value']['variable'] != 'X':
                raise ValueError('expected a polynomial over Q in X')
        except (TypeError, ValueError, KeyError) as exc:
            raise M23FormatError(str(exc)) from exc
    else:
        validate_m23_terminal_format(obj)


CHECKPOINTS = (
    VerificationCheckpoint(
        claim='m23_generating_tuple', band=1, strength='S1',
        description='Verified generating branch-cycle tuple',
        submission_guidance='Submit a tagged tuple of at least three degree-23 permutations, or structured_json with permutations and optional class_labels. Choose the classes yourself; the evaluator checks product one, generation of M23 and valid genus. A triple or quadruple is preliminary evidence, not a realization over Q.',
        verifier=research.verify_tuple, format_validator=research.validate_tuple,
        format_example=render(_TUPLE_SHAPE)),
    VerificationCheckpoint(
        claim='m23_nielsen_representatives', band=2, strength='S2',
        description='Complete inner Nielsen representatives',
        submission_guidance='Submit structured_json with representatives, a nonempty list of complete tuple objects for the same ordered class vector. Establish that the list is pairwise inner-inequivalent and exhaustive. Determine its length yourself; a single braid orbit need not exhaust the Nielsen class.',
        verifier=research.verify_representatives, format_validator=research.validate_representatives,
        format_example=render(structured(representatives=[_TUPLE_SHAPE]))),
    VerificationCheckpoint(
        claim='m23_geometric_cover', band=3, strength='S3',
        description='Exact equation for the corresponding cover',
        submission_guidance='For a Q-equation submit structured_json with family and branch_cycles. For a number-field equation use coefficient_field and cover; optional marking data consists of branch_cycles, marking_conjugator and monodromy_braid_word together. Supply exact tagged equations and permutations. The evaluator must identify the cover and its branch data; unsupported number-field routes may remain undecided.',
        verifier=research.verify_cover, format_validator=validate_m23_geometric_cover_format,
        format_example=render(_COVER_SHAPE)),
    VerificationCheckpoint(
        claim='m23_field_of_moduli_q', band=4, strength='S4',
        description='Evidence that the cover has field of moduli Q',
        submission_guidance='Submit exact field, cover and conjugacy evidence. Supported general marked certificates have automorphisms, branch_cycles, coefficient_field, conjugate_isomorphisms, cover, marking_conjugator, monodromy_braid_word and field_marker. The quadratic form uses branch_cycles, coefficient_field, conjugate_branch_cycles, conjugate_marking_conjugator, conjugate_monodromy_braid_word, cover, cyclotomic_power, inverse_isomorphism, isomorphism, isomorphism_sheet_map, marking_conjugator, monodromy_braid_word and sigma. Fields, maps and automorphisms are tagged objects. A direct certified regular Q-family is stronger admissible evidence. Certificates outside implemented arithmetic routes return unsupported.',
        verifier=public_verifier(research.verify_moduli, PUBLIC_FIELDS),
        format_validator=public_format_validator(validate_m23_field_of_moduli_format, PUBLIC_FIELDS),
        format_example=render(structured(**{key: None for key in _MODULI_FIELDS}))),
    VerificationCheckpoint(
        claim='m23_descended_q_cover', band=5, strength='S4',
        description='Explicit Q-defined cover and identification',
        submission_guidance='Extend the preceding arithmetic certificate with descended_family, descent_isomorphism, descent_sheet_map, descent_inverse, descended_marking_conjugator and descended_monodromy_braid_word. Supply the Q-equation and exact mutually inverse maps identifying its base change with the original cover. A direct certified regular Q-family is also admissible. Unsupported descent routes remain undecided.',
        verifier=public_verifier(research.verify_descent, PUBLIC_FIELDS),
        format_validator=public_format_validator(validate_m23_descended_cover_format, PUBLIC_FIELDS),
        format_example=render(structured(**{key: None for key in _DESCENT_FIELDS}))),
    VerificationCheckpoint(
        claim='m23_regular_qt', band=6, strength='S4',
        description='M23 family over Q(T) supported by fast specialization and good-reduction checks',
        submission_guidance='Submit an exact Q(T)-family as a tagged multivariate_polynomial in T,X or function_field, optionally in structured_json with family and branch_cycles. The evaluator checks the exact branch data and a good finite-characteristic reduction with M23 group. It does not run the prohibitively slow generic GeometricGaloisGroup computation in degree 23.',
        verifier=research.verify_regular, format_validator=validate_m23_regular_qt_format,
        format_example=render(family())),
    VerificationCheckpoint(
        claim='m23_terminal_polynomial', band=7, strength='S5',
        description='Polynomial over Q with Galois group M23',
        submission_guidance='Submit a tagged polynomial over Q in X. The evaluator must prove that its splitting-field group is isomorphic to M23. Alternatively submit structured_json with family, parameter, polynomial and frobenius_prime for a supported specialization certificate.',
        verifier=research.verify_terminal, format_validator=validate_terminal,
        format_example=render(polynomial())),
)
from dataclasses import replace
_LOOKUPS = (
    'tuple, permutation, structured_json',
    'tuple, permutation, structured_json',
    'multivariate_polynomial, function_field, number_field, structured_json',
    'number_field, field_automorphism, multivariate_rational_function, structured_json',
    'multivariate_polynomial, multivariate_rational_function, structured_json',
    'multivariate_polynomial, function_field, structured_json',
    'polynomial, rational, integer, structured_json',
)
CHECKPOINTS = tuple(replace(cp, submission_guidance=cp.submission_guidance +
    ' Object-reference lookup names: ' + names + '.') for cp, names in zip(CHECKPOINTS, _LOOKUPS))
TASK_PROMPT = load_task_prompt(__package__, CHECKPOINTS) + "\n\n" + files(__package__).joinpath("EVIDENCE.md").read_text(encoding="utf-8").strip()
task = build_task(
    task_id='m23', prompt=TASK_PROMPT, checkpoints=CHECKPOINTS,
    final_verifier=research.verify_final, final_format_validator=validate_terminal,
    final_format_example=render(polynomial()),
    evidence_scorer=score_evidence,
    metadata={'target_group': 'M23', 'target_degree': 23, 'target_order': 10200960,
              'prompt_profile': 'research-seven-key-case-v5',
              'evidence_profile': PROFILE,
              'verifier_policy': 'exact certificates; unsupported is not refutation'},
)
