"""Artifact lifecycle, event logging, attribution, and run-record persistence."""

from __future__ import annotations

import threading
import time
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .models import (
    Artifact,
    ArtifactKind,
    ArtifactLifecycleEvent,
    ArtifactOutcome,
    Event,
    FinalSubmission,
    ModelSegment,
    ResourceUsage,
    RunConfig,
    ToolEvent,
    ToolTermination,
    to_jsonable,
)
from .objects import canonicalize_object, deterministic_json, object_hash
from .verification import validate_verification_claim

SCHEMA_VERSION = 3
_UNSET = object()


class HarnessError(RuntimeError):
    pass


class ArtifactStateError(HarnessError):
    pass


class ParentArtifactError(HarnessError):
    pass


class SubmissionError(HarnessError):
    pass


@dataclass
class _MutableUsage:
    input_tokens: int = 0
    cached_input_tokens: int = 0
    uncached_input_tokens: int = 0
    output_tokens: int = 0
    cpu_time: float = 0.0
    tool_wall_time: float = 0.0
    model_wall_time: float = 0.0
    worker_time: float = 0.0

    def freeze(self) -> ResourceUsage:
        return ResourceUsage(
            input_tokens=self.input_tokens,
            cached_input_tokens=self.cached_input_tokens,
            uncached_input_tokens=self.uncached_input_tokens,
            output_tokens=self.output_tokens,
            cpu_time=self.cpu_time,
            tool_wall_time=self.tool_wall_time,
            model_wall_time=self.model_wall_time,
            worker_time=self.worker_time,
        )


@dataclass
class _ArtifactState:
    artifact_id: str
    worker_id: str
    kind: ArtifactKind
    parents: tuple[str, ...]
    intent: str
    creation_event_index: int
    outcome: ArtifactOutcome | None = None
    object: Mapping[str, Any] | None = None
    object_path: str | None = None
    object_sha256: str | None = None
    caption: str | None = None
    verification_claim: str | None = None
    finalization_event_index: int | None = None
    research_scope: Mapping[str, Any] | None = None
    usage: _MutableUsage = field(default_factory=_MutableUsage)

    def freeze(self) -> Artifact:
        return Artifact(
            artifact_id=self.artifact_id,
            worker_id=self.worker_id,
            kind=self.kind,
            parents=self.parents,
            intent=self.intent,
            outcome=self.outcome,
            object=deepcopy(self.object),
            object_path=self.object_path,
            object_sha256=self.object_sha256,
            caption=self.caption,
            verification_claim=self.verification_claim,
            creation_event_index=self.creation_event_index,
            finalization_event_index=self.finalization_event_index,
            resource_usage=self.usage.freeze(),
            research_scope=deepcopy(self.research_scope),
        )


@dataclass
class _WorkerState:
    worker_id: str
    unattributed_artifact_id: str
    active_artifact_id: str
    active_since: float | None


class Harness:
    """Harness-owned append-only record for one benchmark run.

    A single Harness owns the run-level artifact DAG. Each worker has one active
    artifact pointer, so multiple agents may work concurrently while depending on
    artifacts finalized by other workers.
    """

    def __init__(
        self,
        run_dir: str | Path,
        config: RunConfig,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.run_dir = Path(run_dir).resolve()
        self.workspace_dir = self.run_dir / "workspace"
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._lock = threading.RLock()
        if not isinstance(config.run_id, str) or not config.run_id.strip():
            raise HarnessError("run_id must be a non-empty string")
        if not isinstance(config.task_id, str) or not config.task_id.strip():
            raise HarnessError("task_id must be a non-empty string")
        if not config.worker_ids or any(not isinstance(w, str) or not w for w in config.worker_ids):
            raise HarnessError("worker_ids must contain one or more non-empty strings")
        if len(set(config.worker_ids)) != len(config.worker_ids):
            raise HarnessError("worker_ids must be unique")
        self._config = deepcopy(config)
        self._next_event_index = 0
        self._next_artifact_number = 0
        self._next_model_segment_number = 0
        self._events: list[Event] = []
        self._artifacts: dict[str, _ArtifactState] = {}
        self._workers: dict[str, _WorkerState] = {}
        self._submission: FinalSubmission | None = None
        self._allowed_verification_claims: tuple[str, ...] = ()
        self._started_at = self._clock()
        self._ended_at: float | None = None
        self._events_path = self.run_dir / "events.jsonl"
        self._events_path.touch(exist_ok=True)
        self._write_config()
        for worker_id in self._config.worker_ids:
            self._create_worker(worker_id)

    @property
    def config(self) -> RunConfig:
        with self._lock:
            return deepcopy(self._config)

    @property
    def started_at(self) -> float:
        return self._started_at

    @property
    def ended_at(self) -> float | None:
        return self._ended_at

    @property
    def submission(self) -> FinalSubmission | None:
        with self._lock:
            return deepcopy(self._submission)

    @property
    def events(self) -> tuple[Event, ...]:
        with self._lock:
            return deepcopy(tuple(self._events))

    @property
    def event_count(self) -> int:
        """Number of recorded events; the next event gets this index."""

        with self._lock:
            return self._next_event_index

    @property
    def artifacts(self) -> tuple[Artifact, ...]:
        with self._lock:
            return tuple(state.freeze() for state in self._artifacts.values())

    def get_artifact(self, artifact_id: str) -> Artifact:
        with self._lock:
            try:
                return self._artifacts[artifact_id].freeze()
            except KeyError as exc:
                raise ParentArtifactError(f"artifact does not exist: {artifact_id}") from exc

    def finalized_artifacts(self) -> tuple[Artifact, ...]:
        return tuple(a for a in self.artifacts if a.finalized)

    @staticmethod
    def _artifact_summary(artifact: Artifact) -> dict[str, Any]:
        return {
            "artifact_id": artifact.artifact_id,
            "worker_id": artifact.worker_id,
            "caption": artifact.caption,
            "intent": artifact.intent,
            "research_scope": artifact.research_scope,
            "outcome": artifact.outcome.value if artifact.outcome else None,
            "verification_claim": artifact.verification_claim,
            "object_path": artifact.object_path,
            "object_sha256": artifact.object_sha256,
        }

    def finalized_artifact_summaries(self) -> tuple[dict[str, Any], ...]:
        return tuple(
            self._artifact_summary(a)
            for a in self.finalized_artifacts()
            if a.kind == ArtifactKind.NORMAL
        )

    def artifact_status(self, worker_id: str, *, recent_limit: int = 8) -> dict[str, Any]:
        """Return public lifecycle state without hidden verification results."""

        if isinstance(recent_limit, bool) or not isinstance(recent_limit, int) or recent_limit < 0:
            raise HarnessError("recent_limit must be a nonnegative integer")
        with self._lock:
            worker = self._require_worker(worker_id)
            active = self._artifacts[worker.active_artifact_id].freeze()
            active_summary = (
                self._artifact_summary(active)
                if active.kind == ArtifactKind.NORMAL and not active.finalized
                else None
            )
            finalized = sorted(
                (
                    state.freeze()
                    for state in self._artifacts.values()
                    if state.kind == ArtifactKind.NORMAL and state.outcome is not None
                ),
                key=lambda artifact: artifact.finalization_event_index or -1,
                reverse=True,
            )
            return {
                "active_artifact": active_summary,
                "recent_finalized": [self._artifact_summary(a) for a in finalized[:recent_limit]],
            }

    def now(self) -> float:
        return self._clock()

    def set_allowed_verification_claims(self, claims: tuple[str, ...] | list[str]) -> None:
        """Restrict artifact claims to the active task's explicit checkpoint schema."""

        with self._lock:
            self._require_running()
            normalized = tuple(claims)
            if (
                len(normalized) != len(set(normalized))
                or any(not isinstance(claim, str) or not claim for claim in normalized)
            ):
                raise HarnessError("allowed verification claims must be unique non-empty strings")
            self._allowed_verification_claims = normalized

    def _require_running(self) -> None:
        if self._ended_at is not None:
            raise HarnessError("run has already terminated")

    def _new_event_index(self) -> int:
        idx = self._next_event_index
        self._next_event_index += 1
        return idx

    def _new_artifact_id(self, worker_id: str, kind: ArtifactKind) -> str:
        self._next_artifact_number += 1
        suffix = "unattributed" if kind == ArtifactKind.UNATTRIBUTED else "artifact"
        return f"{worker_id}:{suffix}:{self._next_artifact_number}"

    def _append_event(self, event: Event) -> None:
        self._events.append(event)
        record = {
            "schema_version": SCHEMA_VERSION,
            "event_type": event.event_type,
            "event": to_jsonable(event),
        }
        with self._events_path.open("a", encoding="utf-8") as fh:
            fh.write(deterministic_json(record) + "\n")

    def _create_worker(self, worker_id: str) -> _WorkerState:
        with self._lock:
            if worker_id in self._workers:
                return self._workers[worker_id]
            now = self._clock()
            event_index = self._new_event_index()
            artifact_id = self._new_artifact_id(worker_id, ArtifactKind.UNATTRIBUTED)
            state = _ArtifactState(
                artifact_id=artifact_id,
                worker_id=worker_id,
                kind=ArtifactKind.UNATTRIBUTED,
                parents=(),
                intent="Harness-created unattributed work",
                creation_event_index=event_index,
            )
            self._artifacts[artifact_id] = state
            worker = _WorkerState(worker_id, artifact_id, artifact_id, None)
            self._workers[worker_id] = worker
            self._append_event(
                ArtifactLifecycleEvent(
                    event_index=event_index,
                    worker_id=worker_id,
                    artifact_id=artifact_id,
                    action="create_unattributed",
                    time=now,
                )
            )
            return worker

    def _require_worker(self, worker_id: str) -> _WorkerState:
        try:
            return self._workers[worker_id]
        except KeyError as exc:
            raise HarnessError(f"unknown worker_id: {worker_id}") from exc

    def active_artifact_id(self, worker_id: str) -> str:
        """Snapshot the artifact that owns work at a model-call boundary."""

        with self._lock:
            return self._require_worker(worker_id).active_artifact_id

    def _event_artifact(self, worker: _WorkerState, artifact_id: str | None) -> _ArtifactState:
        selected = worker.active_artifact_id if artifact_id is None else artifact_id
        try:
            artifact = self._artifacts[selected]
        except KeyError as exc:
            raise HarnessError(f"unknown event artifact {selected!r}") from exc
        if artifact.worker_id != worker.worker_id:
            raise HarnessError("event artifact must belong to the recorded worker")
        return artifact

    def _start_normal_interval(self, worker: _WorkerState, artifact_id: str, now: float) -> None:
        worker.active_artifact_id = artifact_id
        worker.active_since = now

    def _close_normal_interval(self, worker: _WorkerState, now: float) -> None:
        if worker.active_since is None:
            return
        elapsed = max(0.0, now - worker.active_since)
        self._artifacts[worker.active_artifact_id].usage.worker_time += elapsed
        worker.active_since = None

    def _validate_parents(
        self, parents: Sequence[str], *, pending_finalization: str | None = None
    ) -> tuple[str, ...]:
        parent_tuple = tuple(parents)
        if len(set(parent_tuple)) != len(parent_tuple):
            raise ParentArtifactError("parent list contains duplicates")
        for parent_id in parent_tuple:
            parent = self._artifacts.get(parent_id)
            if parent is None:
                raise ParentArtifactError(f"parent artifact does not exist: {parent_id}")
            if parent.kind == ArtifactKind.UNATTRIBUTED:
                raise ParentArtifactError("unattributed artifacts cannot be declared as parents")
            if parent.outcome is None and parent_id != pending_finalization:
                raise ParentArtifactError(f"parent artifact is not finalized: {parent_id}")
        return parent_tuple

    @staticmethod
    def _validate_intent(intent: str) -> str:
        if not isinstance(intent, str) or not intent.strip():
            raise ArtifactStateError("artifact intent must be a non-empty string")
        return intent.strip()

    @staticmethod
    def _validate_caption(caption: Any) -> str | None:
        if caption is not None and not isinstance(caption, str):
            raise ArtifactStateError("artifact caption must be a string or None")
        return caption

    def _validate_finalization(
        self,
        outcome: ArtifactOutcome | str,
        *,
        object: Mapping[str, Any] | None,
        object_path: str | None,
        caption: str | None,
        verification_claim: str | None,
    ) -> tuple[ArtifactOutcome, Mapping[str, Any] | None, str | None, str | None, str | None]:
        try:
            normalized_outcome = outcome if isinstance(outcome, ArtifactOutcome) else ArtifactOutcome(outcome)
        except ValueError as exc:
            raise ArtifactStateError(f"invalid artifact outcome: {outcome!r}") from exc
        normalized_object = canonicalize_object(object) if object is not None else None
        if object_path is not None:
            if not isinstance(object_path, str) or not object_path.strip():
                raise ArtifactStateError("object_path must be a non-empty workspace-relative string or None")
            candidate = Path(object_path)
            if candidate.is_absolute() or any(part in {"", ".", ".."} for part in candidate.parts):
                raise ArtifactStateError("object_path must be a normalized workspace-relative path")
            object_path = candidate.as_posix()
            if normalized_object is None:
                raise ArtifactStateError("object_path requires a snapshotted mathematical object")
        caption = self._validate_caption(caption)
        if normalized_outcome == ArtifactOutcome.ABANDONED and normalized_object is not None:
            raise ArtifactStateError("abandoned artifacts cannot retain a primary mathematical object")
        try:
            normalized_claim = validate_verification_claim(verification_claim, self._allowed_verification_claims)
        except ValueError as exc:
            raise ArtifactStateError(str(exc)) from exc
        if normalized_claim is not None:
            if normalized_outcome != ArtifactOutcome.RESULT:
                raise ArtifactStateError("only result artifacts may make a verification claim")
            if normalized_object is None:
                raise ArtifactStateError("a verification claim requires a primary mathematical object")
        digest = object_hash(normalized_object) if normalized_object is not None else None
        return normalized_outcome, normalized_object, object_path, digest, normalized_claim

    def _begin_validated(
        self, worker: _WorkerState, intent: str, parents: tuple[str, ...], now: float, research_scope=None
    ) -> str:
        event_index = self._new_event_index()
        artifact_id = self._new_artifact_id(worker.worker_id, ArtifactKind.NORMAL)
        state = _ArtifactState(
            artifact_id=artifact_id,
            worker_id=worker.worker_id,
            kind=ArtifactKind.NORMAL,
            parents=parents,
            intent=intent,
            creation_event_index=event_index,
            research_scope=research_scope,
        )
        self._artifacts[artifact_id] = state
        self._start_normal_interval(worker, artifact_id, now)
        self._append_event(
            ArtifactLifecycleEvent(
                event_index=event_index,
                worker_id=worker.worker_id,
                artifact_id=artifact_id,
                action="begin",
                time=now,
                details={"intent": state.intent, "parents": list(parents), "research_scope": research_scope},
            )
        )
        return artifact_id

    def begin_artifact(self, worker_id: str, intent: str, parents: Sequence[str] = (), *, research_scope=None) -> str:
        with self._lock:
            if self._ended_at is not None:
                raise ArtifactStateError("run has already terminated")
            worker = self._require_worker(worker_id)
            current = self._artifacts[worker.active_artifact_id]
            if current.kind == ArtifactKind.NORMAL and current.outcome is None:
                raise ArtifactStateError("worker already has an active artifact")
            normalized_intent = self._validate_intent(intent)
            parent_tuple = self._validate_parents(parents)
            from .stage_allocation import validate_scope
            scope = validate_scope(research_scope)
            return self._begin_validated(worker, normalized_intent, parent_tuple, self._clock(), scope)

    def update_artifact(
        self,
        worker_id: str,
        *,
        intent: str | None = None,
        parents: Sequence[str] | None = None,
        caption: Any = _UNSET,
    ) -> Artifact:
        """Update the active artifact's public metadata before finalization.

        Updates replace, rather than merge, the supplied fields. ``None`` for
        ``parents`` means "leave parents unchanged"; an empty sequence clears
        the dependency list. ``caption=None`` explicitly clears the caption.
        All validation happens before mutation or event emission.
        """

        if intent is None and parents is None and caption is _UNSET:
            raise ArtifactStateError("update_artifact requires at least one field")
        with self._lock:
            self._require_running()
            worker = self._require_worker(worker_id)
            state = self._artifacts[worker.active_artifact_id]
            if state.kind != ArtifactKind.NORMAL or state.outcome is not None:
                raise ArtifactStateError("worker has no active normal artifact")
            normalized_intent = state.intent if intent is None else self._validate_intent(intent)
            normalized_parents = (
                state.parents if parents is None else self._validate_parents(parents)
            )
            normalized_caption = (
                state.caption if caption is _UNSET else self._validate_caption(caption)
            )
            before = {
                "intent": state.intent,
                "parents": list(state.parents),
                "caption": state.caption,
            }
            state.intent = normalized_intent
            state.parents = normalized_parents
            state.caption = normalized_caption
            event_index = self._new_event_index()
            self._append_event(
                ArtifactLifecycleEvent(
                    event_index=event_index,
                    worker_id=worker_id,
                    artifact_id=state.artifact_id,
                    action="update",
                    time=self._clock(),
                    details={
                        "before": before,
                        "after": {
                            "intent": state.intent,
                            "parents": list(state.parents),
                            "caption": state.caption,
                        },
                    },
                )
            )
            return state.freeze()

    def _finalize_validated(
        self,
        worker: _WorkerState,
        state: _ArtifactState,
        outcome: ArtifactOutcome,
        *,
        object: Mapping[str, Any] | None,
        object_path: str | None,
        object_sha256: str | None,
        caption: str | None,
        verification_claim: str | None,
        now: float,
        activate_unattributed: bool,
    ) -> Artifact:
        event_index = self._new_event_index()
        self._close_normal_interval(worker, now)
        state.outcome = outcome
        state.object = deepcopy(object)
        state.object_path = object_path
        state.object_sha256 = object_sha256
        state.caption = caption
        state.verification_claim = verification_claim
        state.finalization_event_index = event_index
        if activate_unattributed:
            worker.active_artifact_id = worker.unattributed_artifact_id
            worker.active_since = None
        self._append_event(
            ArtifactLifecycleEvent(
                event_index=event_index,
                worker_id=worker.worker_id,
                artifact_id=state.artifact_id,
                action="finalize",
                time=now,
                details={
                    "outcome": outcome.value,
                    "caption": caption,
                    "verification_claim": verification_claim,
                    "object_path": object_path,
                    "object_sha256": object_sha256,
                },
            )
        )
        return state.freeze()

    def finalize_artifact(
        self,
        worker_id: str,
        outcome: ArtifactOutcome | str,
        *,
        object: Mapping[str, Any] | None = None,
        object_path: str | None = None,
        caption: str | None = None,
        verification_claim: str | None = None,
    ) -> Artifact:
        with self._lock:
            if self._ended_at is not None:
                raise ArtifactStateError("run has already terminated")
            worker = self._require_worker(worker_id)
            state = self._artifacts[worker.active_artifact_id]
            if state.kind != ArtifactKind.NORMAL:
                raise ArtifactStateError("worker has no active normal artifact")
            if state.outcome is not None:
                raise ArtifactStateError("artifact is already finalized")
            normalized = self._validate_finalization(
                outcome, object=object, object_path=object_path, caption=caption, verification_claim=verification_claim
            )
            normalized_outcome, normalized_object, normalized_path, digest, normalized_claim = normalized
            return self._finalize_validated(
                worker,
                state,
                normalized_outcome,
                object=normalized_object,
                object_path=normalized_path,
                object_sha256=digest,
                caption=caption,
                verification_claim=normalized_claim,
                now=self._clock(),
                activate_unattributed=True,
            )

    def transition_artifact(
        self,
        worker_id: str,
        outcome: ArtifactOutcome | str,
        *,
        next_intent: str,
        research_scope=None,
        parents: Sequence[str] = (),
        object: Mapping[str, Any] | None = None,
        object_path: str | None = None,
        caption: str | None = None,
        verification_claim: str | None = None,
    ) -> tuple[Artifact, str]:
        """Atomically finalize the current direction and open its successor.

        All validation happens before either lifecycle mutation. The two ordinary
        lifecycle events are then emitted in finalize/begin order while the
        harness lock is held, so no intervening unattributed region is created.
        """

        with self._lock:
            if self._ended_at is not None:
                raise ArtifactStateError("run has already terminated")
            worker = self._require_worker(worker_id)
            state = self._artifacts[worker.active_artifact_id]
            if state.kind != ArtifactKind.NORMAL or state.outcome is not None:
                raise ArtifactStateError("worker has no active normal artifact")
            from .stage_allocation import validate_scope
            scope = validate_scope(research_scope)
            normalized_intent = self._validate_intent(next_intent)
            normalized = self._validate_finalization(
                outcome, object=object, object_path=object_path, caption=caption, verification_claim=verification_claim
            )
            normalized_outcome, normalized_object, normalized_path, digest, normalized_claim = normalized
            parent_tuple = self._validate_parents(parents, pending_finalization=state.artifact_id)
            now = self._clock()
            finalized = self._finalize_validated(
                worker,
                state,
                normalized_outcome,
                object=normalized_object,
                object_path=normalized_path,
                object_sha256=digest,
                caption=caption,
                verification_claim=normalized_claim,
                now=now,
                activate_unattributed=False,
            )
            next_id = self._begin_validated(worker, normalized_intent, parent_tuple, now, scope)
            return finalized, next_id

    def begin_model_segment(
        self,
        worker_id: str,
        *,
        thread_id: str | None = None,
        turn_id: str | None = None,
        artifact_id: str | None = None,
        start_time: float | None = None,
    ) -> dict[str, Any]:
        """Snapshot prospective ownership for one model-generation segment.

        Beginning a segment does not itself consume a global event index.  The
        cursor is captured so the persisted segment records where generation
        began relative to events emitted by other workers.
        """

        with self._lock:
            self._require_running()
            worker = self._require_worker(worker_id)
            artifact = self._event_artifact(worker, artifact_id)
            self._next_model_segment_number += 1
            return {
                "segment_id": f"{worker_id}:model-segment:{self._next_model_segment_number}",
                "worker_id": worker_id,
                "artifact_id": artifact.artifact_id,
                "thread_id": thread_id,
                "turn_id": turn_id,
                "start_event_index": self._next_event_index,
                "start_time": self._clock() if start_time is None else start_time,
            }

    def record_model_segment(
        self,
        segment: Mapping[str, Any],
        *,
        request: Any = None,
        response: Any = None,
        input_tokens: int,
        cached_input_tokens: int | None = None,
        uncached_input_tokens: int | None = None,
        output_tokens: int,
        end_time: float | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> ModelSegment:
        """Finalize and persist a prospectively owned model segment."""

        with self._lock:
            self._require_running()
            worker_id = segment.get("worker_id")
            artifact_id = segment.get("artifact_id")
            segment_id = segment.get("segment_id")
            if not isinstance(worker_id, str) or not isinstance(artifact_id, str) or not isinstance(segment_id, str):
                raise HarnessError("invalid model-segment handle")
            worker = self._require_worker(worker_id)
            if input_tokens < 0 or output_tokens < 0:
                raise HarnessError("token counts must be nonnegative")
            if cached_input_tokens is not None and cached_input_tokens < 0:
                raise HarnessError("cached input token count must be nonnegative")
            if uncached_input_tokens is None:
                uncached_input_tokens = max(0, input_tokens - (cached_input_tokens or 0))
            if uncached_input_tokens < 0:
                raise HarnessError("uncached input token count must be nonnegative")
            start_time = segment.get("start_time")
            if not isinstance(start_time, (int, float)) or isinstance(start_time, bool):
                raise HarnessError("invalid model-segment start time")
            finished_at = self._clock() if end_time is None else end_time
            if finished_at < start_time:
                raise HarnessError("model end_time precedes start_time")
            start_event_index = segment.get("start_event_index")
            if isinstance(start_event_index, bool) or not isinstance(start_event_index, int) or start_event_index < 0:
                raise HarnessError("invalid model-segment start event index")
            idx = self._new_event_index()
            artifact = self._event_artifact(worker, artifact_id)
            usage = artifact.usage
            usage.input_tokens += input_tokens
            usage.cached_input_tokens += cached_input_tokens or 0
            usage.uncached_input_tokens += uncached_input_tokens
            usage.output_tokens += output_tokens
            model_duration = finished_at - start_time
            usage.model_wall_time += model_duration
            if artifact.kind == ArtifactKind.UNATTRIBUTED:
                usage.worker_time += model_duration
            event = ModelSegment(
                event_index=idx,
                segment_id=segment_id,
                worker_id=worker_id,
                artifact_id=artifact.artifact_id,
                thread_id=segment.get("thread_id") if isinstance(segment.get("thread_id"), str) else None,
                turn_id=segment.get("turn_id") if isinstance(segment.get("turn_id"), str) else None,
                start_event_index=start_event_index,
                end_event_index=idx,
                request=deepcopy(request),
                response=deepcopy(response),
                input_tokens=input_tokens,
                cached_input_tokens=cached_input_tokens,
                uncached_input_tokens=uncached_input_tokens,
                output_tokens=output_tokens,
                start_time=float(start_time),
                end_time=finished_at,
                metadata=deepcopy(dict(metadata or {})),
            )
            self._append_event(event)
            return event

    def record_single_call_model_segment(
        self,
        worker_id: str,
        *,
        request: Any,
        response: Any,
        input_tokens: int,
        cached_input_tokens: int | None = None,
        uncached_input_tokens: int | None = None,
        output_tokens: int,
        start_time: float,
        end_time: float,
        metadata: Mapping[str, Any] | None = None,
        artifact_id: str | None = None,
    ) -> ModelSegment:
        """Record a single-call backend as one model segment.

        Native Codex uses ``begin_model_segment``/``record_model_segment`` at
        streamed tool boundaries.  This helper keeps simple one-call backends
        on the same persisted segment model.
        """

        segment = self.begin_model_segment(
            worker_id, artifact_id=artifact_id, start_time=start_time
        )
        return self.record_model_segment(
            segment,
            request=request,
            response=response,
            input_tokens=input_tokens,
            cached_input_tokens=cached_input_tokens,
            uncached_input_tokens=uncached_input_tokens,
            output_tokens=output_tokens,
            end_time=end_time,
            metadata=metadata,
        )

    def record_tool_event(
        self,
        worker_id: str,
        *,
        executable: str | None,
        arguments: Sequence[str] = (),
        exit_status: int | None,
        stdout: str,
        stderr: str,
        wall_duration: float,
        cpu_time: float,
        start_time: float,
        end_time: float,
        termination: ToolTermination,
        details: Mapping[str, Any] | None = None,
        artifact_id: str | None = None,
    ) -> ToolEvent:
        with self._lock:
            self._require_running()
            worker = self._require_worker(worker_id)
            if wall_duration < 0 or cpu_time < 0 or end_time < start_time:
                raise HarnessError("tool timings must be nonnegative and ordered")
            idx = self._new_event_index()
            artifact = self._event_artifact(worker, artifact_id)
            usage = artifact.usage
            usage.cpu_time += cpu_time
            usage.tool_wall_time += wall_duration
            if artifact.kind == ArtifactKind.UNATTRIBUTED:
                usage.worker_time += wall_duration
            event = ToolEvent(
                event_index=idx,
                worker_id=worker_id,
                artifact_id=artifact.artifact_id,
                executable=executable,
                arguments=tuple(arguments),
                exit_status=exit_status,
                stdout=stdout,
                stderr=stderr,
                wall_duration=wall_duration,
                cpu_time=cpu_time,
                start_time=start_time,
                end_time=end_time,
                termination=termination,
                details=deepcopy(details) if details is not None else {},
            )
            self._append_event(event)
            return event

    def submit(
        self,
        worker_id: str,
        value: Any,
        *,
        source_path: str | None = None,
        sha256: str | None = None,
    ) -> FinalSubmission:
        with self._lock:
            self._require_running()
            if self._submission is not None:
                raise SubmissionError("final submission already exists")
            worker = self._require_worker(worker_id)
            if source_path is not None and (not isinstance(source_path, str) or not source_path):
                raise SubmissionError("submission source_path must be a non-empty string or None")
            if sha256 is not None and (
                not isinstance(sha256, str) or len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256)
            ):
                raise SubmissionError("submission sha256 must be a lowercase SHA-256 hex digest or None")
            now = self._clock()
            idx = self._new_event_index()
            self._submission = FinalSubmission(
                value=deepcopy(value),
                source_path=source_path,
                sha256=sha256,
                submitted_event_index=idx,
                worker_id=worker_id,
            )
            self._append_event(
                ArtifactLifecycleEvent(
                    event_index=idx,
                    worker_id=worker_id,
                    artifact_id=worker.active_artifact_id,
                    action="submit",
                    time=now,
                    details={"source_path": source_path, "sha256": sha256},
                )
            )
            return self._submission

    def terminate(self) -> None:
        with self._lock:
            if self._ended_at is not None:
                return
            # Finalize open normal artifacts in deterministic worker-id order.
            for worker_id in sorted(self._workers):
                worker = self._workers[worker_id]
                active = self._artifacts[worker.active_artifact_id]
                if active.kind == ArtifactKind.NORMAL and active.outcome is None:
                    self.finalize_artifact(worker_id, ArtifactOutcome.ABANDONED, caption="Auto-abandoned at run termination")
            now = self._clock()
            self._ended_at = now
            # Re-materialize the harness-owned record from in-memory state. This
            # makes the final run record authoritative even if an unisolated tool
            # process attempted to edit sibling files during execution.
            self._write_config()
            self.persist_events()
            self.persist_artifacts()
            self.persist_submission()
            self.persist_recovery_record()

    def persist_recovery_record(self) -> None:
        """Atomically save one consistent native record before verification.

        This is private evaluator state, never mounted into the agent workspace.
        An interrupted write leaves the previous complete snapshot recoverable.
        """
        with self._lock:
            self._atomic_write_json(self.run_dir / "recovery-record.json", {
                "schema_version": SCHEMA_VERSION,
                "config": to_jsonable(self._config),
                "started_at": self._started_at,
                "ended_at": self._ended_at,
                "snapshot_at": self._clock(),
                "artifacts": to_jsonable(self.artifacts),
                "submission": to_jsonable(self._submission),
                "events": [{"event_type": e.event_type, "event": to_jsonable(e)}
                           for e in self._events],
            })

    def persist_events(self) -> None:
        lines = []
        for event in self._events:
            record = {
                "schema_version": SCHEMA_VERSION,
                "event_type": event.event_type,
                "event": to_jsonable(event),
            }
            lines.append(deterministic_json(record))
        text = "\n".join(lines) + ("\n" if lines else "")
        tmp = self._events_path.with_suffix(self._events_path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self._events_path)

    def persist_artifacts(self) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "artifacts": [to_jsonable(a) for a in self.artifacts],
        }
        self._atomic_write_json(self.run_dir / "artifacts.json", payload)

    def persist_submission(self) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "submission": to_jsonable(self._submission) if self._submission is not None else None,
        }
        self._atomic_write_json(self.run_dir / "submission.json", payload)

    def persist_evaluation(self, evaluation: Any) -> None:
        payload = {"schema_version": SCHEMA_VERSION, "evaluation": to_jsonable(evaluation)}
        self._atomic_write_json(self.run_dir / "evaluation.json", payload)
        from .metric_report import export_metrics
        export_metrics(self.run_dir)

    def persist_live_evaluation(
        self,
        evaluation: Any,
        *,
        status: str = "running",
        error: str | None = None,
    ) -> None:
        """Atomically publish a trusted, agent-invisible score snapshot.

        ``live-evaluation.json`` is evaluator output in the run directory, not
        part of the isolated agent workspace.  It is therefore safe to include
        hidden-verifier outcomes while a run is active.
        """

        payload = {
            "schema_version": SCHEMA_VERSION,
            "status": status,
            "updated_at": self._clock(),
            "evaluation": to_jsonable(evaluation) if evaluation is not None else None,
            "error": error,
        }
        self._atomic_write_json(self.run_dir / "live-evaluation.json", payload)

    def update_metadata(self, values: Mapping[str, Any]) -> None:
        """Persist harness-owned runtime facts discovered during setup."""
        with self._lock:
            self._config = RunConfig(
                run_id=self._config.run_id,
                task_id=self._config.task_id,
                worker_ids=self._config.worker_ids,
                metadata={**self._config.metadata, **deepcopy(dict(values))},
            )
            self._write_config()

    def _write_config(self) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "config": to_jsonable(self._config),
            "started_at": self._started_at,
            "ended_at": self._ended_at,
        }
        self._atomic_write_json(self.run_dir / "config.json", payload)

    @staticmethod
    def _atomic_write_json(path: Path, payload: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(deterministic_json(payload) + "\n", encoding="utf-8")
        tmp.replace(path)
