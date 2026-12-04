"""Exact-name lookup for the public mathematical-object reference.

This index is benchmark API documentation, not a literature collection.  The
JSON index identifies reference sections; the section text remains in the
canonical Markdown file so the two public representations cannot drift in
their explanatory content without the loader detecting a missing heading.
"""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any, Mapping


def _load_reference_text() -> str:
    text = files("igpbench").joinpath("MATHEMATICAL_OBJECTS.md").read_text(encoding="utf-8").strip()
    if not text:
        raise RuntimeError("packaged mathematical-object serialization reference is empty")
    return text


def _load_index() -> tuple[dict[str, Any], ...]:
    try:
        raw = json.loads(files("igpbench").joinpath("MATHEMATICAL_OBJECTS_INDEX.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"packaged mathematical-object search index is invalid: {exc}") from exc
    if not isinstance(raw, Mapping) or raw.get("schema_version") != 1 or raw.get("reference") != "MATHEMATICAL_OBJECTS.md":
        raise RuntimeError("packaged mathematical-object search index has an unsupported schema")
    entries = raw.get("entries")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("packaged mathematical-object search index has no entries")
    result: list[dict[str, Any]] = []
    names: set[str] = set()
    for entry in entries:
        if not isinstance(entry, Mapping) or set(entry) != {"name", "section", "heading", "summary"}:
            raise RuntimeError("packaged mathematical-object search index contains an invalid entry")
        if any(not isinstance(entry[key], str) or not entry[key].strip() for key in entry):
            raise RuntimeError("packaged mathematical-object search index entries must contain non-empty strings")
        name = entry["name"]
        if name in names:
            raise RuntimeError(f"duplicate mathematical-object search name: {name}")
        names.add(name)
        result.append(dict(entry))
    return tuple(result)


MATHEMATICAL_OBJECTS_REFERENCE = _load_reference_text()
MATHEMATICAL_OBJECTS_INDEX = _load_index()
_REFERENCE_LINES = MATHEMATICAL_OBJECTS_REFERENCE.splitlines()
_INDEX_BY_NAME = {entry["name"]: entry for entry in MATHEMATICAL_OBJECTS_INDEX}


def _section_text(heading: str) -> str:
    try:
        start = _REFERENCE_LINES.index(heading)
    except ValueError as exc:
        raise RuntimeError(f"mathematical-object index heading is absent from reference: {heading}") from exc
    end = len(_REFERENCE_LINES)
    for index in range(start + 1, len(_REFERENCE_LINES)):
        if _REFERENCE_LINES[index].startswith("### ") or _REFERENCE_LINES[index].startswith("## "):
            end = index
            break
    return "\n".join(_REFERENCE_LINES[start:end]).strip()


def search_mathematical_objects(name: str) -> Mapping[str, Any]:
    """Return the exact public reference section for one object type name."""

    if not isinstance(name, str) or not name.strip():
        raise ValueError("mathematical_object_search.name must be a non-empty exact object name")
    query = name.strip()
    entry = _INDEX_BY_NAME.get(query)
    if entry is None:
        return {
            "query": query,
            "matches": [],
            "available_names": [item["name"] for item in MATHEMATICAL_OBJECTS_INDEX],
        }
    result = dict(entry)
    result["content"] = _section_text(entry["heading"])
    return {"query": query, "matches": [result]}


__all__ = [
    "MATHEMATICAL_OBJECTS_INDEX",
    "MATHEMATICAL_OBJECTS_REFERENCE",
    "search_mathematical_objects",
]
