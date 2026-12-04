"""Verification-kind routing and benchmark-owned artifact protocol instructions."""

from __future__ import annotations

from typing import Any, Callable, Iterable

from .models import VerificationCheckpoint, VerificationResult, VerificationStatus


class UnsupportedVerification(RuntimeError):
    """Raised by a verifier when a mathematically valid route is not operationally supported."""


def validate_verification_claim(
    claim: str | None, allowed_claims: Iterable[str] | None = None
) -> str | None:
    if claim is None:
        return None
    if not isinstance(claim, str):
        raise ValueError("verification_claim must be a string or None")
    allowed = () if allowed_claims is None else tuple(allowed_claims)
    if claim not in allowed:
        rendered = ", ".join(allowed) if allowed else "<none>"
        raise ValueError(f"unknown verification_claim {claim!r}; expected one of: {rendered}")
    return claim


def coerce_verification_result(value: Any) -> VerificationResult:
    """Normalize task verifiers that return either bool or VerificationResult."""

    if isinstance(value, VerificationResult):
        if value.status not in {
            VerificationStatus.VERIFIED,
            VerificationStatus.NOT_VERIFIED,
            VerificationStatus.UNSUPPORTED,
        }:
            raise ValueError("artifact verifier returned an invalid verification status")
        return value
    if isinstance(value, bool):
        return VerificationResult(
            VerificationStatus.VERIFIED if value else VerificationStatus.NOT_VERIFIED
        )
    raise TypeError("artifact verifier must return bool or VerificationResult")


def build_artifact_protocol_prompt(
    enabled_claims: Iterable[VerificationCheckpoint] | None = None,
) -> str:
    """Return benchmark-owned artifact instructions for one task.

    Pass the task's ``VerificationCheckpoint`` objects so the same task-owned
    schema controls the prompt, tool enum, runtime validation, and evaluator
    routing. Checkpoint objects are the only accepted input because the hidden
    verifier is part of that same task-owned record.
    """

    checkpoints = tuple(enabled_claims or ())
    if not all(isinstance(item, VerificationCheckpoint) for item in checkpoints):
        raise TypeError("enabled_claims must contain only VerificationCheckpoint objects")

    if checkpoints:
        lines = []
        for checkpoint in checkpoints:
            strength = f", {checkpoint.strength}" if checkpoint.strength else ""
            lines.append(
                f'- `{checkpoint.claim}` (Checkpoint {checkpoint.band}{strength}): '
                f'{checkpoint.description} Submission: {checkpoint.submission_guidance}'
            )
        kinds = "\n".join(lines)
    else:
        kinds = "- This task exposes no artifact checkpoint verifier; use `verification_claim=null`."

    return "\n".join(
        (
            "IGPBench active artifact routes",
            "The canonical agent manual and task brief define action syntax, artifacts, exact-object rules, and submission.",
            "A serious run is expected to produce many bounded artifacts over time; use a new artifact for each materially changed direction, candidate, method, or conclusion.",
            "Each artifact should ideally cover one research direction only. Make its intent as specific and concrete as possible; split a broad or multi-step investigation into separate artifacts.",
            "While an artifact remains active, use `update_artifact` to correct its intent (name/purpose), finalized parents, or caption (public explanation) as evidence changes; omitted fields remain unchanged. If the direction changes materially, finalize it and begin a new artifact.",
            "Checkpoint artifacts should preserve the important exact objects or bounded results encountered along the research path (for example a candidate, certificate, invariant, or exact negative), not just a progress label. Choose the next object or direction using the evidence and promise of the current results.",
            "Only the task-specific verification_claim routes below are evaluator-supported for this run; use null otherwise.",
            "Artifact and final-submission format errors are returned to you for repair, with at most two reminders per submission. Correct the format yourself, preserving the mathematical result. Original attempts and feedback are retained for instruction-following metrics; repairs use the existing run budget. Format acceptance says nothing about mathematical correctness.",
            "A claim selects a verifier route; the evaluator credits the strongest checkpoint the exact object certifies. Direct jumps are allowed.",
            kinds,
        )
    )


ARTIFACT_PROTOCOL_PROMPT = build_artifact_protocol_prompt()


TASK_CHECKPOINTS_MARKER = "{{IGPBENCH_TASK_CHECKPOINTS}}"

def render_task_checkpoint_section(checkpoints: Iterable[VerificationCheckpoint]) -> str:
    """Render the public task-checkpoint section from the task-owned schema.

    Claim identifiers, checkpoint descriptions, and submission guidance live in
    :class:`VerificationCheckpoint` objects. Task Markdown templates contain
    only ``TASK_CHECKPOINTS_MARKER`` so those public details cannot drift from
    tool schemas, runtime validation, or evaluator routing.
    """

    items = tuple(checkpoints)
    if not items:
        return "This task exposes no artifact checkpoint verifier. Use `verification_claim=null`."
    lines = [
        "This section is generated from the task's canonical checkpoint schema. The claim strings below are the only task-specific `verification_claim` values exposed by the harness. They are milestones, not a compulsory linear ritual: submit the strongest exact object you have.",
        "",
        "| # | claim | strength | checkpoint | exact submission |",
        "|---:|---|---|---|---|",
    ]
    for checkpoint in items:
        description = checkpoint.description.replace("|", "\\|").replace("\n", " ")
        guidance = checkpoint.submission_guidance.replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {checkpoint.band} | `{checkpoint.claim}` | {checkpoint.strength} | {description} | {guidance} |"
        )
    return "\n".join(lines)


def render_task_prompt(template: str, checkpoints: Iterable[VerificationCheckpoint]) -> str:
    """Inject the generated checkpoint section into a public prompt template.

    The template is intentionally forbidden from spelling any checkpoint claim
    identifier itself. That makes drift a load-time error instead of a silent
    documentation/schema mismatch.
    """

    if not isinstance(template, str) or not template.strip():
        raise ValueError("task prompt template must be non-empty")
    items = tuple(checkpoints)
    marker_count = template.count(TASK_CHECKPOINTS_MARKER)
    if marker_count != 1:
        raise ValueError(
            f"task prompt template must contain {TASK_CHECKPOINTS_MARKER!r} exactly once; found {marker_count}"
        )
    duplicated = [checkpoint.claim for checkpoint in items if checkpoint.claim in template]
    if duplicated:
        raise ValueError(
            "task prompt template duplicates canonical checkpoint claim identifiers: "
            + ", ".join(duplicated)
        )
    return template.replace(TASK_CHECKPOINTS_MARKER, render_task_checkpoint_section(items)).strip() + """

## Route resource attribution
For resource accounting, record the target group and conjugacy-class tuple
for each research artifact. Work on the same tuple belongs to one route,
regardless of method or braid orbit; ordering is ignored, multiplicity retained.
You may finalize a separate claim:null structured_json annotation with value:
{"route_attribution":{"artifacts":["artifact-id"],"routes":[{"group":"your group","classes":["your exact class labels"]}]}}
List multiple routes for genuinely shared work (cost is split equally).
Use routes:"public" for general preparation not specific to a tuple.
Include the annotation's own artifact ID when assigning its cost. Do not
invent class labels when unknown. These declarations confer no mathematical
credit; independently identified classes take precedence. Keep mathematical
certificate objects unchanged and place attribution in separate annotations.
"""


def make_branch_cycle_verifier(
    target_group: dict[str, Any],
    *,
    class_representatives: list[dict[str, Any]] | None = None,
    expected_genus: int | None = None,
    group_recognizer: Callable[[Any], bool] | None = None,
):
    """Build an exact Band-1 verifier for a finite permutation action.

    This helper implements the finite-group checks from the verification scheme:
    target-group/class membership, product one, generation, and optional
    Riemann--Hurwitz genus.  IGPBench permutation products use the standard
    right-to-left function convention ``(g*h)(i) = g(h(i))``.  Product-one is
    checked directly on image vectors rather than relying on a CAS/library's
    overloaded multiplication convention.

    By default the generated subgroup is compared with ``target_group`` in its
    supplied coordinates.  A task whose natural action has a separate exact,
    relabeling-invariant recognition theorem may instead pass
    ``group_recognizer``.  In that mode class representatives are checked by
    their cycle types, so it is appropriate only when those cycle types
    distinguish the requested target-group classes.  This prevents a fixed
    calibration labeling from becoming an acceptance condition.
    """

    from sympy.combinatorics import Permutation as SymPermutation
    from sympy.combinatorics.perm_groups import PermutationGroup as SymPermutationGroup

    from .objects import canonicalize_object

    group_obj = canonicalize_object(target_group)
    if group_obj["type"] != "permutation_group":
        raise ValueError("target_group must be a permutation_group object")
    degree = group_obj["value"]["degree"]

    def to_perm(obj: dict[str, Any]) -> SymPermutation:
        c = canonicalize_object(obj)
        if c["type"] != "permutation" or c["value"]["degree"] != degree:
            raise ValueError("branch-cycle entries must be permutations in the target degree")
        return SymPermutation([x - 1 for x in c["value"]["images"]], size=degree)

    def image_vector(obj: dict[str, Any]) -> tuple[int, ...]:
        c = canonicalize_object(obj)
        if c["type"] != "permutation" or c["value"]["degree"] != degree:
            raise ValueError("branch-cycle entries must be permutations in the target degree")
        return tuple(int(x) for x in c["value"]["images"])

    def compose(left: tuple[int, ...], right: tuple[int, ...]) -> tuple[int, ...]:
        # Standard function composition: (left * right)(i) = left(right(i)).
        return tuple(left[right[i] - 1] for i in range(degree))

    target_gens = [to_perm(g) for g in group_obj["value"]["generators"]]
    if not target_gens:
        target_gens = [SymPermutation(list(range(degree)), size=degree)]
    target = SymPermutationGroup(target_gens)
    class_reps = [to_perm(x) for x in class_representatives] if class_representatives is not None else None

    def cycle_type(perm: SymPermutation) -> tuple[int, ...]:
        seen: set[int] = set()
        lengths: list[int] = []
        for start in range(degree):
            if start in seen:
                continue
            current, length = start, 0
            while current not in seen:
                seen.add(current)
                current = perm.array_form[current]
                length += 1
            lengths.append(length)
        return tuple(sorted(lengths))

    def verifier(obj: dict[str, Any]) -> VerificationResult:
        try:
            c = canonicalize_object(obj)
            if c["type"] != "tuple":
                return VerificationResult(VerificationStatus.NOT_VERIFIED, "Band 1 expects a tuple of permutations")
            perms = [to_perm(x) for x in c["value"]]
            if not perms:
                return VerificationResult(VerificationStatus.NOT_VERIFIED, "branch-cycle tuple is empty")
            if class_reps is not None and len(perms) != len(class_reps):
                return VerificationResult(VerificationStatus.NOT_VERIFIED, "tuple length does not match prescribed conjugacy classes")
            vectors = [image_vector(x) for x in c["value"]]
            product_vector = tuple(range(1, degree + 1))
            for vector in vectors:
                product_vector = compose(product_vector, vector)
            if product_vector != tuple(range(1, degree + 1)):
                return VerificationResult(VerificationStatus.NOT_VERIFIED, "branch-cycle product is not the identity")
            generated = SymPermutationGroup(perms)
            if group_recognizer is None:
                if not generated.equals(target):
                    return VerificationResult(VerificationStatus.NOT_VERIFIED, "tuple does not generate the target permutation group")
                for i, g in enumerate(perms):
                    if not target.contains(g):
                        return VerificationResult(VerificationStatus.NOT_VERIFIED, f"entry {i} is not in the target group")
                    if class_reps is not None and g not in target.conjugacy_class(class_reps[i]):
                        return VerificationResult(VerificationStatus.NOT_VERIFIED, f"entry {i} is not in the prescribed conjugacy class")
            else:
                if not group_recognizer(generated):
                    return VerificationResult(VerificationStatus.NOT_VERIFIED, "tuple does not generate the target group in its natural action")
                if class_reps is not None:
                    for i, (g, representative) in enumerate(zip(perms, class_reps)):
                        if cycle_type(g) != cycle_type(representative):
                            return VerificationResult(VerificationStatus.NOT_VERIFIED, f"entry {i} does not have the prescribed invariant class data")
            details: dict[str, Any] = {"degree": degree}
            ramification = sum(degree - g.cycles for g in perms)
            genus_numerator = -2 * degree + ramification + 2
            if genus_numerator % 2 != 0:
                return VerificationResult(VerificationStatus.NOT_VERIFIED, "Riemann-Hurwitz data give a nonintegral genus")
            genus = genus_numerator // 2
            if genus < 0:
                return VerificationResult(VerificationStatus.NOT_VERIFIED, "Riemann-Hurwitz data give a negative genus")
            details["genus"] = genus
            if expected_genus is not None and genus != expected_genus:
                return VerificationResult(VerificationStatus.NOT_VERIFIED, f"verified genus {genus} != expected genus {expected_genus}")
            return VerificationResult(VerificationStatus.VERIFIED, details=details)
        except Exception as exc:
            return VerificationResult(VerificationStatus.NOT_VERIFIED, f"invalid Band-1 witness: {type(exc).__name__}: {exc}")

    return verifier
