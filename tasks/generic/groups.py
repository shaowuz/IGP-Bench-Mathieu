"""Fixed permutation actions for the passport-agnostic group tasks.

Every group is pinned as literal generator image lists so a task never
depends on a CAS database being loadable.  The Mathieu generators are the GAP
4.15.1 library ``MathieuGroup(n)`` generators; J2 and PSL2(p) are the actions
pinned in IGP-working's ``engine/gap/igp_groups.g``.  ``sympy_group`` checks
the order of every action on first use, so a corrupted literal fails loudly
instead of silently weakening a verifier.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from sympy.combinatorics import Permutation as SymPermutation
from sympy.combinatorics.perm_groups import PermutationGroup as SymPermutationGroup

Images = tuple[int, ...]


@dataclass(frozen=True)
class GroupSpec:
    name: str
    degree: int
    order: int
    generators: tuple[Images, ...]
    source: str
    # [N_{Sym(degree)}(G) : G], computed in GAP 4.15.1 on 2026-09-17 with
    # Normalizer(SymmetricGroup(n), G) on the pinned generators.  When it is 1,
    # simultaneous relabeling of the points is the same equivalence as inner
    # conjugation; when it is larger, the braid-orbit verifier separates the
    # inner classes with explicit membership tests.
    sym_normalizer_index: int = 0
    # ctbllib / TomLib character-table name (M11..M24, J2, L2(p) for PSL2(p)).
    table_name: str = ""
    # Optional pinned cycle-type table ((cycle type string, element count), ...)
    # for groups registered through groups_extra.json; facts_frobenius falls
    # back to it when its own pinned table lacks the group.
    cycle_type_table: tuple[tuple[str, int], ...] | None = None

    @property
    def task_id(self) -> str:
        return "generic-" + "".join(ch.lower() if ch.isalnum() else "-" for ch in self.name).strip("-")

    def permutation_object(self, images: Images) -> dict[str, Any]:
        return {"type": "permutation", "value": {"degree": self.degree, "images": list(images)}}

    def magma_expression(self) -> str:
        gens = ", ".join(f"Sym({self.degree})![{','.join(str(i) for i in g)}]" for g in self.generators)
        return f"sub<Sym({self.degree}) | {gens}>"


_SYM_NORMALIZER_INDEX = {
    "M11": 1, "M12": 1, "M22": 2, "M23": 1, "M24": 1, "J2": 2,
    "PSL2(5)": 2, "PSL2(7)": 1, "PSL2(11)": 1, "PSL2(13)": 2, "PSL2(17)": 2,
    "PSL2(19)": 2, "PSL2(23)": 2, "PSL2(29)": 2, "PSL2(31)": 2,
}


def _spec(name: str, degree: int, order: int, source: str, *gens: list[int]) -> GroupSpec:
    for g in gens:
        if sorted(g) != list(range(1, degree + 1)):
            raise ValueError(f"{name}: generator is not a permutation of 1..{degree}")
    table = name if not name.startswith("PSL2(") else "L2(" + name[5:]
    return GroupSpec(name, degree, order, tuple(tuple(g) for g in gens), source, _SYM_NORMALIZER_INDEX[name], table)


_GAP = "GAP 4.15.1 library MathieuGroup({n}) generators"
_TOM = "IGP-working engine/gap/igp_groups.g pinned generators ({src})"

REGISTRY: dict[str, GroupSpec] = {
    spec.name: spec
    for spec in (
        _spec("M11", 11, 7920, _GAP.format(n=11),
              [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 1],
              [1, 2, 7, 10, 6, 4, 11, 3, 9, 5, 8]),
        _spec("M12", 12, 95040, _GAP.format(n=12),
              [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 12],
              [1, 2, 7, 10, 6, 4, 11, 3, 9, 5, 8, 12],
              [12, 11, 6, 8, 9, 3, 10, 4, 5, 7, 2, 1]),
        _spec("M22", 22, 443520, _GAP.format(n=22),
              [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 12],
              [4, 8, 1, 5, 9, 2, 6, 10, 3, 7, 11, 15, 19, 12, 16, 20, 13, 17, 21, 14, 18, 22],
              [21, 10, 13, 17, 19, 2, 7, 6, 18, 8, 22, 14, 4, 16, 15, 20, 3, 5, 9, 12, 1, 11]),
        _spec("M23", 23, 10200960, _GAP.format(n=23),
              [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 1],
              [1, 2, 17, 13, 4, 6, 9, 18, 3, 7, 12, 23, 14, 19, 20, 15, 10, 11, 5, 22, 16, 21, 8]),
        _spec("M24", 24, 244823040, _GAP.format(n=24),
              [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 1, 24],
              [1, 2, 17, 13, 4, 6, 9, 18, 3, 7, 12, 23, 14, 19, 20, 15, 10, 11, 5, 22, 16, 21, 8, 24],
              [24, 23, 12, 16, 18, 10, 20, 14, 21, 6, 17, 3, 22, 8, 19, 4, 11, 5, 15, 7, 9, 13, 2, 1]),
    )
}

EXTRA_REGISTRY_PATH = Path(__file__).resolve().parent / "groups_extra.json"
PRIMITIVE_LIBRARY_MAX_DEGREE = 4095


def _load_extra_registry() -> None:
    """Merge entries written by ``igpbench add-group`` (groups_extra.json).

    Entry fields: name, degree, order, generators (image lists), source,
    sym_normalizer_index (0 when unknown), table_name ("" when ctbllib has no
    table), cycle_types (optional list of [cycle type string, count]).
    """

    if not EXTRA_REGISTRY_PATH.is_file():
        return
    try:
        entries = json.loads(EXTRA_REGISTRY_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{EXTRA_REGISTRY_PATH}: invalid JSON: {exc}") from exc
    for entry in entries:
        name = entry["name"]
        if name in REGISTRY:
            continue
        gens = [list(map(int, g)) for g in entry["generators"]]
        for g in gens:
            if sorted(g) != list(range(1, int(entry["degree"]) + 1)):
                raise RuntimeError(f"{name}: generator is not a permutation of 1..{entry['degree']}")
        table = entry.get("cycle_types")
        REGISTRY[name] = GroupSpec(
            name, int(entry["degree"]), int(entry["order"]), tuple(tuple(g) for g in gens), str(entry.get("source", "groups_extra.json")),
            int(entry.get("sym_normalizer_index", 0)), str(entry.get("table_name", "")),
            tuple((str(ct), int(n)) for ct, n in table) if table else None,
        )


_load_extra_registry()

SUPPORTED_GROUPS: tuple[str, ...] = tuple(REGISTRY)


def group_spec(name: str) -> GroupSpec:
    key = name.strip()
    if key not in REGISTRY:
        upper = key.upper().replace(" ", "")
        for candidate in REGISTRY:
            if candidate.upper() == upper:
                return REGISTRY[candidate]
        raise KeyError(f"unsupported group {name!r}; supported: {', '.join(SUPPORTED_GROUPS)}")
    return REGISTRY[key]


def sympy_permutation(images: Images, degree: int) -> SymPermutation:
    return SymPermutation([image - 1 for image in images], size=degree)


@lru_cache(maxsize=None)
def sympy_group(name: str) -> SymPermutationGroup:
    """The pinned action as a SymPy group, with its order checked once."""

    spec = group_spec(name)
    group = SymPermutationGroup([sympy_permutation(g, spec.degree) for g in spec.generators])
    if group.order() != spec.order:
        raise RuntimeError(f"{spec.name}: pinned generators have order {group.order()}, expected {spec.order}")
    return group


__all__ = ["GroupSpec", "REGISTRY", "SUPPORTED_GROUPS", "group_spec", "sympy_group", "sympy_permutation"]
