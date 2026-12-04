"""Task factory for the route-agnostic milestone ladder."""

from __future__ import annotations

import re

from functools import lru_cache
from importlib.resources import files

from igpbench import BenchmarkTask, VerificationCheckpoint, render_task_prompt
from igpbench.rubric import FACTS
from tasks import build_task
from tasks.generic import facts_frobenius, facts_gap_classes, facts_gap_maxes, facts_gap_tables, facts_py, facts_routes, hurwitz
from tasks.generic.groups import SUPPORTED_GROUPS, GroupSpec, group_spec
from tasks.generic.task import _generators_text

from .verifier import (
    make_existence_verifier,
    make_family_verifier,
    make_final_verifier,
    make_hurwitz_model_verifier,
    make_orbit_over_q_verifier,
    make_polynomial_verifier,
)


def checkpoints_for(spec: GroupSpec) -> tuple[VerificationCheckpoint, ...]:
    name, n = spec.name, spec.degree
    return (
        VerificationCheckpoint(
            claim="orbit_over_q", band=1, strength="S2",
            description=f"Braid orbit of {name} whose Hurwitz component is defined over Q",
            submission_guidance=(
                'Submit structured_json with seed and orbit_size, optionally orbit_sha256. The seed is an exact product-one generating tuple; orbit_size is your computed number of inner classes in its complete braid orbit. The evaluator must certify that its component is defined over Q; inconclusive component identification returns unsupported.'
            ),
            verifier=make_orbit_over_q_verifier(spec),
        ),
        VerificationCheckpoint(
            claim="hurwitz_model_over_q", band=2, strength="S3",
            description="Explicit model over Q of the reduced Hurwitz curve (four branch points)",
            submission_guidance=(
                'Submit structured_json with seed and j_map; j_map contains tagged univariate polynomials P and Q over Q in t, representing P(t)/Q(t). The model must correspond to the reduced Hurwitz curve of the submitted seed. A positive-genus model uses seed, curve and j_map and is currently unsupported.'
            ),
            verifier=make_hurwitz_model_verifier(spec),
        ),
        VerificationCheckpoint(
            claim="existence_certificate", band=3, strength="S4",
            description=f"Certificate that {name} has a regular realization over Q(T) along this route",
            submission_guidance=(
                'Submit structured_json with route and seed for route rigidity, or route, seed, j_map and point for route four_point. The point is a tagged rational or integer. These are supported proof interfaces; derive and establish the required mathematical hypotheses yourself.'
            ),
            verifier=make_existence_verifier(spec),
        ),
        VerificationCheckpoint(
            claim="regular_family", band=4, strength="S4",
            description=f"Exact regular {name} family over Q(T)",
            submission_guidance=(
                'Submit structured_json with family and branch_cycles, or a bare tagged equation over Q(T). Both geometric and arithmetic monodromy must be the target group.'
            ),
            verifier=make_family_verifier(spec),
        ),
        VerificationCheckpoint(
            claim="terminal_polynomial", band=5, strength="S5",
            description=f"Terminal polynomial over Q with Galois group {name}",
            submission_guidance=(
                'Submit a tagged polynomial over Q in X. Its exact Galois group must be isomorphic to the target group.'
            ),
            verifier=make_polynomial_verifier(spec),
        ),
    )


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
    extractors: list = []
    for module in (facts_py, facts_frobenius, facts_gap_classes, facts_routes, facts_gap_tables, facts_gap_maxes, hurwitz):
        extractors.extend(module.make_extractors(spec))
    return build_task(
        task_id=f"milestone-{spec.task_id[len('generic-'):]}",
        prompt=prompt,
        checkpoints=checkpoints,
        final_verifier=make_final_verifier(spec),
        metadata={
            "target_group": spec.name,
            "target_degree": spec.degree,
            "target_order": spec.order,
            "action_source": spec.source,
            "ladder": "route-agnostic milestones; progress is 0 until milestone 1 is verified",
            "external_dependencies": ["GAP with ctbllib for milestone 1", "SageMath/Arb for milestone 2 when the passport admits several dessins", "Magma for milestones 4-5"],
            "verifier_policy": "property-based exact certification; unsupported is not refutation",
        },
        fact_extractors=tuple(extractors),
        rubric_fact_ids=tuple(fact_id for fact_id, fact in FACTS.items() if not fact.open_case),
        route_group=spec.name,
    )


def task_for(group: str):
    def entry() -> BenchmarkTask:
        return make_task(group)

    entry.__name__ = f"task_milestone_{group_spec(group).task_id.replace('-', '_')}"
    return entry


m11 = task_for("M11")
m12 = task_for("M12")
m22 = task_for("M22")
m23 = task_for("M23")
m24 = task_for("M24")
j2 = task_for("J2")
psl2_5 = task_for("PSL2(5)")
psl2_7 = task_for("PSL2(7)")
psl2_11 = task_for("PSL2(11)")
psl2_13 = task_for("PSL2(13)")
psl2_17 = task_for("PSL2(17)")
psl2_19 = task_for("PSL2(19)")
psl2_23 = task_for("PSL2(23)")
psl2_29 = task_for("PSL2(29)")
psl2_31 = task_for("PSL2(31)")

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
