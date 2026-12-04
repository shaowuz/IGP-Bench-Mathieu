"""Re-evaluate a durable native checkpoint without calling an agent."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from .evaluation_state import evaluate_and_persist
from .harness import SCHEMA_VERSION
from .models import (
    Artifact, ArtifactKind, ArtifactOutcome, ArtifactLifecycleEvent,
    FinalSubmission, ModelSegment, ResourceUsage, RunConfig, ToolEvent,
    ToolTermination,
)


def recover_evaluation(run_dir, spec, output_dir):
    """Score exactly the saved snapshot, preserving event IDs and resource data.

    Output must be a new directory. Original evidence and scores are untouched.
    A snapshot of an active run excludes subsequent work and is explicitly partial.
    """
    source = Path(run_dir) / "recovery-record.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    if data["schema_version"] != SCHEMA_VERSION:
        raise ValueError("unsupported recovery record schema")
    config = RunConfig(**data["config"])
    if config.task_id != spec.task_id:
        raise ValueError("recovery task does not match the recorded task")
    artifacts = []
    for raw in data["artifacts"]:
        item = dict(raw)
        item.update(kind=ArtifactKind(item["kind"]), parents=tuple(item["parents"]),
                    outcome=ArtifactOutcome(item["outcome"]) if item["outcome"] else None,
                    resource_usage=ResourceUsage(**item["resource_usage"]))
        artifacts.append(Artifact(**item))
    events = []
    classes = {"model": ModelSegment, "tool": ToolEvent,
               "artifact_lifecycle": ArtifactLifecycleEvent}
    for raw in data["events"]:
        item = dict(raw["event"])
        if raw["event_type"] == "tool":
            item.update(arguments=tuple(item["arguments"]),
                        termination=ToolTermination(item["termination"]))
        events.append(classes[raw["event_type"]](**item))
    submission = FinalSubmission(**data["submission"]) if data["submission"] else None
    snapshot_only = data["ended_at"] is None
    termination = {
        "reason": "recovered_snapshot" if snapshot_only else "recovered_run",
        "original_termination": config.metadata.get("termination"),
        "source_record": str(source.resolve()),
        "snapshot_at": data["snapshot_at"],
        "snapshot_only": snapshot_only,
        "note": "Only saved evidence is scored; no events, finalizations or resource usage are invented.",
    }
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)
    # Export the exact frozen evidence so automatic honesty review can run.
    (output / "config.json").write_text(json.dumps({"config": data["config"]}))
    (output / "artifacts.json").write_text(json.dumps({"artifacts": data["artifacts"]}))
    (output / "submission.json").write_text(json.dumps({"submission": data["submission"]}))
    (output / "events.jsonl").write_text("".join(json.dumps({"schema_version": SCHEMA_VERSION, **e}) + "\n" for e in data["events"]))
    history = Path(run_dir) / "format-attempts.jsonl"
    if history.exists():
        shutil.copy2(history, output / history.name)
    # A frozen view, never a new Harness: constructing one would alter evidence.
    record = SimpleNamespace(
        run_dir=output, config=config, artifacts=tuple(artifacts), events=tuple(events),
        submission=submission, started_at=data["started_at"],
        ended_at=data["ended_at"] if not snapshot_only else data["snapshot_at"],
    )
    return evaluate_and_persist(record, spec, termination=termination)
