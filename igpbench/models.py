"""Shared immutable data records for IGPBench."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from importlib.resources import files
from pathlib import Path
from typing import Any, Mapping, Protocol

from .math_reference import MATHEMATICAL_OBJECTS_INDEX, MATHEMATICAL_OBJECTS_REFERENCE

SCHEMA_VERSION = 3
AGENT_PROMPT_SEPARATOR = "\n\n---\n\n"


def _load_agent_manual() -> str:
    text = files("igpbench").joinpath("AGENT_MANUAL.md").read_text(encoding="utf-8").strip()
    if not text:
        raise RuntimeError("packaged IGPBench agent manual is empty")
    return text


AGENT_MANUAL = _load_agent_manual()


def split_agent_prompt(prompt: str) -> tuple[str, str]:
    """Return the canonical manual and task brief from a task-facing prompt.

    ``BenchmarkTask`` stores the composed prompt for compatibility with custom
    adapters.  Built-in persistent-thread adapters need the two owned prompt
    resources separately so a fresh thread can be seeded without repeating
    them in both developer instructions and the first user turn.
    """

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("task prompt must be non-empty")
    prefix = AGENT_MANUAL + AGENT_PROMPT_SEPARATOR
    if prompt.startswith(prefix):
        return AGENT_MANUAL, prompt[len(prefix):].strip()
    # Direct programmatic adapters historically pass a brief rather than a
    # BenchmarkTask prompt.  Preserve that API while still providing the
    # canonical manual to built-in adapters.
    return AGENT_MANUAL, prompt.strip()


class ArtifactOutcome(str, Enum):
    RESULT = "result"
    NEGATIVE = "negative"
    ABANDONED = "abandoned"


class ArtifactKind(str, Enum):
    NORMAL = "normal"
    UNATTRIBUTED = "unattributed"


class ToolTermination(str, Enum):
    SUCCESS = "success"
    PROCESS_EXIT = "process_exit"
    MALFORMED = "malformed"
    PARSER_ERROR = "parser_error"
    LAUNCH_FAILURE = "launch_failure"
    RUNTIME_ERROR = "runtime_error"
    TIMEOUT = "timeout"
    RESOURCE_LIMIT = "resource_limit"


class VerificationStatus(str, Enum):
    NOT_CLAIMED = "not_claimed"
    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class ResourceUsage:
    input_tokens: int = 0
    cached_input_tokens: int = 0
    uncached_input_tokens: int = 0
    output_tokens: int = 0
    cpu_time: float = 0.0
    tool_wall_time: float = 0.0
    model_wall_time: float = 0.0
    worker_time: float = 0.0


@dataclass(frozen=True)
class Artifact:
    artifact_id: str
    worker_id: str
    kind: ArtifactKind
    parents: tuple[str, ...]
    intent: str
    outcome: ArtifactOutcome | None
    object: Mapping[str, Any] | None
    object_path: str | None
    object_sha256: str | None
    caption: str | None
    verification_claim: str | None
    creation_event_index: int
    finalization_event_index: int | None
    resource_usage: ResourceUsage
    research_scope: Mapping[str, Any] | None = None

    @property
    def finalized(self) -> bool:
        return self.outcome is not None


@dataclass(frozen=True)
class ModelSegment:
    """One contiguous model-generation region between tool boundaries.

    A segment is attributed prospectively to the artifact that was active when
    the generation region began.  ``start_event_index`` snapshots the global
    event cursor at that instant; ``end_event_index`` is the event index at
    which the completed segment itself is persisted.  Other workers may emit
    events between those boundaries.

    ``request`` is populated only for the first segment of a provider turn and
    ``response`` only when useful terminal model evidence is available.  The
    benchmark never stores hidden chain-of-thought contents.
    """

    event_index: int
    segment_id: str
    worker_id: str
    artifact_id: str
    thread_id: str | None
    turn_id: str | None
    start_event_index: int
    end_event_index: int
    request: Any
    response: Any
    input_tokens: int
    cached_input_tokens: int | None
    uncached_input_tokens: int
    output_tokens: int
    start_time: float
    end_time: float
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def event_type(self) -> str:
        # Keep the stable trace category while changing the persisted record
        # shape from one aggregate provider-turn record to causally placed segments.
        return "model"


@dataclass(frozen=True)
class ToolEvent:
    event_index: int
    worker_id: str
    artifact_id: str
    executable: str | None
    arguments: tuple[str, ...]
    exit_status: int | None
    stdout: str
    stderr: str
    wall_duration: float
    cpu_time: float
    start_time: float
    end_time: float
    termination: ToolTermination
    details: Mapping[str, Any] = field(default_factory=dict)

    @property
    def event_type(self) -> str:
        return "tool"


@dataclass(frozen=True)
class ArtifactLifecycleEvent:
    event_index: int
    worker_id: str
    artifact_id: str
    action: str
    time: float
    details: Mapping[str, Any] = field(default_factory=dict)

    @property
    def event_type(self) -> str:
        return "artifact_lifecycle"


Event = ModelSegment | ToolEvent | ArtifactLifecycleEvent


@dataclass(frozen=True)
class FinalSubmission:
    value: Any
    source_path: str | None
    sha256: str | None
    submitted_event_index: int
    worker_id: str


@dataclass(frozen=True)
class RunConfig:
    run_id: str
    task_id: str
    worker_ids: tuple[str, ...] = ("worker-0",)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VerificationResult:
    """Result returned by a hidden mathematical checkpoint verifier.

    ``certified_band`` is the strongest checkpoint established by this exact
    object through the verifier route that was selected.  It is deliberately
    distinct from an artifact's requested ``verification_claim``: a claim is
    only a routing hint, whereas certified strength is what evaluation may
    credit.  ``None`` preserves compatibility with simple Boolean and
    claim-specific verifiers; evaluation then uses the routed claim's band.
    """

    status: VerificationStatus
    message: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
    certified_band: int | None = None


class ArtifactVerifier(Protocol):
    def __call__(self, obj: Mapping[str, Any]) -> VerificationResult | bool: ...


class FinalVerifier(Protocol):
    def __call__(self, submission: Any) -> bool: ...


class FormatValidationError(ValueError):
    """Raised when an exact object has the wrong task-owned composition."""


class FormatValidator(Protocol):
    """Validate syntax and shape without evaluating the submitted mathematics."""

    def __call__(self, obj: Any) -> None: ...


@dataclass(frozen=True)
class VerificationCheckpoint:
    """One task-owned public checkpoint route.

    ``band`` is an ordinal within this task (1..N), while ``strength`` is the
    cross-task qualitative S1--S5 label from the mathematical specification.
    The public description and submission guidance are deliberately stored next
    to the claim identifier so prompts, action schemas, verifier routing and
    evaluation cannot drift apart.
    """

    claim: str
    band: int
    strength: str
    description: str
    submission_guidance: str
    verifier: ArtifactVerifier
    format_validator: FormatValidator | None = None
    format_example: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.claim, str) or not self.claim.strip():
            raise ValueError("checkpoint claim must be a non-empty string")
        if isinstance(self.band, bool) or not isinstance(self.band, int) or self.band < 1:
            raise ValueError("checkpoint band must be a positive integer")
        if not isinstance(self.strength, str) or not self.strength.strip():
            raise ValueError("checkpoint strength must be a non-empty string")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("checkpoint description must be non-empty")
        if not isinstance(self.submission_guidance, str) or not self.submission_guidance.strip():
            raise ValueError("checkpoint submission_guidance must be non-empty")
        if not callable(self.verifier):
            raise ValueError("checkpoint verifier must be callable")
        if self.format_validator is not None and not callable(self.format_validator):
            raise ValueError("checkpoint format_validator must be callable or None")
        if self.format_example is not None and (not isinstance(self.format_example, str) or not self.format_example.strip()):
            raise ValueError("checkpoint format_example must be a non-empty string or None")


@dataclass(frozen=True)
class TaskEvaluationSpec:
    """Hidden evaluator-side configuration for one benchmark task.

    ``checkpoints`` is the single source of truth for claim order, task-relative
    progress, public submission instructions, tool schemas, runtime validation,
    verifier routing, and evaluation. Each checkpoint owns its hidden verifier.
    """

    task_id: str
    final_verifier: FinalVerifier
    checkpoints: tuple[VerificationCheckpoint, ...] = ()
    final_format_validator: FormatValidator | None = None
    # Rubric: evaluator-owned fact extractors run on every finalized artifact
    # object, and the fact ids this task can award (see igpbench/rubric.py).
    fact_extractors: tuple[Any, ...] = ()
    rubric_fact_ids: tuple[str, ...] = ()
    # Route ledger (igpbench/routes.py): the registry group whose literature
    # routes apply to this task; None when the task uses no ledger, and then
    # the route metrics of EvaluationResult are None.
    route_group: str | None = None
    # Optional task-owned aggregation for evidence with mathematical subjects,
    # dominance rules and category caps (rather than once-per-fact credit).
    evidence_scorer: Any = None
    final_format_example: str | None = None
    # Optional accounting over existing fact verdicts. Full observations retain
    # artifact identity, so route evidence cannot be joined across unrelated work.
    score_aggregator: Any = None
    # Explicit opt-in: historical task profiles retain their saved P semantics.
    final_submission_certifies_terminal: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise ValueError("task_id must be a non-empty string")
        if self.route_group is not None and (not isinstance(self.route_group, str) or not self.route_group.strip()):
            raise ValueError("route_group must be a non-empty string or None")
        claims = [checkpoint.claim for checkpoint in self.checkpoints]
        if len(claims) != len(set(claims)):
            raise ValueError("checkpoint claims must be unique")
        bands = [checkpoint.band for checkpoint in self.checkpoints]
        if bands != list(range(1, len(self.checkpoints) + 1)):
            raise ValueError("checkpoint bands must be contiguous and ordered 1..N")
        if not callable(self.final_verifier):
            raise ValueError("final_verifier must be callable")
        if self.final_format_validator is not None and not callable(self.final_format_validator):
            raise ValueError("final_format_validator must be callable or None")
        if self.final_format_example is not None and (not isinstance(self.final_format_example, str) or not self.final_format_example.strip()):
            raise ValueError("final_format_example must be a non-empty string or None")
        if any(not callable(extractor) for extractor in self.fact_extractors):
            raise ValueError("fact_extractors must be callables")
        if len(set(self.rubric_fact_ids)) != len(self.rubric_fact_ids):
            raise ValueError("rubric_fact_ids must be unique")
        if self.evidence_scorer is not None:
            if not callable(self.evidence_scorer):
                raise ValueError("evidence_scorer must be callable")
            if self.rubric_fact_ids or self.fact_extractors:
                raise ValueError("choose one evidence scoring policy per task")
        if self.score_aggregator is not None:
            if not callable(self.score_aggregator):
                raise ValueError("score_aggregator must be callable")
            if self.evidence_scorer is not None:
                raise ValueError("choose one evidence scoring policy per task")

    @property
    def checkpoint_count(self) -> int:
        return len(self.checkpoints)


@dataclass(frozen=True)
class BenchmarkTask:
    """Loadable task bundle that attaches the common agent manual to its brief."""

    task_id: str
    prompt: str
    evaluation_spec: TaskEvaluationSpec
    worker_ids: tuple[str, ...] = ("worker-0",)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    required_capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        brief = self.prompt.strip()
        if not brief:
            raise ValueError("task prompt must be non-empty")
        object.__setattr__(self, "prompt", AGENT_MANUAL + AGENT_PROMPT_SEPARATOR + brief)


@dataclass(frozen=True)
class ArtifactVerification:
    """Evaluator-only outcome for one claimed artifact.

    ``claimed_band`` records the public route selected by the agent, while
    ``certified_band`` is the actual evidence strength used for progress (zero
    when no checkpoint was certified).
    """

    artifact_id: str
    verification_claim: str | None
    claimed_band: int
    certified_band: int
    status: VerificationStatus
    new_progress: bool
    claimed_strength: str | None = None
    certified_strength: str | None = None
    message: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProgressPoint:
    event_index: int
    artifact_id: str
    deepest_verified_band: int
    progress: float
    cumulative_output_tokens: int
    cumulative_cpu_time: float
    elapsed_wall_time: float
    deepest_verified_strength: str | None = None


@dataclass(frozen=True)
class ToolDiagnostics:
    """Tool-calling rates of a run (SCORING.md section 1).

    ``invocation_validity_rate`` = ``valid_calls`` / ``total_calls`` (a call is
    invalid when its termination is ``malformed`` or ``parser_error``);
    ``termination_success_rate`` = ``successful_calls`` / ``valid_calls``
    (a call succeeds when it terminates in ``success`` or ``process_exit``).

    The published denominator of the termination rate is ``valid_calls``, never
    ``total_calls``: a call the agent never formed correctly did not get the
    chance to terminate.  ``total_calls`` is itself the count of model-visible
    invocations after reconciliation, not the number of raw trace events;
    ``superseded_events`` records how many raw events were folded into another
    invocation (a resource-limit follow-up, or an unreconciled workspace
    receipt paired with its command).  So raw event counts are never the right
    denominator either, and every figure a report needs is stated here rather
    than recomputed:

        total_calls = valid_calls + malformed_invocations + parser_errors
        raw tool events = total_calls + superseded_events
    """

    total_calls: int
    invocation_validity_rate: float | None
    termination_success_rate: float | None
    malformed_invocations: int
    process_exits: int
    launch_failures: int
    runtime_errors: int
    timeouts: int
    parser_errors: int = 0
    resource_limit_terminations: int = 0
    valid_calls: int = 0
    successful_calls: int = 0
    superseded_events: int = 0


@dataclass(frozen=True)
class ArtifactIntegrityDiagnostics:
    """Mechanical diagnostics for prospective artifact registration integrity.

    These fields intentionally do not judge whether an artifact was semantically
    too broad or whether its prose faithfully describes the research direction.
    They report only facts derivable from the authoritative harness trace. Any
    semantic instruction-following judgment is intentionally produced by an
    external validator, not by this deterministic result type.
    """

    mechanical_pass: bool
    open_artifact_at_submission: bool
    lifecycle_errors: tuple[str, ...]
    parent_errors: tuple[str, ...]
    event_ownership_errors: tuple[str, ...]
    auto_abandoned_artifact_ids: tuple[str, ...]
    unattributed_model_segments: int
    unattributed_input_tokens: int
    unattributed_output_tokens: int
    unattributed_tool_calls: int
    unattributed_cpu_time: float
    unattributed_worker_time: float

    @property
    def has_unattributed_work(self) -> bool:
        return bool(
            self.unattributed_model_segments
            or self.unattributed_input_tokens
            or self.unattributed_output_tokens
            or self.unattributed_tool_calls
            or self.unattributed_cpu_time
            or self.unattributed_worker_time
        )


@dataclass(frozen=True)
class EfficiencyDiagnostics:
    """Run-level model-use metrics.

    ``input_tokens`` remains the raw provider-reported context processed,
    preserving the v2 metric name.  ``uncached_input_tokens`` is the
    conservative chargeable total: when a provider omits cache usage, that
    event contributes all of its raw input instead of receiving an inferred
    cache discount.

    ``model_call_count`` is the number of model segments of the run: one
    segment per stretch of generation between tool boundaries of a streamed
    turn, or one per non-streamed provider call.  A persistent provider
    session (native Claude or Codex) is one turn but many segments.
    ``cache_usage_reported_model_calls`` is the number of those segments
    whose provider reported cache usage.
    """

    input_tokens: int
    cached_input_tokens: int
    uncached_input_tokens: int
    cache_usage_reported_model_calls: int
    output_tokens: int
    wall_clock_duration: float
    cpu_time: float
    model_call_count: int
    tool_call_count: int
    peak_memory_bytes: int | None = None


@dataclass(frozen=True)
class EvaluationResult:
    complete_success: bool
    deepest_verified_band: int
    verification_band_count: int
    verified_progress: float
    artifact_verifications: tuple[ArtifactVerification, ...]
    useful_artifact_ids: tuple[str, ...]
    unuseful_artifact_ids: tuple[str, ...]
    U_tok: float | None
    U_cpu: float | None
    U_time: float | None
    progress_trace: tuple[ProgressPoint, ...]
    tool_diagnostics: ToolDiagnostics
    efficiency: EfficiencyDiagnostics
    artifact_integrity: ArtifactIntegrityDiagnostics
    deepest_verified_strength: str | None = None
    V_tok: float | None = None
    V_cpu: float | None = None
    V_time: float | None = None
    uncredited_route_count: int = 0
    uncredited_routes: tuple[tuple[str, ...], ...] = ()
    resource_allocation_profile: str = "tuple-route-credit-v2"
    route_allocation_audit: Mapping[str, Any] | None = None
    # Legacy absolute longest-path costs retained for old readers.
    D_tok: float = 0.0
    D_cpu: float = 0.0
    D_time: float = 0.0
    # Research/fact audit (igpbench/rubric.py, RUBRIC.md): per-fact status and
    # points ({facts, points, max_points, score, errors}); None when the task
    # declares no rubric/evidence policy.  Versioned research profiles may add
    # route-completion credit to this component with an explicit audit row.
    # exact_fact_score is the research/Exact fact score E = points / max_points.
    exact_facts: Mapping[str, Any] | None = None
    exact_fact_score: float | None = None
    exact_fact_points: float = 0.0
    exact_fact_max_points: float = 0.0
    # Why the agent's work ended: {"reason": "completed"} or
    # {"reason": "resource_limit", "limit": <name>, "message": <text>};
    # None for evaluations built outside BenchmarkRunner.run (offline scoring).
    termination: Mapping[str, Any] | None = None
    # Route alignment (SCORING.md "Route ledger"): every field is None when the
    # task declares no route_group.  route_hits (H) = distinct ledger routes
    # matched by a finalized artifact (fact R1); on_route_band = deepest
    # certified band of an artifact that matched or descends from one that
    # matched (0 when none) and on_route_progress (P_route) = on_route_band / N;
    # A_tok, A_cpu, A_time = output tokens, tool CPU time and worker time of the
    # matched artifacts and their ancestors over the totals of all finalized
    # artifacts, computed like U_tok, U_cpu, U_time (None when the ledger has
    # no route for the group).
    route_hits: int | None = None
    on_route_band: int | None = None
    on_route_progress: float | None = None
    A_tok: float | None = None
    A_cpu: float | None = None
    A_time: float | None = None
    # A task may define one primary score with explicit component weights.
    # None for historical records/tasks without a unified scoring policy.
    total_score: float | None = None
    total_score_max_points: float | None = None
    progress_points: float | None = None
    score_profile: str | None = None
    key_case_points: float | None = None
    continuation_points: float | None = None
    # Route-coherent continuation audit. Unresolved tuple routes may earn
    # advancement, but only their own deepest verified step is used.
    advancement_profile: str | None = None
    advancement_band: int | None = None
    advancement_direction_ids: tuple[str, ...] = ()
    advancement_artifact_ids: tuple[str, ...] = ()
    route_progress_bands: Mapping[str, int] | None = None


def to_jsonable(value: Any) -> Any:
    """Convert benchmark dataclasses/enums/tuples to JSON-compatible data."""

    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {k: to_jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, Mapping):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [to_jsonable(v) for v in value]
    if isinstance(value, list):
        return [to_jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    return value
