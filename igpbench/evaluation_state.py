"""Durable evaluator output, separate from the evaluated agent's outcome."""

from __future__ import annotations

import json
import os
import time
from dataclasses import replace
from pathlib import Path

from .evaluation import evaluate_run
from .harness import Harness, SCHEMA_VERSION
from .models import to_jsonable
from .objects import deterministic_json


TIMELINE_PROFILE = "score-events-v1"
_SCORE_FIELDS = (
    "total_score", "total_score_max_points", "exact_fact_points",
    "exact_fact_max_points", "key_case_points", "continuation_points",
    "score_profile", "deepest_verified_band", "verification_band_count",
    "deepest_verified_strength", "verified_progress", "complete_success",
    "U_tok", "V_tok", "U_cpu", "V_cpu", "U_time", "V_time",
    "uncredited_route_count", "resource_allocation_profile",
)


def _last_score_event(path: Path) -> dict | None:
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(max(0, size - 131072))
        tail = stream.read().decode("utf-8", errors="ignore")
    lines = tail.splitlines()
    if size > 131072 and lines:
        lines = lines[1:]  # the first line may begin inside a JSON record
    for line in reversed(lines):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _append_score_event(root: Path, harness, envelope: dict) -> None:
    """Append one compact, immutable score event after a successful pass.

    The live score remains the convenient latest-value file.  This journal is
    the audit trail needed to recover a score curve without repeatedly running
    hidden verifiers on a timer.  A truncated last line after machine failure
    is safe for readers to ignore; earlier lines remain intact.
    """

    evaluation = envelope.get("evaluation")
    if not isinstance(evaluation, dict):
        return
    efficiency = evaluation.get("efficiency") or {}
    tool_diagnostics = evaluation.get("tool_diagnostics") or {}
    scored_at = (harness.now() if callable(getattr(harness, "now", None))
                 else getattr(harness, "ended_at", None) or time.time())
    evidence_at = envelope.get("evidence_at", scored_at)
    entry = {
        "schema_version": SCHEMA_VERSION,
        "profile": TIMELINE_PROFILE,
        "evidence_at": evidence_at,
        "updated_at": scored_at,
        "elapsed_seconds": max(0.0, evidence_at - harness.started_at),
        "status": envelope.get("status"),
        "evaluation_complete": envelope.get("evaluation_complete", False),
        "score_event_index": envelope.get("score_event_index"),
        "record_event_index": envelope.get("record_event_index"),
        "termination": envelope.get("termination"),
        "score": {key: evaluation.get(key) for key in _SCORE_FIELDS},
        "resources": {
            key: efficiency.get(key) for key in (
                "input_tokens", "cached_input_tokens", "uncached_input_tokens",
                "output_tokens", "cpu_time", "wall_clock_duration",
                "model_call_count", "tool_call_count",
            )
        },
        "tool_calling": {
            key: tool_diagnostics.get(key) for key in (
                "total_calls", "invocation_validity_rate",
                "termination_success_rate",
            )
        },
    }
    path = root / "score-timeline.jsonl"
    previous = _last_score_event(path)
    identity = ("status", "evaluation_complete", "score_event_index", "record_event_index")
    if previous is not None and all(previous.get(key) == entry.get(key) for key in identity):
        return
    encoded = deterministic_json(entry) + "\n"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())


def evaluate_and_persist(harness, spec, *, termination, running=False, cache=None):
    """Preserve the last score if verification fails or is interrupted.

    Snapshots are explicitly incomplete until *all* verification and aggregation
    finish. A null evaluation means no score is available, never a zero score.
    The checkpoint journal is diagnostic evidence, not a replacement total score.
    """
    root = Path(harness.run_dir)
    previous = {}
    for filename in ("evaluation.json", "live-evaluation.json"):
        try:
            candidate = json.loads((root / filename).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(candidate, dict) and isinstance(candidate.get("evaluation"), dict):
            previous = candidate
            break
    old_score = previous.get("evaluation")
    if old_score is not None:
        old_score = {**old_score, "termination": termination}
    evidence_at = (getattr(harness, "ended_at", None)
                   or (harness.now() if callable(getattr(harness, "now", None)) else time.time()))
    envelope = {
        "schema_version": SCHEMA_VERSION,
        "status": "running" if running else "pending",
        "evaluation_complete": False,
        "evaluation": old_score,
        "termination": termination,
        "error": None,
        "score_event_index": previous.get("score_event_index"),
        "record_event_index": max((e.event_index for e in harness.events), default=-1),
        "evidence_at": evidence_at,
    }

    def publish():
        envelope["updated_at"] = time.time()
        Harness._atomic_write_json(root / "evaluation.json", envelope)
        Harness._atomic_write_json(root / "live-evaluation.json", envelope)
        from .metric_report import export_metrics
        export_metrics(root)

    publish()  # A kill during the next verifier leaves an explicit pending score.

    def checkpoint(verifications):
        Harness._atomic_write_json(root / "verification-progress.json", {
            "schema_version": SCHEMA_VERSION,
            "task_id": spec.task_id,
            "record_event_index": envelope["record_event_index"],
            "updated_at": time.time(),
            "artifact_verifications": to_jsonable(tuple(verifications)),
            "note": "Checkpoint checks only; final-answer and research scoring may still be pending.",
        })

    try:
        result = replace(evaluate_run(
            harness, spec, allow_running=running, verification_cache=cache,
            on_checkpoint=checkpoint,
        ), termination=termination)
    except (Exception, KeyboardInterrupt, SystemExit) as exc:
        envelope.update(status="partial" if old_score is not None else "error",
                        error=f"{type(exc).__name__}: {exc}")
        publish()
        raise
    snapshot_only = termination.get("snapshot_only", False)
    envelope.update(evaluation=to_jsonable(result), error=None,
                    status="running" if running else ("snapshot" if snapshot_only else "final"),
                    evaluation_complete=not running and not snapshot_only,
                    score_event_index=envelope["record_event_index"])
    publish()
    _append_score_event(root, harness, envelope)
    return result
