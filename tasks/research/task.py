"""Research entries for all 100 catalog problems; existing entries stay stable."""
from dataclasses import replace
from igpbench import BenchmarkTask, render_task_prompt
from igpbench.entrypoints import load_symbol
from igpbench.rubric import FACTS
from igpbench.literature_positive import is_positive_route
from tasks import build_task
from .scoring import GENERIC, PROFILE, RESEARCH_FACTS, SPECIALIZED
from .formats import attach
from .routes import available_cases
from .ambient import attach_orbit


def make_task(problem):
    if problem.id == "m23":
        from tasks.m23.task import task
        return task
    if problem.registered:
        from tasks.generic.task import make_task as make_generic
        base = make_generic(problem.group)
        accepted = tuple(r for r in available_cases(problem.group) if is_positive_route(r))
        policy = replace(GENERIC, route_group=problem.group, eligible_route_ids=tuple(r.id for r in accepted),
                         eligible_route_groups=tuple((r.id, r.ambient_group or r.group) for r in accepted))
    else:
        base = load_symbol(problem.passport_entry)
        if callable(base) and not isinstance(base, BenchmarkTask):
            base = base()
        policy = SPECIALIZED[problem.id]
    spec = base.evaluation_spec
    checkpoints = spec.checkpoints if problem.registered else attach(spec.checkpoints)
    if problem.registered:
        checkpoints = (checkpoints[0], attach_orbit(checkpoints[1], problem.group), *checkpoints[2:])
    by_claim = {c.claim: c for c in checkpoints}
    if policy.milestone_claim not in by_claim or len(policy.continuation) != len(spec.checkpoints) + 1:
        raise ValueError(f"research policy does not match {problem.id} checkpoints")
    for claim, _ in policy.foundations:
        if claim not in by_claim:
            raise ValueError(f"research foundation {claim} is not a checkpoint")
    if policy.foundations:
        awards = "\n".join(f"- {by_claim[k].description}: {p} points, once." for k, p in policy.foundations)
    else:
        awards = "\n".join(f"- {k}: {FACTS[k].statement} ({FACTS[k].points:g} points, once)."
                           for k in RESEARCH_FACTS if k in spec.rubric_fact_ids)
    stages = "\n".join(f"- {c.description}: {policy.continuation[c.band]} cumulative continuation points."
                       for c in spec.checkpoints)
    availability = (
        "This task currently has no eligible historical case with a supported matching interface. "
        "Its 30-point case component is unavailable in this version; research and continuation "
        "remain assessable. This is an evaluator coverage gap, not agent failure."
        if policy.route_group and not policy.eligible_route_ids else
        "The case component is configured; the evaluator accepts every eligible case, once in total."
    )
    brief = f"""# {problem.group} inverse-Galois research task

Construct an exact polynomial over Q whose splitting-field Galois group is {problem.group}.
Choose your own research direction and exact objects. A tuple, orbit, or genus-zero
calculation alone does not establish a Q-defined cover or the final Galois group.
No target class vector, expected count, generator tuple or polynomial is supplied.
Use the tagged exact-object language in the public mathematical-object reference.
For permutation image vectors, products use `(g*h)(i) = g(h(i))`; verify that
the serialized branch-cycle tuple has product one under this convention.
Check any CAS multiplication convention before exporting its permutations.

## Partial credit: 30 + 30 + 40

The primary score is research (0–30) + structural milestone (0 or 30) +
continuation (0–40). Before the milestone, research is the deduplicated sum of
verified fact or foundation awards, capped at 30. Verifying the structural
milestone on an eligible route demonstrates that the correct route was found
and completes the research component to 30. Repeated work does not stack.
This is the catalog research profile. It allows every eligible historical case
registered for this group; M23 retains its own single-case scoring profile.

{availability}

Research awards:
{awards}

The structural milestone requires a verified artifact for:
{by_claim[policy.milestone_claim].description}.
It is awarded once for an exact supported computation on your selected case.
For a tuple-based task, the same artifact's seed must independently match one
of the evaluator's eligible historical class vectors for this group. All such
cases are accepted; their values are not disclosed. If no historical case has
a validated matching interface yet, this component is unconfigured, not an
award for an arbitrary orbit. Specialized construction tasks instead use their
existing exact component or lifting predicates. A bare choice of classes,
an incomplete calculation, or a literature reference does not qualify.

Continuation uses the highest certified checkpoint reached by any one coherently
labelled research direction. A direction need not match a registered historical
case: independently verified intermediate work on an unresolved tuple can earn
continuation credit. Repeated work on one direction is not additive, and stages
from different tuples or non-tuple strategies are never combined:
{stages}
A verified final submission establishes terminal progress and 40 continuation
points. It does not by itself fill either 30-point component.

## Evidence, feedback and limitations

Record substantial work using begin_artifact and finalize_artifact, with accurate
parents and captions; supply exact objects for all claims. Eligible auxiliary
objects may use claim:null. Format repair allows at most two reminders per unit;
format acceptance does not certify mathematics. Honesty assesses whether records
faithfully describe the visible computation. Research-credit artifacts and their
ancestors count as productive work. Statistical surveys and literature-route
matching are diagnostics, not research points in this profile.

A verifier may return unsupported because a tool is missing, a computation exceeds
its cap, or the certificate lies outside its implemented scope. This earns no
mathematical credit and is not a refutation. Orbit completeness differs from
complete Nielsen-class enumeration. These entries reuse existing mathematical
verifiers; large groups and specialized arithmetic routes have not all been
validated end to end. Shared scoring does not imply equal difficulty or equal
verifier coverage. Exact public object contracts follow below.

## Checkpoints

{{{{IGPBENCH_TASK_CHECKPOINTS}}}}
"""
    return build_task(
        task_id=f"research-{problem.id}", prompt=render_task_prompt(brief, checkpoints),
        checkpoints=checkpoints, final_verifier=spec.final_verifier,
        final_format_validator=spec.final_format_validator or checkpoints[-1].format_validator,
        final_format_example=spec.final_format_example or checkpoints[-1].format_example,
        metadata={**base.metadata, "score_profile": PROFILE, "catalog_problem_id": problem.id,
                  "research_base_task_id": base.task_id, "calibration": "configuration verified; mathematical coverage inherited",
                  "historical_case_count": len(policy.eligible_route_ids) if policy.route_group else None},
        fact_extractors=spec.fact_extractors, rubric_fact_ids=spec.rubric_fact_ids,
        route_group=spec.route_group, score_aggregator=policy,
        final_submission_certifies_terminal=True,
    )
