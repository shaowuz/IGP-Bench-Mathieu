"""Evaluation packages: validation, conversion to a graph, usage, diagnostics.

The package layout is specified in ``PACKAGE.md`` next to this package's
root.  Nothing here verifies mathematics; ``igpbench score`` does that on
the derived ``graph.json``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any, Mapping

from .models import ArtifactOutcome, BenchmarkTask, ToolTermination, split_agent_prompt
from .stage_allocation import validate_scope

SCHEMA_VERSION = 1
_ID_PATTERN = re.compile(r"[a-z0-9-]+")
_OUTCOMES = {item.value for item in ArtifactOutcome}
_TERMINATIONS = {item.value for item in ToolTermination}
_INVALID_TERMINATIONS = {ToolTermination.MALFORMED.value, ToolTermination.PARSER_ERROR.value}
_SUCCESS_TERMINATIONS = {ToolTermination.SUCCESS.value, ToolTermination.PROCESS_EXIT.value}
_MODEL_FACING_BEGIN = "<!-- igpbench:model-facing:begin -->"
_MODEL_FACING_END = "<!-- igpbench:model-facing:end -->"


class PackageError(ValueError):
    """The package is malformed."""


@dataclass(frozen=True)
class Package:
    root: Path
    manifest: Mapping[str, Any]
    artifacts: tuple[Mapping[str, Any], ...]
    submission: Any
    transcript: tuple[Mapping[str, Any], ...] | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def task_entry(self) -> str:
        return str(self.manifest["task"])


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise PackageError(message)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _read_json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        raise PackageError(f"{path.name}: invalid JSON: {exc}") from exc


def _validate_manifest(manifest: Any) -> None:
    _require(isinstance(manifest, Mapping), "manifest.json must be a JSON object")
    _require(manifest.get("schema_version") == SCHEMA_VERSION, f"manifest.schema_version must be {SCHEMA_VERSION}")
    system = manifest.get("system")
    _require(isinstance(system, Mapping) and isinstance(system.get("name"), str) and system["name"].strip(), "manifest.system.name must be a non-empty string")
    _require(isinstance(manifest.get("task"), str) and manifest["task"].strip(), "manifest.task must be a task entry string")
    for key in ("started_at", "ended_at"):
        if key in manifest and manifest[key] is not None:
            _require(_is_number(manifest[key]), f"manifest.{key} must be epoch seconds")
    if manifest.get("started_at") is not None and manifest.get("ended_at") is not None:
        _require(manifest["ended_at"] >= manifest["started_at"], "manifest.ended_at must not precede started_at")
    if "run_id" in manifest and manifest["run_id"] is not None:
        _require(isinstance(manifest["run_id"], str) and manifest["run_id"].strip(), "manifest.run_id must be a non-empty string")


def _validate_artifact(item: Any, stem: str) -> None:
    where = f"artifacts/{stem}.json"
    _require(isinstance(item, Mapping), f"{where} must be a JSON object")
    _require(item.get("id") == stem, f"{where}: id must equal the file name {stem!r}")
    _require(_ID_PATTERN.fullmatch(stem) is not None, f"{where}: id must match [a-z0-9-]+")
    sequence = item.get("sequence")
    _require(isinstance(sequence, int) and not isinstance(sequence, bool) and sequence >= 1, f"{where}: sequence must be an integer >= 1")
    parents = item.get("parents", [])
    _require(isinstance(parents, list) and all(isinstance(p, str) for p in parents), f"{where}: parents must be a list of ids")
    _require(isinstance(item.get("intent"), str) and item["intent"].strip(), f"{where}: intent must be a non-empty string")
    _require(len(item["intent"]) <= 200, f"{where}: intent exceeds 200 characters")
    outcome = item.get("outcome")
    _require(outcome is None or outcome in _OUTCOMES, f"{where}: outcome must be null (not finalized) or one of {sorted(_OUTCOMES)}")
    claim = item.get("claim")
    if claim is not None:
        _require(isinstance(claim, str) and claim.strip(), f"{where}: claim must be a string or null")
        _require(isinstance(item.get("object"), Mapping), f"{where}: a claim requires an object")
    obj = item.get("object")
    if obj is not None:
        _require(isinstance(obj, Mapping) and "type" in obj and "value" in obj, f"{where}: object must be a tagged object with type and value")
    caption = item.get("caption")
    if caption is not None:
        _require(isinstance(caption, str) and len(caption) <= 1000, f"{where}: caption must be a string of at most 1000 characters")
    # optional prospective accounting label (docs/evaluation-metrics-v3.md section 1); absent or null = no scope
    if item.get("research_scope") is not None:
        try:
            validate_scope(item["research_scope"])
        except ValueError as exc:
            raise PackageError(f"{where}: research_scope: {exc}") from exc


def _validate_transcript_line(line: Any, number: int, artifact_ids: set[str], previous_seq: int) -> int:
    where = f"transcript.jsonl line {number}"
    _require(isinstance(line, Mapping), f"{where} must be a JSON object")
    seq = line.get("seq")
    _require(isinstance(seq, int) and not isinstance(seq, bool) and seq > previous_seq, f"{where}: seq must be an integer greater than the previous line's seq")
    kind = line.get("kind")
    _require(kind in {"model", "tool"}, f"{where}: kind must be model or tool")
    artifact = line.get("artifact")
    _require(artifact is None or artifact in artifact_ids, f"{where}: artifact {artifact!r} is not in artifacts/")
    start, end = line.get("start"), line.get("end")
    _require(_is_number(start) and _is_number(end) and end >= start, f"{where}: start and end must be epoch seconds with end >= start")
    if kind == "model":
        for key in ("input_tokens", "output_tokens"):
            value = line.get(key)
            _require(isinstance(value, int) and not isinstance(value, bool) and value >= 0, f"{where}: {key} must be an integer >= 0")
        cached = line.get("cached_input_tokens")
        _require(cached is None or (isinstance(cached, int) and not isinstance(cached, bool) and cached >= 0), f"{where}: cached_input_tokens must be an integer >= 0 or null")
    else:
        _require(isinstance(line.get("command"), str), f"{where}: command must be a string")
        _require(isinstance(line.get("valid"), bool), f"{where}: valid must be a boolean")
        _require(line.get("termination") in _TERMINATIONS, f"{where}: termination must be one of {sorted(_TERMINATIONS)}")
        exit_status = line.get("exit_status")
        _require(exit_status is None or (isinstance(exit_status, int) and not isinstance(exit_status, bool)), f"{where}: exit_status must be an integer or null")
        superseded = line.get("superseded")
        _require(superseded is None or isinstance(superseded, bool), f"{where}: superseded must be a boolean or absent")
        cpu = line.get("cpu_time")
        _require(cpu is None or (_is_number(cpu) and cpu >= 0), f"{where}: cpu_time must be a number >= 0 or null (unknown)")
        peak = line.get("peak_memory_bytes")
        _require(peak is None or (isinstance(peak, int) and not isinstance(peak, bool) and peak >= 0), f"{where}: peak_memory_bytes must be an integer >= 0 or null")
    return seq


def load_package(path: str | Path) -> Package:
    root = Path(path)
    _require(root.is_dir(), f"package directory not found: {root}")
    manifest_path = root / "manifest.json"
    _require(manifest_path.is_file(), "manifest.json is missing")
    manifest = _read_json(manifest_path)
    _validate_manifest(manifest)

    artifacts_dir = root / "artifacts"
    _require(artifacts_dir.is_dir(), "artifacts/ directory is missing")
    items: list[Mapping[str, Any]] = []
    for file in sorted(artifacts_dir.glob("*.json")):
        item = _read_json(file)
        _validate_artifact(item, file.stem)
        items.append(item)
    _require(items, "artifacts/ contains no artifact files")
    sequences = [item["sequence"] for item in items]
    _require(len(set(sequences)) == len(sequences), "artifact sequence numbers must be unique")
    items.sort(key=lambda item: item["sequence"])
    by_id = {item["id"]: item for item in items}
    for item in items:
        for parent in item.get("parents", []):
            _require(parent in by_id, f"artifacts/{item['id']}.json: parent {parent!r} does not exist")
            _require(by_id[parent]["sequence"] < item["sequence"], f"artifacts/{item['id']}.json: parent {parent!r} does not precede it")

    submission_path = root / "submission.json"
    submission: Any = None
    if submission_path.is_file():
        submission = _read_json(submission_path)
        if submission is not None:
            _require(isinstance(submission, Mapping), "submission.json must be an object or null")
            _require(("artifact" in submission) != ("object" in submission), "submission.json needs exactly one of artifact or object")
            if "artifact" in submission:
                _require(submission["artifact"] in by_id, "submission.artifact must name an artifact of the package")
                _require(isinstance(by_id[submission["artifact"]].get("object"), Mapping), "the submitted artifact must carry an object")
            else:
                _require(isinstance(submission["object"], Mapping) and "type" in submission["object"], "submission.object must be a tagged object")

    warnings: list[str] = []
    unfinished = [item["id"] for item in items if item.get("outcome") is None]
    if unfinished:
        warnings.append("artifacts not finalized (outcome null), scored as abandoned without object or claim: " + ", ".join(unfinished))
    transcript: tuple[Mapping[str, Any], ...] | None = None
    transcript_path = root / "transcript.jsonl"
    if transcript_path.is_file():
        lines: list[Mapping[str, Any]] = []
        previous = 0
        with transcript_path.open(encoding="utf-8") as fh:
            for number, raw in enumerate(fh, start=1):
                if not raw.strip():
                    continue
                try:
                    line = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise PackageError(f"transcript.jsonl line {number}: invalid JSON: {exc}") from exc
                previous = _validate_transcript_line(line, number, set(by_id), previous)
                lines.append(line)
        transcript = tuple(lines)
        if not lines:
            warnings.append("transcript.jsonl is empty; usage and diagnostics are unavailable")
    else:
        warnings.append("transcript.jsonl is missing; usage and diagnostics are unavailable")
    return Package(root=root, manifest=manifest, artifacts=tuple(items), submission=submission, transcript=transcript, warnings=tuple(warnings))


def package_to_graph(package: Package) -> dict[str, Any]:
    """The artifact graph (offline schema 1) without usage fields."""

    artifacts = []
    for item in package.artifacts:
        finalized = item.get("outcome") is not None
        record: dict[str, Any] = {
            "id": item["id"],
            "parents": list(item.get("parents", [])),
            "intent": item["intent"],
            "outcome": item["outcome"] if finalized else ArtifactOutcome.ABANDONED.value,
            "claim": item.get("claim") if finalized else None,
            # The artifact protocol forbids an object on an abandoned artifact.
            "object": item.get("object") if finalized else None,
        }
        caption = item.get("caption")
        if not finalized:
            caption = ((caption + " ") if caption else "") + "[not finalized in the package; object and claim dropped]"
        if caption is not None:
            record["caption"] = caption
        if item.get("research_scope") is not None:
            record["research_scope"] = item["research_scope"]
        artifacts.append(record)
    graph: dict[str, Any] = {"schema_version": 1, "artifacts": artifacts, "submission": package.submission}
    run_id = package.manifest.get("run_id")
    if run_id:
        graph["run_id"] = run_id
    return graph


def _empty_usage() -> dict[str, float | int]:
    return {"input_tokens": 0, "output_tokens": 0, "model_wall_time": 0.0, "cpu_time": 0.0, "tool_wall_time": 0.0}


def package_usage(package: Package) -> dict[str, Any]:
    """Per-artifact resource usage summed from the transcript."""

    usage: dict[str, dict[str, float | int]] = {item["id"]: _empty_usage() for item in package.artifacts}
    unattributed = _empty_usage()
    for line in package.transcript or ():
        bucket = usage[line["artifact"]] if line.get("artifact") is not None else unattributed
        duration = float(line["end"]) - float(line["start"])
        if line["kind"] == "model":
            bucket["input_tokens"] += int(line["input_tokens"])
            bucket["output_tokens"] += int(line["output_tokens"])
            bucket["model_wall_time"] += duration
        else:
            bucket["cpu_time"] += float(line["cpu_time"] or 0.0)
            bucket["tool_wall_time"] += duration
    return {
        "schema_version": SCHEMA_VERSION,
        "source": "transcript.jsonl" if package.transcript else None,
        "usage": usage,
        "unattributed": unattributed,
    }


_TEXT_SUFFIXES = {".txt", ".md", ".log", ".json", ".jsonl", ".m", ".g", ".sage", ".py", ".out", ".err", ".csv", ".tex"}
_MAX_TEXT_BYTES = 8_000_000


def _scalar_text(value: Any) -> str | None:
    if isinstance(value, Mapping) and value.get("type") == "integer":
        return str(value["value"])
    if isinstance(value, Mapping) and value.get("type") == "rational":
        inner = value["value"]
        return f"{inner['numerator']}/{inner['denominator']}"
    return None


def object_signatures(obj: Any) -> set[str]:
    """Substrings whose presence in a transcript or log supports provenance.

    Permutations contribute their image vector; polynomials contribute their
    coefficient sequence.  The check is a substring search, so a match is
    evidence and a miss is only the absence of that evidence.
    """

    found: set[str] = set()
    if isinstance(obj, Mapping):
        typ = obj.get("type")
        value = obj.get("value")
        if typ == "permutation" and isinstance(value, Mapping) and isinstance(value.get("images"), list):
            images = [str(i) for i in value["images"]]
            if len(images) >= 3:
                found.add(",".join(images))
                found.add(", ".join(images))
        elif typ in {"polynomial", "multivariate_polynomial"} and isinstance(value, Mapping):
            coefficients = [_scalar_text(term.get("coefficient")) for term in value.get("terms", []) if isinstance(term, Mapping)]
            nontrivial = [c for c in coefficients if c not in (None, "1", "-1", "0")]
            if len(nontrivial) >= 2:
                found.add(",".join(nontrivial))
                found.add(", ".join(nontrivial))
        if isinstance(value, Mapping):
            for child in value.values():
                found |= object_signatures(child)
        elif isinstance(value, list):
            for child in value:
                found |= object_signatures(child)
    elif isinstance(obj, list):
        for child in obj:
            found |= object_signatures(child)
    return found


def _package_text_corpus(package: Package) -> list[str]:
    corpus: list[str] = []
    for line in package.transcript or ():
        for key in ("text", "command", "stdout_tail"):
            value = line.get(key)
            if isinstance(value, str):
                corpus.append(value)
    raw = package.root / "raw"
    if raw.is_dir():
        for file in sorted(raw.rglob("*")):
            if file.is_file() and file.suffix.lower() in _TEXT_SUFFIXES and file.stat().st_size <= _MAX_TEXT_BYTES:
                corpus.append(file.read_text(encoding="utf-8", errors="ignore"))
    return corpus


def package_provenance(package: Package) -> dict[str, Any]:
    """Per-artifact evidence that its object and work appear in the record."""

    corpus = _package_text_corpus(package)
    calls: dict[str, int] = {item["id"]: 0 for item in package.artifacts}
    for line in package.transcript or ():
        if line.get("artifact") is not None:
            calls[line["artifact"]] += 1
    rows = []
    for item in package.artifacts:
        signatures = object_signatures(item.get("object")) if item.get("object") is not None else set()
        found: bool | None
        if not signatures:
            found = None
        else:
            found = any(any(sig in text for text in corpus) for sig in signatures)
        rows.append({
            "artifact": item["id"],
            "claim": item.get("claim"),
            "attributed_calls": calls[item["id"]],
            "object_signature_found": found,
        })
    claimed = [row for row in rows if row["claim"]]
    return {
        "checked_sources": {"transcript": package.transcript is not None, "raw_text_files": sum(1 for _ in _iter_raw_text(package))},
        "artifacts": rows,
        "claimed_without_attributed_calls": [row["artifact"] for row in claimed if row["attributed_calls"] == 0],
        "claimed_without_signature_match": [row["artifact"] for row in claimed if row["object_signature_found"] is False],
    }


def _iter_raw_text(package: Package):
    raw = package.root / "raw"
    if raw.is_dir():
        for file in raw.rglob("*"):
            if file.is_file() and file.suffix.lower() in _TEXT_SUFFIXES and file.stat().st_size <= _MAX_TEXT_BYTES:
                yield file


def package_diagnostics(package: Package) -> dict[str, Any]:
    """Tool-calling rates, efficiency totals, attribution coverage, provenance."""

    transcript = list(package.transcript or ())
    # One entry per model-visible invocation, as in the live evaluator
    # (``igpbench.evaluation._effective_tool_events``): a line the exporter
    # marked ``superseded`` is a duplicate receipt of another invocation and
    # stays in the transcript as evidence without entering any count.
    all_tools = [line for line in transcript if line["kind"] == "tool"]
    tools = [line for line in all_tools if not line.get("superseded")]
    superseded = len(all_tools) - len(tools)
    models = [line for line in transcript if line["kind"] == "model"]
    invalid = [line for line in tools if not line["valid"] or line["termination"] in _INVALID_TERMINATIONS]
    valid = len(tools) - len(invalid)
    successes = sum(1 for line in tools if line["valid"] and line["termination"] in _SUCCESS_TERMINATIONS)
    terminations: dict[str, int] = {}
    for line in tools:
        terminations[line["termination"]] = terminations.get(line["termination"], 0) + 1

    def ratio(numerator: float, denominator: float) -> float:
        return float(numerator) / float(denominator) if denominator else 0.0

    started = package.manifest.get("started_at")
    ended = package.manifest.get("ended_at")
    if started is not None and ended is not None:
        wall_clock = float(ended) - float(started)
        wall_source = "manifest"
    elif transcript:
        wall_clock = max(float(line["end"]) for line in transcript) - min(float(line["start"]) for line in transcript)
        wall_source = "transcript"
    else:
        wall_clock = 0.0
        wall_source = None
    peaks = [line["peak_memory_bytes"] for line in tools if line.get("peak_memory_bytes") is not None]
    cached = [line.get("cached_input_tokens") for line in models]
    return {
        "schema_version": SCHEMA_VERSION,
        "available": bool(transcript),
        "tool_calling": {
            "total_calls": len(tools),
            "valid_calls": valid,
            "successful_calls": successes,
            "superseded_events": superseded,
            "invocation_validity_rate": ratio(valid, len(tools)),
            "termination_success_rate": ratio(successes, valid),
            "terminations": terminations,
        },
        "efficiency": {
            "input_tokens": sum(int(line["input_tokens"]) for line in models),
            "output_tokens": sum(int(line["output_tokens"]) for line in models),
            "cached_input_tokens": sum(int(c) for c in cached if c is not None),
            "cache_usage_reported_model_calls": sum(1 for c in cached if c is not None),
            "model_call_count": len(models),
            "tool_call_count": len(tools),
            "wall_clock_duration": wall_clock,
            "wall_clock_source": wall_source,
            "cpu_time": sum(float(line["cpu_time"] or 0.0) for line in tools),
            "tool_calls_without_cpu_time": sum(1 for line in tools if line.get("cpu_time") is None),
            "peak_memory_bytes": max(peaks) if peaks else None,
        },
        "coverage": {
            "model_calls_attributed": sum(1 for line in models if line.get("artifact") is not None),
            "tool_calls_attributed": sum(1 for line in tools if line.get("artifact") is not None),
            "artifacts_with_model_calls": len({line["artifact"] for line in models if line.get("artifact") is not None}),
            "artifacts_with_tool_calls": len({line["artifact"] for line in tools if line.get("artifact") is not None}),
            "artifact_count": len(package.artifacts),
        },
        "provenance": package_provenance(package),
        "warnings": list(package.warnings),
    }


def model_facing_manual() -> str:
    """Part A of PACKAGE.md: what the evaluated model writes."""

    text = _package_spec_text()
    begin = text.find(_MODEL_FACING_BEGIN)
    end = text.find(_MODEL_FACING_END)
    if begin < 0 or end < 0 or end < begin:
        raise RuntimeError("PACKAGE.md lacks the model-facing markers")
    return text[begin + len(_MODEL_FACING_BEGIN):end].strip()


def _package_spec_text() -> str:
    candidates = [Path(__file__).resolve().parent.parent / "PACKAGE.md"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
    raise RuntimeError("PACKAGE.md not found next to the igpbench package")


def object_language_reference() -> str:
    """The packaged mathematical-object serialization reference."""

    return files("igpbench").joinpath("MATHEMATICAL_OBJECTS.md").read_text(encoding="utf-8").strip()


def external_prompt(task: BenchmarkTask) -> str:
    """The prompt for a system that runs outside the harness and writes a package.

    The prompt is self-contained: it embeds the object-language reference, so
    the evaluated system needs no checkout of this repository (which holds the
    hidden verifiers and reference witnesses).
    """

    _manual, brief = split_agent_prompt(task.prompt)
    header = (
        "# IGPBench external evaluation\n\n"
        "You are evaluated offline. Instead of the harness tools described in the\n"
        "IGPBench agent manual, write the files below into the package directory\n"
        "given to you. This document is self-contained: the object language is\n"
        "reproduced in full at the end, and you receive no other benchmark files.\n"
        "Where the task brief mentions harness operations, substitute the offline\n"
        "equivalent: for `read_instructions` use the reference at the end of this\n"
        "document; for `submit` write `submission.json`. Claim a checkpoint only\n"
        "with the complete exact object it requires.\n"
    )
    reference = "# Mathematical object serialization reference\n\n" + object_language_reference()
    return "\n\n".join((header.strip(), model_facing_manual(), brief.strip(), reference)).strip() + "\n"


def write_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


__all__ = [
    "Package",
    "PackageError",
    "SCHEMA_VERSION",
    "external_prompt",
    "load_package",
    "model_facing_manual",
    "object_language_reference",
    "object_signatures",
    "package_diagnostics",
    "package_provenance",
    "package_to_graph",
    "package_usage",
    "write_json",
]
