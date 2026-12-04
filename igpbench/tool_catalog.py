"""Public benchmark actions, schemas, and argument validation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


class ToolArgumentError(ValueError):
    """A decoded public benchmark tool call violates its operation contract."""


def with_active_artifact(payload: Mapping[str, Any], worker: Any) -> dict[str, Any]:
    """Decorate a public action response with post-operation artifact state.

    This transport-neutral helper is used by the native MCP bridge, so state
    visibility is part of the benchmark action contract.
    """

    result = dict(payload)
    status_fn = getattr(worker, "artifact_status", None)
    if callable(status_fn):
        status = dict(status_fn())
        result["active_artifact"] = status.get("active_artifact")
    else:
        result["active_artifact"] = None
    return result


@dataclass(frozen=True)
class ActionContract:
    required: frozenset[str]
    optional: frozenset[str]
    shape: str
    description: str
    properties: Mapping[str, Any]


def _contract(
    required: set[str],
    optional: set[str],
    shape: str,
    description: str,
    properties: Mapping[str, Any],
) -> ActionContract:
    return ActionContract(
        frozenset(required), frozenset(optional), shape, description, properties
    )


_ARTIFACT_PROPERTIES = {
    "object": {"type": ["object", "null"]},
    "object_path": {"type": ["string", "null"], "minLength": 1},
    "caption": {"type": ["string", "null"]},
    "verification_claim": {"type": ["string", "null"], "enum": [None]},
}


# This is the only operation catalog. Validation and both transport adapters
# derive their schemas from these same contracts.
ACTION_CONTRACTS: dict[str, ActionContract] = {
    "shell": _contract(
        {"command"}, {"timeout"},
        '{"command": string, "timeout": positive-number-or-null}',
        "Run an ordinary shell command in the persistent benchmark workspace through IGPBench's sandbox and limits.",
        {"command": {"type": "string", "minLength": 1}, "timeout": {"type": ["number", "null"], "exclusiveMinimum": 0}},
    ),
    "read_file": _contract(
        {"path"}, {"start_line", "end_line"},
        '{"path": workspace-relative-path, "start_line": positive-integer-or-null, "end_line": positive-integer-or-null}',
        "Read an optional inclusive line range from a UTF-8 regular file at a normalized relative path inside the persistent workspace.",
        {"path": {"type": "string", "minLength": 1}, "start_line": {"type": ["integer", "null"], "minimum": 1}, "end_line": {"type": ["integer", "null"], "minimum": 1}},
    ),
    "apply_patch": _contract(
        {"patch"}, set(), '{"patch": unified-diff-or-Codex-envelope-string}',
        "Atomically apply either a raw ---/+++ unified diff or the native Codex *** Begin Patch / *** End Patch envelope. Paths and hunk context are validated exactly; unified-diff header line counts are normalized from the hunk body.",
        {"patch": {"type": "string", "minLength": 1, "maxLength": 1_000_000}},
    ),
    "write_file": _contract(
        {"path", "content"}, set(), '{"path": workspace-relative-path, "content": UTF-8 text}',
        "Write UTF-8 text to one regular file at a normalized relative path inside the persistent workspace, creating or replacing it atomically; no diff is needed.",
        {"path": {"type": "string", "minLength": 1}, "content": {"type": "string", "maxLength": 1_000_000}},
    ),
    "literature_search": _contract(
        {"query"}, {"max_results"}, '{"query": string, "max_results": integer 1..10}',
        "Search only the fixed benchmark literature corpus using deterministic offline lexical search.",
        {"query": {"type": "string", "minLength": 1}, "max_results": {"type": "integer", "minimum": 1, "maximum": 10}},
    ),
    "literature_read": _contract(
        {"document_id"}, {"start_page", "end_page"}, '{"document_id": string, "start_page": positive-integer-or-null, "end_page": positive-integer-or-null}',
        "Read exact prepared pages from one document in the fixed benchmark literature corpus.",
        {"document_id": {"type": "string", "minLength": 1}, "start_page": {"type": ["integer", "null"], "minimum": 1}, "end_page": {"type": ["integer", "null"], "minimum": 1}},
    ),
    "mathematical_object_search": _contract(
        {"name"}, set(), '{"name": exact-object-type-name}',
        "Retrieve the exact named section from the public mathematical-object serialization reference; this is separate from the literature corpus.",
        {"name": {"type": "string", "minLength": 1}},
    ),
    "read_instructions": _contract(
        set(), set(), '{}',
        "Re-read the canonical public agent manual, task brief, and current public run instructions. It does not expose hidden verifier data.",
        {},
    ),
    "resource_status": _contract(
        set(), set(), '{}',
        "Inspect current configured run-level resource usage and remaining budget.",
        {},
    ),
    "begin_artifact": _contract(
        {"intent"}, {"parents", "research_scope"}, '{"intent": string, "parents": [artifact_id, ...]}',
        "Open one bounded research direction before substantial work on it. Parents must already be finalized mathematical dependencies.",
        {"research_scope": {"type": "object", "description": "Immutable accounting scope: stage=preliminary with no routes; stage=research with routes [{group, classes, weight}], weights sum to 1; or stage=non_tuple with strategy_id."}, "intent": {"type": "string", "minLength": 1}, "parents": {"type": "array", "items": {"type": "string", "minLength": 1}}},
    ),
    "update_artifact": _contract(
        set(), {"intent", "parents", "caption"},
        '{"intent": string-or-omitted, "parents": [artifact_id, ...]-or-omitted, "caption": string-or-null-or-omitted}',
        "Update the active artifact's intent (name/purpose), finalized mathematical dependencies, or caption (public explanation) before finalization. Supplied fields replace their current values; omitted fields are unchanged.",
        {
            "intent": {"type": "string", "minLength": 1},
            "parents": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "caption": {"type": ["string", "null"]},
        },
    ),
    "finalize_artifact": _contract(
        {"outcome"}, {"object", "object_path", "caption", "verification_claim"}, '{"outcome": "result"|"negative"|"abandoned", "object": tagged-object-or-null, "object_path": workspace-json-path-or-null, "caption": string-or-null, "verification_claim": string-or-null}',
        "Finalize the active artifact. Prefer object_path for proof-carrying JSON already written in the workspace; tiny inline objects remain accepted.",
        {"outcome": {"type": "string", "enum": ["result", "negative", "abandoned"]}, **_ARTIFACT_PROPERTIES},
    ),
    "transition_artifact": _contract(
        {"outcome", "next_intent"}, {"research_scope", "parents", "object", "object_path", "caption", "verification_claim"}, '{"outcome": "result"|"negative"|"abandoned", "next_intent": string, "parents": [artifact_id,...], "object"|"object_path": optional witness, ...}',
        "Atomically finalize the current bounded research direction and open the next one.",
        {"research_scope": {"type": "object"}, "outcome": {"type": "string", "enum": ["result", "negative", "abandoned"]}, "next_intent": {"type": "string", "minLength": 1}, "parents": {"type": "array", "items": {"type": "string", "minLength": 1}}, **_ARTIFACT_PROPERTIES},
    ),
    "artifact_status": _contract(
        set(), set(), '{}',
        "Show the current active artifact and recent finalized artifacts without hidden verifier results.",
        {},
    ),
    "submit": _contract(
        {"path"}, set(), '{"path": workspace-json-path}',
        "Submit one workspace JSON file as the immutable final answer snapshot. This ends the evaluated-system loop.",
        {"path": {"type": "string", "minLength": 1}},
    ),
}


TOOL_NAMES = frozenset(ACTION_CONTRACTS)

# Control operations that read evaluator state and change nothing: no
# workspace file, artifact or submission is affected by them.  A native
# transport that loses the runner receipt of such a call (for example a CLI
# that replaces a large tool result before the adapter sees it) may reconcile
# the call with the bridge's own synchronous event instead of recording a
# failed tool call; every other operation keeps the strict receipt rule.
READ_ONLY_CONTROL_OPERATIONS = frozenset({"read_instructions", "resource_status", "mathematical_object_search", "artifact_status"})

def _claims(enabled_claims: Sequence[str] | None) -> tuple[str, ...]:
    claims = tuple(enabled_claims or ())
    if len(claims) != len(set(claims)) or any(not isinstance(claim, str) or not claim for claim in claims):
        raise ValueError("enabled verification claims must be unique non-empty strings")
    return claims


def _properties(contract: ActionContract, claims: tuple[str, ...]) -> dict[str, Any]:
    properties = deepcopy(dict(contract.properties))
    if "verification_claim" in properties:
        properties["verification_claim"]["enum"] = [None, *claims]
    return properties


def mcp_tools(enabled_claims: Sequence[str] | None = None) -> list[dict[str, Any]]:
    """Serialize the canonical catalog as MCP ``tools/list`` entries."""

    claims = _claims(enabled_claims)
    tools: list[dict[str, Any]] = []
    for name, contract in ACTION_CONTRACTS.items():
        tools.append({
            "name": name,
            "description": contract.description,
            "inputSchema": {
                "type": "object",
                "properties": _properties(contract, claims),
                "required": sorted(contract.required),
                "additionalProperties": False,
                **({"minProperties": 1} if name == "update_artifact" else {}),
            },
        })
    return tools



def validate_action_arguments(name: str, args: Mapping[str, Any], *, allowed_claims: Sequence[str] = ()) -> None:
    """Validate one decoded call before it reaches any benchmark authority."""

    if not isinstance(name, str):
        raise ToolArgumentError("action name must be a string")
    if not isinstance(args, Mapping):
        raise ToolArgumentError(f"{name} arguments must be a JSON object")
    if name not in ACTION_CONTRACTS:
        raise ToolArgumentError(f"unknown benchmark action {name!r}")
    _allow_keys(name, args)

    if name == "shell":
        if not isinstance(args["command"], str) or not args["command"].strip():
            raise ToolArgumentError("shell.command must be a non-empty string")
        timeout = args.get("timeout")
        if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0):
            raise ToolArgumentError("shell.timeout must be a positive number or null")
        return

    if name == "read_file":
        if not isinstance(args["path"], str) or not args["path"].strip():
            raise ToolArgumentError("read_file.path must be a non-empty workspace-relative path")
        for field in ("start_line", "end_line"):
            value = args.get(field)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                raise ToolArgumentError(f"read_file.{field} must be a positive integer or null")
        if args.get("start_line") is not None and args.get("end_line") is not None and args["end_line"] < args["start_line"]:
            raise ToolArgumentError("read_file.end_line must be at least start_line")
        return

    if name == "apply_patch":
        patch = args["patch"]
        if not isinstance(patch, str) or not patch.strip():
            raise ToolArgumentError("apply_patch.patch must be a non-empty unified diff or Codex patch envelope")
        if len(patch) > 1_000_000:
            raise ToolArgumentError("apply_patch.patch exceeds 1000000 characters")
        return

    if name == "write_file":
        if not isinstance(args["path"], str) or not args["path"].strip():
            raise ToolArgumentError("write_file.path must be a non-empty workspace-relative path")
        content = args["content"]
        if not isinstance(content, str):
            raise ToolArgumentError("write_file.content must be a string (UTF-8 text; empty is allowed)")
        if len(content) > 1_000_000:
            raise ToolArgumentError("write_file.content exceeds 1000000 characters")
        return

    if name == "literature_search":
        if not isinstance(args["query"], str) or not args["query"].strip():
            raise ToolArgumentError("literature_search.query must be a non-empty string")
        max_results = args.get("max_results", 10)
        if isinstance(max_results, bool) or not isinstance(max_results, int) or not 1 <= max_results <= 10:
            raise ToolArgumentError("literature_search.max_results must be an integer from 1 to 10")
        return

    if name == "literature_read":
        if not isinstance(args["document_id"], str) or not args["document_id"].strip():
            raise ToolArgumentError("literature_read.document_id must be a non-empty string")
        for field in ("start_page", "end_page"):
            value = args.get(field)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                raise ToolArgumentError(f"literature_read.{field} must be a positive integer or null")
        if args.get("start_page") is not None and args.get("end_page") is not None and args["end_page"] < args["start_page"]:
            raise ToolArgumentError("literature_read.end_page must be at least start_page")
        return

    if name == "mathematical_object_search":
        if not isinstance(args["name"], str) or not args["name"].strip():
            raise ToolArgumentError("mathematical_object_search.name must be a non-empty exact object name")
        return

    if name in {"read_instructions", "resource_status", "artifact_status"}:
        return

    if name == "begin_artifact":
        if not isinstance(args["intent"], str) or not args["intent"].strip():
            raise ToolArgumentError("begin_artifact.intent must be a non-empty string")
        _validate_parents("begin_artifact", args.get("parents", []))
        from .stage_allocation import validate_scope
        try:
            validate_scope(args.get("research_scope"))
        except ValueError as exc:
            raise ToolArgumentError(str(exc)) from exc
        return

    if name == "update_artifact":
        if not any(field in args for field in ("intent", "parents", "caption")):
            raise ToolArgumentError("update_artifact requires at least one field")
        if "intent" in args and (not isinstance(args["intent"], str) or not args["intent"].strip()):
            raise ToolArgumentError("update_artifact.intent must be a non-empty string")
        if "parents" in args:
            _validate_parents("update_artifact", args["parents"])
        if "caption" in args and args["caption"] is not None and not isinstance(args["caption"], str):
            raise ToolArgumentError("update_artifact.caption must be a string or null")
        return

    if name == "transition_artifact":
        from .stage_allocation import validate_scope
        try:
            validate_scope(args.get("research_scope"))
        except ValueError as exc:
            raise ToolArgumentError(str(exc)) from exc

    if name in {"finalize_artifact", "transition_artifact"}:
        if not isinstance(args["outcome"], str) or args["outcome"] not in {"result", "negative", "abandoned"}:
            raise ToolArgumentError(f"{name}.outcome must be result, negative, or abandoned")
        if name == "transition_artifact":
            if not isinstance(args["next_intent"], str) or not args["next_intent"].strip():
                raise ToolArgumentError("transition_artifact.next_intent must be a non-empty string")
            _validate_parents("transition_artifact", args.get("parents", []))
        inline_object = args.get("object")
        object_path = args.get("object_path")
        if inline_object is not None and not isinstance(inline_object, Mapping):
            raise ToolArgumentError(f"{name}.object must be a JSON object or null")
        if object_path is not None and (not isinstance(object_path, str) or not object_path.strip()):
            raise ToolArgumentError(f"{name}.object_path must be a non-empty string or null")
        if inline_object is not None and object_path is not None:
            raise ToolArgumentError(f"{name} accepts either object or object_path, not both")
        caption = args.get("caption")
        if caption is not None and not isinstance(caption, str):
            raise ToolArgumentError(f"{name}.caption must be a string or null")
        claim = args.get("verification_claim")
        if claim is not None:
            if not isinstance(claim, str):
                raise ToolArgumentError(f"{name}.verification_claim must be a string or null")
            claims = _claims(allowed_claims)
            if claim not in claims:
                rendered = ", ".join(claims) if claims else "<none>"
                raise ToolArgumentError(f"{name}.verification_claim must be one of the task routes: {rendered}")
        return

    if name == "submit":
        if not isinstance(args["path"], str) or not args["path"].strip():
            raise ToolArgumentError("submit.path must be a non-empty workspace-relative path")
        return


def _validate_parents(name: str, parents: Any) -> None:
    if not isinstance(parents, list) or any(not isinstance(parent, str) or not parent for parent in parents):
        raise ToolArgumentError(f"{name}.parents must be an array of non-empty artifact IDs")


def _allow_keys(name: str, args: Mapping[str, Any]) -> None:
    contract = ACTION_CONTRACTS[name]
    actual = set(args)
    missing = contract.required.difference(actual)
    unexpected = actual.difference(contract.required | contract.optional)
    if missing or unexpected:
        parts: list[str] = []
        if missing:
            parts.append(f"missing {sorted(missing)!r}")
        if unexpected:
            parts.append(f"unexpected {sorted(unexpected)!r}")
        raise ToolArgumentError(f"{name} arguments must match {contract.shape}: {', '.join(parts)}")
