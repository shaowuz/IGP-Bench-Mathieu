"""Score an uploaded artifact graph without running an agent.

The graph is replayed through a real :class:`~igpbench.harness.Harness` so
the persisted run (``config.json``, ``artifacts.json``, ``events.jsonl``,
``submission.json``, ``evaluation.json``) has exactly the shape of a live
run and :func:`~igpbench.evaluation.evaluate_run` is applied unchanged.
Resource usage declared per artifact becomes one synthetic model segment
and one synthetic tool event attributed to that artifact, so the allocation
metrics (U_*, D_*) are computed from the declared numbers.

Graph schema (``schema_version`` 1)::

    {
      "schema_version": 1,
      "run_id": "optional-run-id",
      "workers": ["worker-0"],                      # optional
      "artifacts": [
        {
          "id": "a1",                               # unique, any string
          "worker": "worker-0",                     # optional
          "parents": ["a0"],                        # ids of earlier artifacts
          "intent": "what this artifact pursued",
          "outcome": "result" | "negative" | "abandoned",
          "claim": "generating_tuple" | null,       # a checkpoint claim of the task
          "object": { tagged exact object } | null,
          "caption": "optional text",
          "research_scope": {"stage": "preliminary"} | {"stage": "research", "routes": [...]} | null,  # optional
          "usage": {                                # optional, all default 0
            "input_tokens": 0, "output_tokens": 0,
            "model_wall_time": 0.0,
            "cpu_time": 0.0, "tool_wall_time": 0.0
          }
        }
      ],
      "submission": {"artifact": "a7"} | {"object": {...}} | null
    }

Artifacts are replayed in list order, which must be a topological order of
the parent relation.  A submission naming an artifact submits that
artifact's object from inside it; a bare object opens one extra artifact.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from .evaluation import evaluate_run
from .harness import Harness
from .models import (
    ArtifactOutcome,
    BenchmarkTask,
    EvaluationResult,
    RunConfig,
    ToolTermination,
)
from .stage_allocation import validate_scope

SCHEMA_VERSION = 1
_OUTCOMES = {item.value: item for item in ArtifactOutcome}
_USAGE_KEYS = ("input_tokens", "output_tokens", "model_wall_time", "cpu_time", "tool_wall_time")


class ArtifactGraphError(ValueError):
    """The uploaded graph is malformed or inconsistent with the task."""


class _Clock:
    """Deterministic clock so worker_time equals the declared wall times."""

    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += max(0.0, float(seconds))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ArtifactGraphError(message)


def load_graph(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as fh:
        graph = json.load(fh)
    validate_graph(graph)
    return graph


def validate_graph(graph: Any, *, allowed_claims: tuple[str, ...] | None = None) -> None:
    _require(isinstance(graph, Mapping), "graph must be a JSON object")
    _require(graph.get("schema_version") == SCHEMA_VERSION, f"graph schema_version must be {SCHEMA_VERSION}")
    artifacts = graph.get("artifacts")
    _require(isinstance(artifacts, list) and artifacts, "graph.artifacts must be a non-empty list")
    workers = graph.get("workers", ["worker-0"])
    _require(isinstance(workers, list) and workers and all(isinstance(w, str) and w for w in workers), "graph.workers must be a list of non-empty strings")
    seen: set[str] = set()
    for position, item in enumerate(artifacts):
        where = f"artifacts[{position}]"
        _require(isinstance(item, Mapping), f"{where} must be an object")
        artifact_id = item.get("id")
        _require(isinstance(artifact_id, str) and artifact_id, f"{where}.id must be a non-empty string")
        _require(artifact_id not in seen, f"{where}.id {artifact_id!r} is duplicated")
        parents = item.get("parents", [])
        _require(isinstance(parents, list) and all(isinstance(p, str) for p in parents), f"{where}.parents must be a list of ids")
        for parent in parents:
            _require(parent in seen, f"{where}.parents names {parent!r}, which is not an earlier artifact")
        _require(isinstance(item.get("intent"), str) and item["intent"].strip(), f"{where}.intent must be a non-empty string")
        _require(item.get("outcome", "result") in _OUTCOMES, f"{where}.outcome must be one of {sorted(_OUTCOMES)}")
        worker = item.get("worker", workers[0])
        _require(worker in workers, f"{where}.worker {worker!r} is not in graph.workers")
        claim = item.get("claim")
        if claim is not None:
            _require(isinstance(claim, str) and claim, f"{where}.claim must be a string or null")
            if allowed_claims is not None:
                _require(claim in allowed_claims, f"{where}.claim {claim!r} is not a checkpoint of this task; choose one of {list(allowed_claims)}")
            _require(isinstance(item.get("object"), Mapping), f"{where} claims {claim!r} but has no tagged object")
        if item.get("object") is not None:
            _require(isinstance(item["object"], Mapping) and "type" in item["object"], f"{where}.object must be a tagged object")
        if item.get("research_scope") is not None:
            try:
                validate_scope(item["research_scope"])
            except ValueError as exc:
                raise ArtifactGraphError(f"{where}.research_scope: {exc}") from exc
        usage = item.get("usage", {})
        _require(isinstance(usage, Mapping), f"{where}.usage must be an object")
        for key, value in usage.items():
            _require(key in _USAGE_KEYS, f"{where}.usage has unknown key {key!r}; allowed: {list(_USAGE_KEYS)}")
            _require(isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0, f"{where}.usage.{key} must be a nonnegative number")
        seen.add(artifact_id)
    submission = graph.get("submission")
    if submission is not None:
        _require(isinstance(submission, Mapping), "graph.submission must be an object or null")
        _require(("artifact" in submission) != ("object" in submission), "graph.submission needs exactly one of artifact or object")
        if "artifact" in submission:
            _require(submission["artifact"] in seen, "graph.submission.artifact must name an artifact of the graph")
            target = next(a for a in artifacts if a["id"] == submission["artifact"])
            _require(isinstance(target.get("object"), Mapping), "the submitted artifact must carry a tagged object")
        else:
            _require(isinstance(submission["object"], Mapping) and "type" in submission["object"], "graph.submission.object must be a tagged object")


def load_usage(path: str | Path) -> dict[str, Any]:
    """Load a usage sidecar (``igpbench package-to-graph`` writes one)."""

    with Path(path).open(encoding="utf-8") as fh:
        usage = json.load(fh)
    validate_usage(usage)
    return usage


def validate_usage(usage: Any, *, artifact_ids: set[str] | None = None) -> None:
    _require(isinstance(usage, Mapping), "usage file must be a JSON object")
    _require(usage.get("schema_version") == SCHEMA_VERSION, f"usage schema_version must be {SCHEMA_VERSION}")
    table = usage.get("usage")
    _require(isinstance(table, Mapping), "usage.usage must be an object keyed by artifact id")
    for artifact_id, fields in table.items():
        _require(isinstance(fields, Mapping), f"usage for {artifact_id!r} must be an object")
        for key, value in fields.items():
            _require(key in _USAGE_KEYS, f"usage for {artifact_id!r} has unknown key {key!r}; allowed: {list(_USAGE_KEYS)}")
            _require(isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0, f"usage.{artifact_id}.{key} must be a nonnegative number")
        if artifact_ids is not None:
            _require(artifact_id in artifact_ids, f"usage names artifact {artifact_id!r}, which is not in the graph")


def _record_usage(harness: Harness, clock: _Clock, worker: str, usage: Mapping[str, Any]) -> None:
    input_tokens = int(usage.get("input_tokens", 0))
    output_tokens = int(usage.get("output_tokens", 0))
    model_wall = float(usage.get("model_wall_time", 0.0))
    cpu_time = float(usage.get("cpu_time", 0.0))
    tool_wall = float(usage.get("tool_wall_time", 0.0))
    if input_tokens or output_tokens or model_wall:
        start = clock()
        clock.advance(model_wall)
        harness.record_single_call_model_segment(
            worker,
            request={"offline": True},
            response=None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            start_time=start,
            end_time=clock(),
            metadata={"source": "offline-graph"},
        )
    if cpu_time or tool_wall:
        start = clock()
        clock.advance(tool_wall)
        harness.record_tool_event(
            worker,
            executable="offline-graph",
            exit_status=0,
            stdout="",
            stderr="",
            wall_duration=tool_wall,
            cpu_time=cpu_time,
            start_time=start,
            end_time=clock(),
            termination=ToolTermination.SUCCESS,
            details={"source": "offline-graph"},
        )


def replay_graph(
    graph: Mapping[str, Any],
    task: BenchmarkTask,
    run_dir: str | Path,
    *,
    run_id: str,
    usage: Mapping[str, Any] | None = None,
) -> Harness:
    """Replay a validated graph into a fresh harness under ``run_dir``.

    ``usage`` is an optional sidecar table; its per-artifact fields replace
    the same fields declared inside the graph.
    """

    claims = tuple(checkpoint.claim for checkpoint in task.evaluation_spec.checkpoints)
    validate_graph(graph, allowed_claims=claims)
    sidecar: Mapping[str, Any] = {}
    if usage is not None:
        validate_usage(usage, artifact_ids={item["id"] for item in graph["artifacts"]})
        sidecar = usage["usage"]
    workers = tuple(graph.get("workers", ["worker-0"]))
    clock = _Clock()
    config = RunConfig(
        run_id=run_id,
        task_id=task.task_id,
        worker_ids=workers,
        metadata={"task": dict(task.metadata), "agent": {"adapter_id": "offline-graph", "source": "igpbench score"}},
    )
    harness = Harness(run_dir, config, clock=clock)
    harness.set_allowed_verification_claims(claims)
    ids: dict[str, str] = {}
    submission = graph.get("submission")
    submitted_from = submission.get("artifact") if isinstance(submission, Mapping) else None
    for item in graph["artifacts"]:
        worker = item.get("worker", workers[0])
        parents = tuple(ids[p] for p in item.get("parents", []))
        clock.advance(1.0)
        harness_id = harness.begin_artifact(worker, item["intent"], parents=parents, research_scope=item.get("research_scope"))
        ids[item["id"]] = harness_id
        _record_usage(harness, clock, worker, {**item.get("usage", {}), **sidecar.get(item["id"], {})})
        harness.finalize_artifact(
            worker,
            _OUTCOMES[item.get("outcome", "result")],
            object=item.get("object"),
            caption=item.get("caption"),
            verification_claim=item.get("claim"),
        )
        if submitted_from == item["id"]:
            # The protocol submits with no normal artifact open, right after
            # the artifact holding the final object was finalized.
            clock.advance(1.0)
            harness.submit(worker, item["object"])
    if isinstance(submission, Mapping) and "object" in submission:
        worker = workers[0]
        clock.advance(1.0)
        harness.begin_artifact(worker, "Final submission (offline graph)")
        harness.finalize_artifact(worker, ArtifactOutcome.RESULT, object=submission["object"], caption="offline submission")
        clock.advance(1.0)
        harness.submit(worker, submission["object"])
    clock.advance(1.0)
    harness.terminate()
    return harness


def score_graph(
    graph: Mapping[str, Any],
    task: BenchmarkTask,
    run_dir: str | Path,
    *,
    run_id: str,
    usage: Mapping[str, Any] | None = None,
) -> tuple[Harness, EvaluationResult]:
    harness = replay_graph(graph, task, run_dir, run_id=run_id, usage=usage)
    result = evaluate_run(harness, task.evaluation_spec)
    harness.persist_events()
    harness.persist_artifacts()
    harness.persist_submission()
    harness.persist_evaluation(result)
    return harness, result


__all__ = ["ArtifactGraphError", "SCHEMA_VERSION", "load_graph", "load_usage", "replay_graph", "score_graph", "validate_graph", "validate_usage"]
