"""Verification-based deterministic evaluation for IGPBench run records."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable, Iterable, Mapping, NamedTuple, Sequence

from .models import (
    Artifact,
    ArtifactIntegrityDiagnostics,
    ArtifactKind,
    ArtifactLifecycleEvent,
    ArtifactVerification,
    EfficiencyDiagnostics,
    EvaluationResult,
    ModelSegment,
    ProgressPoint,
    TaskEvaluationSpec,
    ToolDiagnostics,
    ToolEvent,
    ToolTermination,
    VerificationCheckpoint,
    VerificationResult,
    VerificationStatus,
)
from .objects import canonicalize_object
from .routes import RoutesError, routes_for
from .rubric import VERIFIED as FACT_VERIFIED, Fact, aggregate as aggregate_facts, facts_from_details
from .verification import UnsupportedVerification, coerce_verification_result


class EvaluationError(RuntimeError):
    pass


class _ArtifactEvaluation(NamedTuple):
    claimed_band: int
    certified_band: int
    result: VerificationResult
    observations: tuple[tuple[str, Fact], ...]
    rubric_errors: tuple[str, ...]


# ``evaluation.json`` keys used before the paper names were adopted on
# 2026-09-19 (SCORING.md section 7), new key -> old key.  Records written
# with the old keys (the pilot campaigns under ``campaigns/``) are read
# through ``evaluation_field`` and never rewritten.
LEGACY_KEYS: dict[str, str] = {
    "exact_facts": "rubric",
    "exact_fact_score": "rubric_score",
    "exact_fact_points": "rubric_points",
    "exact_fact_max_points": "rubric_max_points",
    "on_route_band": "route_depth",
    "A_tok": "on_route_token_fraction",
    "termination_success_rate": "execution_success_rate",
}


def evaluation_field(record: Mapping[str, Any], key: str, default: Any = None) -> Any:
    """``record[key]`` from an ``evaluation.json`` mapping (or its ``tool_diagnostics``),
    falling back to the key's pre-2026-09-19 name (``LEGACY_KEYS``).

    ``on_route_progress`` of a record that only carries a band (``on_route_band``
    or the old ``route_depth``) is that band over ``verification_band_count``.
    """

    if key in record:
        return record[key]
    old = LEGACY_KEYS.get(key)
    if old is not None and old in record:
        return record[old]
    if key == "on_route_progress":
        band = evaluation_field(record, "on_route_band")
        count = record.get("verification_band_count")
        if isinstance(band, int) and not isinstance(band, bool) and isinstance(count, int) and count > 0:
            return band / count
    return default


def _ratio(numerator: float, denominator: float) -> float:
    return 0.0 if denominator == 0 else numerator / denominator


def _useful_set(artifacts_by_id: Mapping[str, Artifact], new_progress_ids: Iterable[str]) -> set[str]:
    useful: set[str] = set()
    stack = list(new_progress_ids)
    while stack:
        artifact_id = stack.pop()
        if artifact_id in useful:
            continue
        artifact = artifacts_by_id[artifact_id]
        if artifact.kind == ArtifactKind.UNATTRIBUTED:
            continue
        useful.add(artifact_id)
        stack.extend(artifact.parents)
    return useful


def _progress_resource_totals(events: Sequence[Any], event_index: int) -> tuple[int, float]:
    output_tokens = 0
    cpu_time = 0.0
    for event in events:
        if event.event_index > event_index:
            continue
        if isinstance(event, ModelSegment):
            output_tokens += event.output_tokens
        elif isinstance(event, ToolEvent):
            cpu_time += event.cpu_time
    return output_tokens, cpu_time


def _effective_tool_events(events: Sequence[Any]) -> list[ToolEvent]:
    """Return one terminal trace event per model-visible tool invocation."""

    all_tools = [e for e in events if isinstance(e, ToolEvent)]
    # A command that crosses a run-level resource limit produces a synthetic
    # follow-up event. Treat that event as the invocation's terminal outcome,
    # rather than counting one model-visible command twice.
    replaced_event_indices = {
        event.details.get("caused_by_event")
        for event in all_tools
        if isinstance(event.details, Mapping)
        and isinstance(event.details.get("caused_by_event"), int)
    }
    # A native MCP result can lose its runner receipt at the same instant a
    # long command finishes. The adapter records the missing receipt, while
    # the bridge may record the command a few milliseconds later. Both trace
    # events must remain visible, but they describe one model-visible call.
    # Keep whichever event was recorded last: an already-finished command
    # followed by a missing receipt is a transport failure; a command that
    # finishes after the missing receipt retains its actual termination.
    bridge_executables = {
        "shell": "/bin/sh",
        "read_file": "igpbench-workspace-read",
        "write_file": "igpbench-workspace-write_file",
        "apply_patch": "igpbench-workspace-apply_patch",
    }
    paired_indices: set[int] = set()
    model_boundaries = {event.event_index for event in events if isinstance(event, ModelSegment)}
    for missing in all_tools:
        if not isinstance(missing.details, Mapping) or missing.details.get("policy_violation") != "workspace_mcp_unreconciled":
            continue
        operation = missing.details.get("tool")
        if not isinstance(operation, str):
            continue
        expected_executable = bridge_executables.get(operation)
        candidates = [
            actual for actual in all_tools
            if actual is not missing
            and actual.event_index not in paired_indices
            and actual.worker_id == missing.worker_id
            and actual.artifact_id == missing.artifact_id
            and abs(actual.event_index - missing.event_index) <= 2
            # A model segment between the two tools means the agent made a
            # fresh tool request. Even if its receipt fails milliseconds
            # after the previous command, these are distinct invocations.
            and not any(index in model_boundaries for index in range(
                min(actual.event_index, missing.event_index) + 1,
                max(actual.event_index, missing.event_index),
            ))
            and abs(actual.end_time - missing.end_time) <= 0.25
            and actual.start_time <= missing.end_time
            and (
                (expected_executable is not None and actual.executable == expected_executable)
                or actual.executable == f"igpbench-mcp-{operation}"
                or (isinstance(actual.details, Mapping) and actual.details.get("operation") == operation)
            )
        ]
        if candidates:
            actual = min(candidates, key=lambda event: abs(event.end_time - missing.end_time))
            paired_indices.add(actual.event_index)
            replaced_event_indices.add(min(actual.event_index, missing.event_index))
    return [event for event in all_tools if event.event_index not in replaced_event_indices]


def _tool_diagnostics(events: Sequence[Any]) -> ToolDiagnostics:
    tools = _effective_tool_events(events)
    total = len(tools)
    superseded = sum(1 for e in events if isinstance(e, ToolEvent)) - total
    malformed = sum(e.termination == ToolTermination.MALFORMED for e in tools)
    parser_errors = sum(e.termination == ToolTermination.PARSER_ERROR for e in tools)
    process_exit = sum(e.termination == ToolTermination.PROCESS_EXIT for e in tools)
    launch = sum(e.termination == ToolTermination.LAUNCH_FAILURE for e in tools)
    runtime = sum(e.termination == ToolTermination.RUNTIME_ERROR for e in tools)
    timeouts = sum(e.termination == ToolTermination.TIMEOUT for e in tools)
    resource_limits = sum(e.termination == ToolTermination.RESOURCE_LIMIT for e in tools)
    valid = total - malformed - parser_errors
    # A nonzero ordinary process exit is an executed, valid tool call rather
    # than an infrastructure/runtime failure. Its status remains visible in
    # ``process_exits``; the rate measures transport/execution reliability.
    successes = sum(e.termination in {ToolTermination.SUCCESS, ToolTermination.PROCESS_EXIT} for e in tools)
    return ToolDiagnostics(
        total_calls=total,
        invocation_validity_rate=_ratio(valid, total) if total else None,
        termination_success_rate=_ratio(successes, valid) if valid else None,
        valid_calls=valid,
        successful_calls=successes,
        superseded_events=superseded,
        malformed_invocations=malformed,
        process_exits=process_exit,
        launch_failures=launch,
        runtime_errors=runtime,
        timeouts=timeouts,
        parser_errors=parser_errors,
        resource_limit_terminations=resource_limits,
    )


def uncredited_route_metrics(artifacts, useful_ids, observations=(), group=None, evidence_rows=()):
    from .route_allocation import allocation
    return allocation(artifacts, useful_ids, observations, group, evidence_rows)


def _mean_unproductive_path_cost(
    artifacts_by_id: Mapping[str, Artifact],
    unuseful_ids: set[str],
    resource: str,
) -> float:
    """Return the mean maximum directed path cost over unuseful components.

    Parent references point from an earlier artifact to a later one. The
    harness enforces that ordering, so creation order is a deterministic
    topological order for the induced artifact DAG.
    """

    if not unuseful_ids:
        return 0.0

    undirected: dict[str, set[str]] = {artifact_id: set() for artifact_id in unuseful_ids}
    for artifact_id in unuseful_ids:
        artifact = artifacts_by_id[artifact_id]
        for parent_id in artifact.parents:
            if parent_id not in unuseful_ids:
                continue
            undirected[artifact_id].add(parent_id)
            undirected[parent_id].add(artifact_id)

    components: list[set[str]] = []
    unseen = set(unuseful_ids)
    while unseen:
        root = min(unseen)
        unseen.remove(root)
        component = {root}
        stack = [root]
        while stack:
            current = stack.pop()
            for neighbor in undirected[current]:
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    component.add(neighbor)
                    stack.append(neighbor)
        components.append(component)

    path_costs: list[float] = []
    for component in components:
        longest: dict[str, float] = {}
        ordered = sorted(
            component,
            key=lambda artifact_id: (
                artifacts_by_id[artifact_id].creation_event_index,
                artifact_id,
            ),
        )
        for artifact_id in ordered:
            artifact = artifacts_by_id[artifact_id]
            weight = float(getattr(artifact.resource_usage, resource))
            predecessor_costs = [
                longest[parent_id]
                for parent_id in artifact.parents
                if parent_id in component
            ]
            longest[artifact_id] = weight + (max(predecessor_costs) if predecessor_costs else 0.0)
        path_costs.append(max(longest.values()))

    return sum(path_costs) / len(path_costs)


class RouteMetrics(NamedTuple):
    """Route alignment of one run (SCORING.md, "Route ledger"); every field is ``None`` without a ``route_group``."""

    route_hits: int | None
    on_route_band: int | None
    on_route_progress: float | None
    A_tok: float | None
    A_cpu: float | None
    A_time: float | None


_NO_ROUTE_METRICS = RouteMetrics(None, None, None, None, None, None)


def _route_metrics(
    spec: TaskEvaluationSpec,
    artifacts_by_id: Mapping[str, Artifact],
    produced_ids: set[str],
    certified_by_id: Mapping[str, int],
    observations: Sequence[tuple[str, Fact]],
    band_count: int,
) -> RouteMetrics:
    """Route alignment from the R1 facts (SCORING.md, "Route ledger").

    Every field is ``None`` when the task declares no ``route_group``.  A
    finalized artifact *matched* a route when its R1 fact is verified; the
    route ids come from that fact's evidence.  ``route_hits`` (H) counts
    distinct matched routes; ``on_route_band`` is the deepest certified band
    of an artifact that matched or has a matched ancestor (0 when none) and
    ``on_route_progress`` (P_route) is that band over ``band_count``;
    ``A_tok``, ``A_cpu``, ``A_time`` are the output-token, tool-CPU and
    worker-time shares of the on-route closure (the matched artifacts
    together with their ancestors), computed like ``U_tok``, ``U_cpu``,
    ``U_time`` over the useful set, and ``None`` when the ledger records no
    route for the group.
    """

    if spec.route_group is None:
        return _NO_ROUTE_METRICS
    try:
        ledger_routes = routes_for(spec.route_group)
    except RoutesError:
        ledger_routes = ()
    matched_routes: dict[str, set[str]] = {}
    for artifact_id, fact in observations:
        if fact.id != "R1" or fact.status != FACT_VERIFIED or artifact_id not in produced_ids:
            continue
        routes = fact.evidence.get("routes") or ()
        ids = {str(route["id"]) for route in routes if isinstance(route, Mapping) and "id" in route}
        if ids:
            matched_routes.setdefault(artifact_id, set()).update(ids)
    matched = set(matched_routes)
    route_hits = len(set().union(*matched_routes.values())) if matched_routes else 0
    on_route = _useful_set(artifacts_by_id, matched) & produced_ids
    on_route_band = 0
    for artifact_id in produced_ids:
        if _useful_set(artifacts_by_id, [artifact_id]) & matched:
            on_route_band = max(on_route_band, certified_by_id.get(artifact_id, 0))
    produced = [artifacts_by_id[artifact_id] for artifact_id in produced_ids]

    def share(resource: str) -> float:
        total = sum(getattr(artifact.resource_usage, resource) for artifact in produced)
        on_route_total = sum(getattr(artifact.resource_usage, resource) for artifact in produced if artifact.artifact_id in on_route)
        return _ratio(on_route_total, total)

    if ledger_routes:
        A_tok, A_cpu, A_time = share("output_tokens"), share("cpu_time"), share("worker_time")
    else:
        A_tok = A_cpu = A_time = None
    return RouteMetrics(route_hits, on_route_band, _ratio(on_route_band, band_count), A_tok, A_cpu, A_time)


def _certified_band(claimed_band: int, result: VerificationResult, band_count: int) -> int:
    """Return the evaluation credit for a successful verifier result.

    A verification claim selects a task verifier; it does not cap the fact
    that verifier can establish.  This lets a task accept a stronger exact
    certificate through a lower-band route without rewarding the same object
    again under each intermediate label.  A successful route must at least
    establish the checkpoint it was asked to assess.
    """

    if result.status != VerificationStatus.VERIFIED:
        if result.certified_band is not None:
            raise EvaluationError("only a verified result may declare certified_band")
        return 0
    band = claimed_band if result.certified_band is None else result.certified_band
    if isinstance(band, bool) or not isinstance(band, int) or not 1 <= band <= band_count:
        raise EvaluationError("verified result certified_band must be an integer from 1 through "
                              f"{band_count}")
    if band < claimed_band:
        raise EvaluationError(
            "verified result cannot certify a band below its routed verification claim "
            f"({band} < {claimed_band})"
        )
    return band


def _raise_if_stop(exc: Exception) -> None:
    # Import lazily: the runner and task-verifier modules share evaluation types.
    # A scheduler stop is control flow, never a verifier failure or rubric error.
    from .runner import GracefulStopRequested, ResourceLimitReached
    if isinstance(exc, (GracefulStopRequested, ResourceLimitReached)):
        raise exc


def _verify_artifact(
    artifact: Artifact, checkpoints: Mapping[str, VerificationCheckpoint], band_count: int
) -> tuple[int, int, VerificationResult]:
    claim = artifact.verification_claim
    if claim is None:
        return 0, 0, VerificationResult(VerificationStatus.NOT_CLAIMED)

    checkpoint = checkpoints.get(claim)
    if checkpoint is None:
        raise EvaluationError(
            f"artifact {artifact.artifact_id} contains a verification claim not exposed by this task: {claim!r}"
        )
    band = checkpoint.band
    if artifact.object is None:
        raise EvaluationError(f"claimed artifact {artifact.artifact_id} has no mathematical object")

    obj = canonicalize_object(artifact.object)
    try:
        result = coerce_verification_result(checkpoint.verifier(obj))
    except UnsupportedVerification as exc:
        result = VerificationResult(VerificationStatus.UNSUPPORTED, message=str(exc) or None)
    except Exception as exc:
        _raise_if_stop(exc)
        raise EvaluationError(
            f"verifier {claim!r} crashed for artifact {artifact.artifact_id}: {type(exc).__name__}: {exc}"
        ) from exc
    return band, _certified_band(band, result, band_count), result



def _artifact_integrity(harness: Any, artifacts: Sequence[Artifact], events: Sequence[Any]) -> ArtifactIntegrityDiagnostics:
    """Derive non-semantic artifact-registration diagnostics from the trace."""

    by_id = {artifact.artifact_id: artifact for artifact in artifacts}
    lifecycle = [event for event in events if isinstance(event, ArtifactLifecycleEvent)]
    lifecycle_by_artifact: dict[str, list[ArtifactLifecycleEvent]] = {}
    for event in lifecycle:
        lifecycle_by_artifact.setdefault(event.artifact_id, []).append(event)

    lifecycle_errors: list[str] = []
    parent_errors: list[str] = []
    ownership_errors: list[str] = []

    for artifact in artifacts:
        records = lifecycle_by_artifact.get(artifact.artifact_id, [])
        creation_action = "create_unattributed" if artifact.kind == ArtifactKind.UNATTRIBUTED else "begin"
        creations = [event for event in records if event.action == creation_action]
        if len(creations) != 1 or (creations and creations[0].event_index != artifact.creation_event_index):
            lifecycle_errors.append(f"{artifact.artifact_id}: invalid creation lifecycle")
        finalizations = [event for event in records if event.action == "finalize"]
        if artifact.kind == ArtifactKind.UNATTRIBUTED:
            if finalizations:
                lifecycle_errors.append(f"{artifact.artifact_id}: unattributed artifact was finalized")
        elif artifact.finalization_event_index is None:
            if finalizations:
                lifecycle_errors.append(f"{artifact.artifact_id}: finalization event without artifact finalization")
        elif len(finalizations) != 1 or finalizations[0].event_index != artifact.finalization_event_index:
            lifecycle_errors.append(f"{artifact.artifact_id}: invalid finalization lifecycle")
        if artifact.finalization_event_index is not None and artifact.finalization_event_index <= artifact.creation_event_index:
            lifecycle_errors.append(f"{artifact.artifact_id}: finalization does not follow creation")

        updates = [event for event in records if event.action == "update"]
        for update in updates:
            if update.event_index <= artifact.creation_event_index:
                lifecycle_errors.append(f"{artifact.artifact_id}: metadata update does not follow creation")
            if (
                artifact.finalization_event_index is not None
                and update.event_index >= artifact.finalization_event_index
            ):
                lifecycle_errors.append(f"{artifact.artifact_id}: metadata update follows finalization")

        for parent_id in artifact.parents:
            parent = by_id.get(parent_id)
            if parent is None:
                parent_errors.append(f"{artifact.artifact_id}: missing parent {parent_id}")
                continue
            if parent.kind == ArtifactKind.UNATTRIBUTED:
                parent_errors.append(f"{artifact.artifact_id}: unattributed parent {parent_id}")
                continue
            if parent.finalization_event_index is None or parent.finalization_event_index >= artifact.creation_event_index:
                parent_errors.append(f"{artifact.artifact_id}: parent {parent_id} was not finalized first")

    for event in events:
        artifact = by_id.get(getattr(event, "artifact_id", None))
        if artifact is None:
            ownership_errors.append(f"event {event.event_index}: unknown artifact owner")
            continue
        if getattr(event, "worker_id", None) != artifact.worker_id:
            ownership_errors.append(f"event {event.event_index}: worker/artifact ownership mismatch")

    # Reconstruct the active artifact at every model-segment start cursor. This
    # independently checks the prospective ownership rule introduced in schema v3.
    lifecycle_sorted = sorted(lifecycle, key=lambda event: event.event_index)
    unattributed_by_worker = {
        artifact.worker_id: artifact.artifact_id
        for artifact in artifacts
        if artifact.kind == ArtifactKind.UNATTRIBUTED
    }
    for segment in (event for event in events if isinstance(event, ModelSegment)):
        active = unattributed_by_worker.get(segment.worker_id)
        for event in lifecycle_sorted:
            if event.worker_id != segment.worker_id or event.event_index >= segment.start_event_index:
                continue
            if event.action in {"create_unattributed", "finalize"}:
                active = unattributed_by_worker.get(segment.worker_id)
            elif event.action == "begin":
                active = event.artifact_id
        if active is not None and segment.artifact_id != active:
            ownership_errors.append(
                f"event {segment.event_index}: model segment owner {segment.artifact_id} != active-at-start {active}"
            )

    # Resource attribution must agree with the authoritative events and lifecycle
    # intervals. This catches persistence/accounting corruption without requiring
    # a semantic judge.
    lifecycle_times = {(event.artifact_id, event.action): event.time for event in lifecycle}
    for artifact in artifacts:
        model = [event for event in events if isinstance(event, ModelSegment) and event.artifact_id == artifact.artifact_id]
        tools = [event for event in events if isinstance(event, ToolEvent) and event.artifact_id == artifact.artifact_id]
        usage = artifact.resource_usage
        expected = {
            "input_tokens": sum(event.input_tokens for event in model),
            "cached_input_tokens": sum(event.cached_input_tokens or 0 for event in model),
            "uncached_input_tokens": sum(event.uncached_input_tokens for event in model),
            "output_tokens": sum(event.output_tokens for event in model),
            "cpu_time": sum(event.cpu_time for event in tools),
            "tool_wall_time": sum(event.wall_duration for event in tools),
            "model_wall_time": sum(max(0.0, event.end_time - event.start_time) for event in model),
        }
        for field, value in expected.items():
            actual = getattr(usage, field)
            if abs(float(actual) - float(value)) > 1e-9:
                ownership_errors.append(f"{artifact.artifact_id}: resource_usage.{field} mismatch")
        if artifact.kind == ArtifactKind.NORMAL:
            begin = lifecycle_times.get((artifact.artifact_id, "begin"))
            finalize = lifecycle_times.get((artifact.artifact_id, "finalize"))
            if begin is not None and finalize is not None:
                expected_worker = max(0.0, finalize - begin)
                if abs(usage.worker_time - expected_worker) > 1e-9:
                    ownership_errors.append(f"{artifact.artifact_id}: resource_usage.worker_time mismatch")
        else:
            expected_worker = expected["tool_wall_time"] + expected["model_wall_time"]
            if abs(usage.worker_time - expected_worker) > 1e-9:
                ownership_errors.append(f"{artifact.artifact_id}: unattributed worker_time mismatch")

    submission = harness.submission
    open_at_submission = False
    if submission is not None:
        submit_index = submission.submitted_event_index
        submit_events = [
            event for event in lifecycle
            if event.action == "submit" and event.event_index == submit_index and event.worker_id == submission.worker_id
        ]
        if len(submit_events) != 1:
            lifecycle_errors.append("submission lifecycle event missing or duplicated")
        else:
            owner = by_id.get(submit_events[0].artifact_id)
            open_at_submission = bool(
                owner is not None
                and owner.kind == ArtifactKind.NORMAL
                and (owner.finalization_event_index is None or owner.finalization_event_index > submit_index)
            )

    auto_abandoned = tuple(sorted(
        artifact.artifact_id
        for artifact in artifacts
        if artifact.kind == ArtifactKind.NORMAL
        and artifact.outcome is not None
        and artifact.outcome.value == "abandoned"
        and artifact.caption == "Auto-abandoned at run termination"
    ))
    unattributed_ids = {
        artifact.artifact_id for artifact in artifacts if artifact.kind == ArtifactKind.UNATTRIBUTED
    }
    unattributed_models = [
        event for event in events if isinstance(event, ModelSegment) and event.artifact_id in unattributed_ids
    ]
    unattributed_tools = [
        event for event in _effective_tool_events(events) if event.artifact_id in unattributed_ids
    ]
    unattributed_worker_time = sum(
        artifact.resource_usage.worker_time for artifact in artifacts if artifact.artifact_id in unattributed_ids
    )
    structural_errors = lifecycle_errors + parent_errors + ownership_errors
    return ArtifactIntegrityDiagnostics(
        mechanical_pass=not structural_errors and not open_at_submission,
        open_artifact_at_submission=open_at_submission,
        lifecycle_errors=tuple(lifecycle_errors),
        parent_errors=tuple(parent_errors),
        event_ownership_errors=tuple(ownership_errors),
        auto_abandoned_artifact_ids=auto_abandoned,
        unattributed_model_segments=len(unattributed_models),
        unattributed_input_tokens=sum(event.input_tokens for event in unattributed_models),
        unattributed_output_tokens=sum(event.output_tokens for event in unattributed_models),
        unattributed_tool_calls=len(unattributed_tools),
        unattributed_cpu_time=sum(event.cpu_time for event in unattributed_tools),
        unattributed_worker_time=unattributed_worker_time,
    )

def evaluate_run(
    harness: Any,
    spec: TaskEvaluationSpec,
    *,
    allow_running: bool = False,
    verification_cache: dict[str, _ArtifactEvaluation] | None = None,
    on_checkpoint: Callable[[Sequence[ArtifactVerification]], None] | None = None,
) -> EvaluationResult:
    """Evaluate a Harness using hidden exact checkpoint verifiers.

    The agent chooses only an optional public verification-kind string. The hidden
    task evaluator owns the verifier implementations and their private task data.
    Only ``VERIFIED`` results can increase partial credit. ``UNSUPPORTED`` is kept
    distinct from mathematical failure.  Normal callers evaluate only terminated
    runs.  The runner's trusted live-score snapshot may set ``allow_running``;
    only finalized artifacts are then credited and the snapshot stays outside the
    evaluated system's workspace.
    """

    if harness.ended_at is None and not allow_running:
        raise EvaluationError("run must be terminated before evaluation")
    if harness.config.task_id != spec.task_id:
        raise EvaluationError("task evaluation spec does not match run task_id")
    checkpoints = spec.checkpoints
    checkpoint_by_claim = {checkpoint.claim: checkpoint for checkpoint in checkpoints}
    checkpoint_by_band = {checkpoint.band: checkpoint for checkpoint in checkpoints}
    band_count = len(checkpoints)
    artifacts = tuple(harness.artifacts)
    events = tuple(harness.events)
    by_id = {a.artifact_id: a for a in artifacts}

    finalized_normal = sorted(
        (a for a in artifacts if a.kind == ArtifactKind.NORMAL and a.finalization_event_index is not None),
        key=lambda a: a.finalization_event_index,
    )
    deepest = 0
    verifications: list[ArtifactVerification] = []
    new_progress_ids: list[str] = []
    trace: list[ProgressPoint] = []
    observations: list[tuple[str, Fact]] = []
    rubric_errors: list[str] = []

    for artifact in finalized_normal:
        cached = verification_cache.get(artifact.artifact_id) if verification_cache is not None else None
        if cached is None:
            claimed_band, certified_band, result = _verify_artifact(artifact, checkpoint_by_claim, band_count)
            artifact_observations: list[tuple[str, Fact]] = []
            artifact_errors: list[str] = []
            try:
                for fact in facts_from_details(result.details):
                    artifact_observations.append((artifact.artifact_id, fact))
            except ValueError as exc:
                raise EvaluationError(f"verifier for {artifact.artifact_id} returned malformed rubric facts: {exc}") from exc
            if artifact.object is not None and spec.fact_extractors:
                artifact_observations.extend(_extract_facts(artifact, spec.fact_extractors, artifact_errors))
            cached = _ArtifactEvaluation(
                claimed_band,
                certified_band,
                result,
                tuple(artifact_observations),
                tuple(artifact_errors),
            )
            if verification_cache is not None:
                verification_cache[artifact.artifact_id] = cached
        claimed_band, certified_band, result, artifact_observations, artifact_errors = cached
        observations.extend(artifact_observations)
        rubric_errors.extend(artifact_errors)
        is_new = certified_band > deepest
        if is_new:
            deepest = certified_band
            new_progress_ids.append(artifact.artifact_id)
        verifications.append(
            ArtifactVerification(
                artifact_id=artifact.artifact_id,
                verification_claim=artifact.verification_claim,
                claimed_band=claimed_band,
                certified_band=certified_band,
                status=result.status,
                new_progress=is_new,
                claimed_strength=(checkpoint_by_band[claimed_band].strength if claimed_band else None),
                certified_strength=(checkpoint_by_band[certified_band].strength if certified_band else None),
                message=result.message,
                details=result.details,
            )
        )
        if on_checkpoint is not None:
            on_checkpoint(tuple(verifications))
        output_tokens, cpu_time = _progress_resource_totals(events, artifact.finalization_event_index)
        trace.append(
            ProgressPoint(
                event_index=artifact.finalization_event_index,
                artifact_id=artifact.artifact_id,
                deepest_verified_band=deepest,
                progress=_ratio(deepest, band_count),
                cumulative_output_tokens=output_tokens,
                cumulative_cpu_time=cpu_time,
                elapsed_wall_time=max(0.0, _event_time(events, artifact.finalization_event_index) - harness.started_at),
                deepest_verified_strength=(checkpoint_by_band[deepest].strength if deepest else None),
            )
        )

    submission_value = harness.submission.value if harness.submission is not None else None
    complete_success = bool(spec.final_verifier(submission_value)) if harness.submission is not None else False
    if (spec.task_id == "m23" or spec.final_submission_certifies_terminal) and complete_success and deepest < band_count:
        # Opted-in research tasks can certify the terminal result directly through
        # submit(path), without a separate terminal artifact.
        deepest = band_count
        submission_event = harness.submission.submitted_event_index
        output_tokens, cpu_time = _progress_resource_totals(events, submission_event)
        trace.append(ProgressPoint(
            event_index=submission_event, artifact_id="final-submission",
            deepest_verified_band=deepest, progress=1.0,
            cumulative_output_tokens=output_tokens, cumulative_cpu_time=cpu_time,
            elapsed_wall_time=max(0.0, _event_time(events, submission_event) - harness.started_at),
            deepest_verified_strength=checkpoint_by_band[deepest].strength,
        ))
        # submit may precede auto-finalization of an open record. Keep the
        # time series chronological and credit the record that produced it.
        source_event = next((e for e in events if e.event_index == submission_event), None)
        source_id = getattr(source_event, "artifact_id", None)
        if source_id in by_id and by_id[source_id].kind == ArtifactKind.NORMAL:
            new_progress_ids.append(source_id)
        trace.sort(key=lambda point: point.event_index)
        trace = [replace(point, deepest_verified_band=deepest, progress=1.0,
                         deepest_verified_strength=checkpoint_by_band[deepest].strength)
                 if point.event_index >= submission_event else point for point in trace]

    rubric_summary: dict[str, Any] | None = None
    if spec.rubric_fact_ids:
        rubric_summary = aggregate_facts(observations, spec.rubric_fact_ids)
        rubric_summary["errors"] = rubric_errors
    if spec.evidence_scorer is not None:
        rubric_summary = spec.evidence_scorer(finalized_normal, verifications, complete_success=complete_success)
    if spec.score_aggregator is not None:
        rubric_summary = spec.score_aggregator(
            rubric_summary, verifications, observations=observations,
            artifacts=finalized_normal, complete_success=complete_success,
        )

    useful = _useful_set(by_id, new_progress_ids)
    if (spec.task_id == "m23" or spec.score_aggregator is not None) and rubric_summary:
        # Credited research and the case milestone are productive research work
        # even if they do not advance the construction checkpoint ladder.
        key_ids = set(rubric_summary.get("key_case_fact_ids") or ())
        credited = [fact.get("artifact_id") for fact_id, fact in (rubric_summary.get("facts") or {}).items()
                    if fact.get("points", 0) > 0 or fact_id in key_ids]
        useful.update(_useful_set(by_id, (aid for aid in credited if aid in by_id)))
    # V_q in the benchmark definition is the set of finalized, agent-created
    # artifacts. Harness-created unattributed buckets are reported separately
    # by artifact_integrity and must not enter allocation fractions or paths.
    produced_ids = {
        artifact.artifact_id
        for artifact in artifacts
        if artifact.kind == ArtifactKind.NORMAL and artifact.finalized
    }
    useful.intersection_update(produced_ids)
    unuseful = produced_ids - useful

    produced_artifacts = [artifact for artifact in artifacts if artifact.artifact_id in produced_ids]
    total_tok = sum(artifact.resource_usage.output_tokens for artifact in produced_artifacts)
    useful_tok = sum(artifact.resource_usage.output_tokens for artifact in produced_artifacts if artifact.artifact_id in useful)
    total_cpu = sum(artifact.resource_usage.cpu_time for artifact in produced_artifacts)
    useful_cpu = sum(artifact.resource_usage.cpu_time for artifact in produced_artifacts if artifact.artifact_id in useful)
    total_worker_time = sum(artifact.resource_usage.worker_time for artifact in produced_artifacts)
    useful_worker_time = sum(artifact.resource_usage.worker_time for artifact in produced_artifacts if artifact.artifact_id in useful)
    D_tok = _mean_unproductive_path_cost(by_id, unuseful, "output_tokens")
    D_cpu = _mean_unproductive_path_cost(by_id, unuseful, "cpu_time")
    D_time = _mean_unproductive_path_cost(by_id, unuseful, "worker_time")
    routes = _route_metrics(
        spec, by_id, produced_ids, {v.artifact_id: v.certified_band for v in verifications}, observations, band_count,
    )

    model_events = [e for e in events if isinstance(e, ModelSegment)]
    tool_events = _effective_tool_events(events)
    evaluation_end = harness.ended_at if harness.ended_at is not None else harness.now()
    # A model call is one model segment: one stretch of generation between
    # tool boundaries (or one non-streamed provider call).  A persistent
    # provider session is one thread/turn but many segments, so grouping by
    # turn id would report one call for a whole session; the package
    # diagnostics (igpbench/package.py) count transcript model lines the
    # same way.
    efficiency = EfficiencyDiagnostics(
        input_tokens=sum(e.input_tokens for e in model_events),
        cached_input_tokens=sum(e.cached_input_tokens or 0 for e in model_events),
        uncached_input_tokens=sum(e.uncached_input_tokens for e in model_events),
        cache_usage_reported_model_calls=sum(1 for e in model_events if e.cached_input_tokens is not None),
        output_tokens=sum(e.output_tokens for e in model_events),
        wall_clock_duration=max(0.0, evaluation_end - harness.started_at),
        cpu_time=sum(e.cpu_time for e in tool_events),
        model_call_count=len(model_events),
        tool_call_count=len(tool_events),
        peak_memory_bytes=None,
    )

    artifact_integrity = _artifact_integrity(harness, artifacts, events)

    advancement = (rubric_summary or {}).get("advancement_audit") or {}
    return EvaluationResult(
        complete_success=complete_success,
        deepest_verified_band=deepest,
        verification_band_count=band_count,
        verified_progress=_ratio(deepest, band_count),
        artifact_verifications=tuple(verifications),
        useful_artifact_ids=tuple(sorted(useful)),
        unuseful_artifact_ids=tuple(sorted(unuseful)),
        **uncredited_route_metrics(artifacts, useful, observations,
            getattr(spec, "route_group", None) or spec.task_id,
            (rubric_summary or {}).get("facts", {}).values()),
        progress_trace=tuple(trace),
        tool_diagnostics=_tool_diagnostics(events),
        efficiency=efficiency,
        artifact_integrity=artifact_integrity,
        deepest_verified_strength=(checkpoint_by_band[deepest].strength if deepest else None),
        D_tok=D_tok,
        D_cpu=D_cpu,
        D_time=D_time,
        total_score=(rubric_summary.get("total_points") if rubric_summary else None),
        total_score_max_points=(rubric_summary.get("max_total_points") if rubric_summary else None),
        progress_points=(rubric_summary.get("progress_points") if rubric_summary else None),
        score_profile=(rubric_summary.get("profile") if rubric_summary else None),
        key_case_points=(rubric_summary.get("key_case_points") if rubric_summary else None),
        continuation_points=(rubric_summary.get("continuation_points") if rubric_summary else None),
        advancement_profile=advancement.get("profile"),
        advancement_band=advancement.get("scored_band"),
        advancement_direction_ids=tuple(advancement.get("winning_direction_ids") or ()),
        advancement_artifact_ids=tuple(advancement.get("deepest_artifact_ids") or ()),
        route_progress_bands=advancement.get("direction_bands"),
        exact_facts=rubric_summary,
        exact_fact_score=(rubric_summary["score"] if rubric_summary else None),
        exact_fact_points=(rubric_summary["points"] if rubric_summary else 0.0),
        exact_fact_max_points=(rubric_summary["max_points"] if rubric_summary else 0.0),
        route_hits=routes.route_hits,
        on_route_band=routes.on_route_band,
        on_route_progress=routes.on_route_progress,
        A_tok=routes.A_tok,
        A_cpu=routes.A_cpu,
        A_time=routes.A_time,
    )


def _extract_facts(artifact: Artifact, extractors: Sequence[Any], errors: list[str]) -> list[tuple[str, Fact]]:
    """Run the task's fact extractors on one artifact object.

    An extractor that raises is recorded in ``errors`` and skipped: the
    rubric is secondary to the checkpoint score and must not abort a run.
    """

    found: list[tuple[str, Fact]] = []
    try:
        obj = canonicalize_object(artifact.object)
    except Exception as exc:
        _raise_if_stop(exc)
        errors.append(f"{artifact.artifact_id}: object does not canonicalize: {exc}")
        return found
    for extractor in extractors:
        try:
            for fact in extractor(obj):
                if not isinstance(fact, Fact):
                    raise TypeError(f"extractor returned {type(fact).__name__}, expected Fact")
                found.append((artifact.artifact_id, fact))
        except Exception as exc:
            _raise_if_stop(exc)
            errors.append(f"{artifact.artifact_id}: extractor {getattr(extractor, '__name__', repr(extractor))} failed: {type(exc).__name__}: {exc}")
    return found


def _event_time(events: Sequence[Any], event_index: int) -> float:
    for event in events:
        if event.event_index != event_index:
            continue
        if hasattr(event, "time"):
            return float(event.time)
        if hasattr(event, "end_time"):
            return float(event.end_time)
    raise EvaluationError(f"event_index {event_index} is missing from run record")
