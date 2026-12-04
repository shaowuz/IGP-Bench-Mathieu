"""Route ledger: the class vectors the literature used per group, and matching.

The ledger ``tasks/routes/routes.json`` is built by ``tools/build_routes.py``
from the team's tuple sheet (provenance: ``tasks/routes/README.md``).  One
*route* is one generating tuple's class vector, in the group G itself or in
an almost simple overgroup (``ambient``, e.g. ``Aut(M12)``).  The ledger is
evaluator-side data: agents are told that published routes earn credit, not
which ones.

Matching (``match_class_vector``).  The class vector of a submitted tuple is
the multiset of ctbllib class names of its entries, identified as fact T1
does (``tasks/generic/facts_gap_classes.py``) and therefore canonical only
up to the table automorphism group of the ctbllib table (the class
permutations induced by Aut(G) and by Galois conjugation).  A route matches
when some image of the multiset under that group can be paired one-to-one
with the route's entries so that every class name is one of the
alternatives of the route's label; a fused label such as ``23AB`` admits
``23A`` and ``23B``, and the order of the entries is ignored.  Without table
automorphisms the multiset itself is compared.

Ambient routes.  A tuple in an overgroup cannot be submitted on the task for
G (the registered action is G's), so an ``ambient`` route is compared
literally: it matches a tuple of G only when the identified G-class names
coincide with the labels the sheet wrote for the overgroup's table.  When
the overgroup is itself a registered group (``ambient_group``, e.g.
``M12.2`` for ``Aut(M12)``), the route is also returned by
``routes_for(ambient_group)`` and then matches tuples of that group
directly, since its labels are class names of that group's table.
"""

from __future__ import annotations

import json
import os
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA = "igpbench.routes/1"
LEDGER_PATH = Path(__file__).resolve().parents[1] / "tasks" / "routes" / "routes.json"
ORBIT_CAP = 20000


class RoutesError(RuntimeError):
    """The ledger file is missing or malformed."""


@dataclass(frozen=True)
class Route:
    id: str
    group: str
    sheet_group: str
    registered: bool
    class_vector: tuple[str, ...]
    class_alternatives: tuple[tuple[str, ...], ...]
    fused_labels: tuple[str, ...]
    ambient: str | None
    ambient_group: str | None
    note: str | None
    r: int
    route_type: str
    sources: tuple[str, ...]
    flags: tuple[str, ...]
    needs_review: bool
    steps: tuple[str, ...]
    rigidity: bool
    family: str | None
    parameters: Mapping[str, int]
    sheet_text: str

    def summary(self) -> dict[str, Any]:
        """The JSON-serialisable description recorded as fact evidence."""

        return {
            "id": self.id,
            "group": self.group,
            "class_vector": list(self.class_vector),
            "ambient": self.ambient,
            "ambient_group": self.ambient_group,
            "r": self.r,
            "route_type": self.route_type,
            "sources": list(self.sources),
            "flags": list(self.flags),
            "needs_review": self.needs_review,
            "rigidity": self.rigidity,
        }


@dataclass(frozen=True)
class Ledger:
    path: Path
    schema: str
    generated: str
    sources: Mapping[str, Mapping[str, str]]
    routes: tuple[Route, ...]

    def for_group(self, group: str, *, include_ambient_group: bool = True) -> tuple[Route, ...]:
        """Routes recorded for ``group`` (registry name, case-insensitive).

        With ``include_ambient_group`` the routes whose overgroup is the
        registered group ``group`` are appended: their labels are class names
        of that group's table.
        """

        name = _normalize(group)
        own = [route for route in self.routes if _normalize(route.group) == name]
        if include_ambient_group:
            own += [
                route for route in self.routes
                if route.ambient_group is not None and _normalize(route.ambient_group) == name and _normalize(route.group) != name
            ]
        return tuple(own)

    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for route in self.routes:
            counts[route.group] = counts.get(route.group, 0) + 1
        return counts


def _normalize(name: str) -> str:
    return "".join(name.split()).upper()


def _route_from_dict(data: Mapping[str, Any]) -> Route:
    try:
        alternatives = tuple(tuple(str(item).lower() for item in entry) for entry in data["class_alternatives"])
        return Route(
            id=str(data["id"]),
            group=str(data["group"]),
            sheet_group=str(data.get("sheet_group") or data["group"]),
            registered=bool(data["registered"]),
            class_vector=tuple(str(item) for item in data["class_vector"]),
            class_alternatives=alternatives,
            fused_labels=tuple(str(item) for item in data.get("fused_labels") or ()),
            ambient=(None if data.get("ambient") is None else str(data["ambient"])),
            ambient_group=(None if data.get("ambient_group") is None else str(data["ambient_group"])),
            note=(None if data.get("note") is None else str(data["note"])),
            r=int(data["r"]),
            route_type=str(data["route_type"]),
            sources=tuple(str(item) for item in data.get("sources") or ()),
            flags=tuple(str(item) for item in data.get("flags") or ()),
            needs_review=bool(data.get("needs_review", False)),
            steps=tuple(str(item) for item in data.get("steps") or ()),
            rigidity=bool(data.get("rigidity", False)),
            family=(None if data.get("family") is None else str(data["family"])),
            parameters={str(k): int(v) for k, v in (data.get("parameters") or {}).items()},
            sheet_text=str(data.get("sheet_text") or ""),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise RoutesError(f"malformed route entry {data.get('id', '?')!r}: {exc}") from exc


def _ledger_path(path: str | Path | None) -> Path:
    if path is not None:
        return Path(path)
    override = os.environ.get("IGPBENCH_ROUTES")
    return Path(override) if override else LEDGER_PATH


@lru_cache(maxsize=None)
def _load(path: Path) -> Ledger:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RoutesError(f"route ledger {path} cannot be read: {exc}") from exc
    except ValueError as exc:
        raise RoutesError(f"route ledger {path} is not valid JSON: {exc}") from exc
    if not isinstance(data, Mapping) or data.get("schema") != SCHEMA:
        raise RoutesError(f"route ledger {path} does not declare schema {SCHEMA!r}")
    routes = tuple(_route_from_dict(item) for item in data.get("routes") or ())
    ids = [route.id for route in routes]
    if len(ids) != len(set(ids)):
        raise RoutesError(f"route ledger {path} has duplicate route ids")
    for route in routes:
        if len(route.class_alternatives) != route.r or len(route.class_vector) != route.r:
            raise RoutesError(f"route {route.id}: class vector length differs from r = {route.r}")
    return Ledger(
        path=path,
        schema=str(data["schema"]),
        generated=str(data.get("generated") or ""),
        sources={str(k): dict(v) for k, v in (data.get("sources") or {}).items()},
        routes=routes,
    )


def load_ledger(path: str | Path | None = None) -> Ledger:
    """The ledger at ``path`` (default ``tasks/routes/routes.json`` or ``$IGPBENCH_ROUTES``), cached per path."""

    return _load(_ledger_path(path).resolve())


def load_routes(path: str | Path | None = None) -> tuple[Route, ...]:
    return load_ledger(path).routes


def routes_for(group: str, *, include_ambient_group: bool = True, path: str | Path | None = None) -> tuple[Route, ...]:
    """Routes recorded for a registry group name (see ``Ledger.for_group``)."""

    return load_ledger(path).for_group(group, include_ambient_group=include_ambient_group)


# --------------------------------------------------------------------------
# matching
# --------------------------------------------------------------------------

def _multiset_orbit(
    vector: tuple[str, ...],
    class_names: Sequence[str] | None,
    automorphisms: Iterable[Sequence[int]] | None,
) -> list[tuple[str, ...]]:
    """Images of the sorted class-name multiset under the group generated by ``automorphisms``.

    ``automorphisms`` are permutations of the positions of ``class_names``
    written as 1-based image lists (GAP ``ListPerm``), as the class
    identification of ``facts_gap_classes`` emits them.  Names outside
    ``class_names`` are left fixed.  The enumeration stops at ``ORBIT_CAP``
    images (the table automorphism groups in use are far smaller).
    """

    start = tuple(sorted(vector))
    if not class_names or not automorphisms:
        return [start]
    names = [str(name).lower() for name in class_names]
    index = {name: position for position, name in enumerate(names)}
    generators: list[list[int]] = []
    for generator in automorphisms:
        images = [int(item) for item in generator]
        if len(images) < len(names):
            images += list(range(len(images) + 1, len(names) + 1))
        generators.append(images)

    def apply(generator: list[int], item: tuple[str, ...]) -> tuple[str, ...]:
        moved = []
        for name in item:
            position = index.get(name)
            if position is None or position >= len(generator):
                moved.append(name)
            else:
                moved.append(names[generator[position] - 1])
        return tuple(sorted(moved))

    seen = {start}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        for generator in generators:
            image = apply(generator, current)
            if image not in seen:
                if len(seen) >= ORBIT_CAP:
                    return sorted(seen)
                seen.add(image)
                queue.append(image)
    return sorted(seen)


def _assignable(vector: Sequence[str], alternatives: Sequence[Sequence[str]]) -> bool:
    """Whether the entries of ``vector`` can be paired one-to-one with the route entries (bipartite matching)."""

    if len(vector) != len(alternatives):
        return False
    allowed = [[name in alternatives[j] for j in range(len(alternatives))] for name in vector]
    match_of: list[int | None] = [None] * len(alternatives)

    def augment(i: int, visited: set[int]) -> bool:
        for j in range(len(alternatives)):
            if not allowed[i][j] or j in visited:
                continue
            visited.add(j)
            if match_of[j] is None or augment(match_of[j], visited):
                match_of[j] = i
                return True
        return False

    return all(augment(i, set()) for i in range(len(vector)))


def match_class_vector(
    group: str,
    labels: Sequence[str],
    *,
    class_names: Sequence[str] | None = None,
    automorphisms: Iterable[Sequence[int]] | None = None,
    routes: Sequence[Route] | None = None,
    path: str | Path | None = None,
) -> list[Route]:
    """The ledger routes of ``group`` that the class vector ``labels`` lies on.

    ``labels`` are ctbllib class names (case-insensitive) of the submitted
    tuple's entries, in any order.  ``class_names`` and ``automorphisms``
    describe the table automorphism group under which the identification is
    canonical (see the module docstring); ``routes`` restricts the candidates
    (default: ``routes_for(group)``).
    """

    vector = tuple(sorted(str(label).strip().lower() for label in labels))
    if not vector:
        return []
    candidates = list(routes) if routes is not None else list(routes_for(group, path=path))
    candidates = [route for route in candidates if route.r == len(vector)]
    if not candidates:
        return []
    orbit = _multiset_orbit(vector, class_names, automorphisms)
    matched: list[Route] = []
    for route in candidates:
        if any(_assignable(image, route.class_alternatives) for image in orbit):
            matched.append(route)
    return matched


__all__ = [
    "LEDGER_PATH", "Ledger", "Route", "RoutesError", "SCHEMA",
    "load_ledger", "load_routes", "match_class_vector", "routes_for",
]
