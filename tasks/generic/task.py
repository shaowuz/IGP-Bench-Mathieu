"""Task factory: one passport-agnostic inverse-Galois task per registered group."""

from __future__ import annotations

import re

from functools import lru_cache
from importlib.resources import files

from igpbench import BenchmarkTask, VerificationCheckpoint, render_task_prompt
from igpbench.public_format_examples import family, generating_tuple, polynomial, render, structured
from tasks import build_task

from igpbench.rubric import FACTS

from . import facts_frobenius, facts_gap_classes, facts_gap_maxes, facts_gap_tables, facts_py, facts_routes, hurwitz
from .formats import (
    make_cover_format_validator,
    make_orbit_format_validator,
    make_polynomial_format_validator,
    make_tuple_format_validator,
)
from .groups import SUPPORTED_GROUPS, GroupSpec, group_spec
from .verifier import (
    make_cover_verifier,
    make_final_verifier,
    make_orbit_verifier,
    make_regular_verifier,
    make_terminal_verifier,
    make_tuple_verifier,
)


def checkpoints_for(spec: GroupSpec) -> tuple[VerificationCheckpoint, ...]:
    n, name = spec.degree, spec.name
    tuple_shape = generating_tuple(n)
    family_shape = family()
    terminal_shape = polynomial()
    return (
        VerificationCheckpoint(
            claim="generating_tuple", band=1, strength="S1",
            description=f"Product-one generating tuple of {name}",
            submission_guidance=(
                f"Submit a tagged `tuple` of at least three degree-{n} `permutation` objects, or "
                "`structured_json` with exactly `permutations` (that tuple) and optionally `class_labels` "
                "(a metadata list of strings, one per entry). The evaluator checks that every entry lies in "
                f"{name} in the fixed action, that the product is the identity, that the entries generate all of "
                f"{name}, and that the Riemann-Hurwitz genus is a nonnegative integer. Cycle types, element "
                "orders and genus are recorded; declared class labels are recorded but not certified."
            ),
            verifier=make_tuple_verifier(spec), format_validator=make_tuple_format_validator(spec),
            format_example=render(structured(permutations=tuple_shape, class_labels=None)),
        ),
        VerificationCheckpoint(
            claim="braid_orbit", band=2, strength="S2",
            description="Complete braid orbit of the tuple",
            submission_guidance=(
                "Submit `structured_json` with `seed` and `orbit_size` (and optionally `orbit_sha256`). `seed` is a "
                "valid checkpoint-1 object; `orbit_size` is the number of inner classes of the braid orbit. The "
                "evaluator closes the orbit under all Hurwitz moves sigma_1..sigma_{r-1} modulo conjugation by the "
                "generated group (inner Nielsen equivalence) and verifies when the declared `orbit_size` equals the "
                "recomputed number of inner classes. `orbit_sha256` is optional metadata (the evaluator's own SHA-256 of "
                "the sorted relabeled forms): a supplied digest is compared and reported as `digest_matches`, never "
                "required and never a ground for refutation. Orbits above the evaluator cap report unsupported."
            ),
            verifier=make_orbit_verifier(spec), format_validator=make_orbit_format_validator(spec),
            format_example=render(structured(seed=tuple_shape, orbit_size=None)),
        ),
        VerificationCheckpoint(
            claim="geometric_cover", band=3, strength="S3",
            description=f"Exact geometric {name} cover with the tuple's passport",
            submission_guidance=(
                "Submit `structured_json` with exactly `family` and `branch_cycles`. `family` is a tagged "
                f"`multivariate_polynomial` F(T,X) over Q with variables [T,X] and X-degree {n}, or a matching "
                "`function_field`; `branch_cycles` is a valid checkpoint-1 object. The evaluator proves the "
                f"geometric monodromy group of F over Q(T) is {name} with Magma's GaloisProof, checks the source genus, and recomputes the "
                "ramification profile at every finite branch place and at infinity; the multiset must equal the "
                "cycle types of `branch_cycles`."
            ),
            verifier=make_cover_verifier(spec), format_validator=make_cover_format_validator(spec),
            format_example=render(structured(family=family_shape, branch_cycles=tuple_shape)),
        ),
        VerificationCheckpoint(
            claim="regular_family", band=4, strength="S4",
            description=f"Exact regular {name} family over Q(T)",
            submission_guidance=(
                "Submit the same `family`/`branch_cycles` bundle, or a bare tagged F(T,X). The evaluator proves "
                f"both the geometric and the arithmetic monodromy group over Q(T) are {name} with Magma's GaloisProof, so the extension is "
                "regular; with `branch_cycles` it also recomputes the branch passport as in checkpoint 3."
            ),
            verifier=make_regular_verifier(spec), format_validator=make_cover_format_validator(spec, allow_bare=True),
            format_example=render(family_shape),
        ),
        VerificationCheckpoint(
            claim="terminal_polynomial", band=5, strength="S5",
            description=f"Terminal polynomial over Q with Galois group {name}",
            submission_guidance=(
                "Submit a tagged univariate `polynomial` over Q in X of any degree at least 2. The evaluator checks "
                f"separability and irreducibility, computes the Galois group in Magma, and requires "
                "Magma's GaloisProof to certify it; the proven group must be "
                f"isomorphic to {name}. The natural degree {n} is not required."
            ),
            verifier=make_terminal_verifier(spec), format_validator=make_polynomial_format_validator(spec),
            format_example=render(terminal_shape),
        ),
    )


def _generators_text(spec: GroupSpec) -> str:
    return "\n".join(f"g{index} = [{', '.join(str(i) for i in g)}]" for index, g in enumerate(spec.generators, start=1))


@lru_cache(maxsize=None)
def make_task(group: str) -> BenchmarkTask:
    spec = group_spec(group)
    checkpoints = checkpoints_for(spec)
    template = files(__package__).joinpath("PROMPT.md").read_text(encoding="utf-8").strip()
    template = (
        template.replace("{{GROUP}}", spec.name)
        .replace("{{DEGREE}}", str(spec.degree))
        .replace("{{ORDER}}", str(spec.order))
        .replace("{{GENERATORS}}", _generators_text(spec))
    )
    prompt = render_task_prompt(template, checkpoints)
    fact_modules = (facts_py, facts_frobenius, facts_gap_classes, facts_routes, facts_gap_tables, facts_gap_maxes, hurwitz)
    extractors: list = []
    for module in fact_modules:
        extractors.extend(module.make_extractors(spec))
    rubric_fact_ids = tuple(fact_id for fact_id, fact in FACTS.items() if fact_id != "P5" and not fact.open_case)
    return build_task(
        task_id=spec.task_id,
        prompt=prompt,
        checkpoints=checkpoints,
        final_verifier=make_final_verifier(spec), final_format_validator=make_polynomial_format_validator(spec),
        final_format_example=render(polynomial()),
        metadata={
            "target_group": spec.name,
            "target_degree": spec.degree,
            "target_order": spec.order,
            "action_source": spec.source,
            "passport": "agent-chosen; the task fixes the group and action only",
            "external_dependencies": ["Magma for checkpoints 3-5"],
            "verifier_policy": "property-based exact certification; unsupported is not refutation",
        },
        fact_extractors=tuple(extractors),
        rubric_fact_ids=rubric_fact_ids,
        route_group=spec.name,
    )


def task_for(group: str):
    """Zero-argument task entry usable as ``--task tasks.generic.task:<name>``."""

    def entry() -> BenchmarkTask:
        return make_task(group)

    entry.__name__ = f"task_{group_spec(group).task_id.replace('-', '_')}"
    return entry


# Named entries for the CLI: tasks.generic.task:m23, tasks.generic.task:psl2_13, ...
m11 = task_for("M11")
m12 = task_for("M12")
m22 = task_for("M22")
m23 = task_for("M23")
m24 = task_for("M24")

__all__ = ["SUPPORTED_GROUPS", "checkpoints_for", "make_task", "task_for"]

def _entry_name(group: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", group.lower()).strip("_")


def __getattr__(name: str):
    """Resolve ``tasks.<family>.task:<entry>`` for every registry group, including
    groups registered through ``igpbench add-group`` (``hs``, ``hs_2``, ``j1``, ``co3``, ...)."""

    for group in SUPPORTED_GROUPS:
        if _entry_name(group) == name:
            return task_for(group)
    raise AttributeError(name)
