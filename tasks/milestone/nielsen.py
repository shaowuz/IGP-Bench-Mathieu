"""Full enumeration of an inner Nielsen class with braid-orbit invariants. Owner: package N.

Interface (fixed by the foundation):

``enumerate_nielsen_class(seed, spec, cap) -> NielsenTable`` where ``seed``
is a product-one generating tuple (image vectors) whose class vector C is
read off the tuple, and the result is a JSON-serialisable mapping::

    {"orbits": [{"representative": [[...], ...], "size": int,
                 "reduced_curve": {"degree": d, "genus": g, "cusp_widths": [...],
                                   "elliptic_2": e2, "elliptic_3": e3} | None}],
     "total_inner_classes": int, "complete": bool, "cap": int,
     "class_vector": [...], "method": str}

Every unordered braid orbit of Ni^in(C) appears exactly once; ``size`` is
the number of ordered inner classes in the orbit (as ``braid_orbit`` counts
them); ``reduced_curve`` is filled for r = 4 with ``tasks.generic.hurwitz``;
``complete`` is False when the enumeration hit ``cap`` (then the orbits
listed are a subset).  Raise nothing on well-formed input; raise
``NielsenUnsupported`` when GAP is unavailable or the class is too large.

Definitions and counting conventions (package G relies on these)
-----------------------------------------------------------------

Let g = (g_1, ..., g_r) be the seed (r >= 3, product one, generating), let
H = <g_1, ..., g_r> be the group it generates in the seed's own labeling of
the points (GAP: ``Group(seed)``; its order is checked against
``spec.order``), and let C_i = g_i^H be the H-conjugacy class of g_i
(GAP: ``ConjugacyClass(H, g_i)``).  The ordered class vector is
C = (C_1, ..., C_r); positions i, j carry the same class exactly when
``class_vector[i]["class_id"] == class_vector[j]["class_id"]``.

* Ni(C) = {(x_1, ..., x_r) : x_i in C_i, x_1 ... x_r = 1, <x_1, ..., x_r> = H}
  is the ordered Nielsen class for the *fixed ordering* of the seed.
* Ni^in(C) = Ni(C) / H is its quotient by simultaneous conjugation by H
  (inner classes).  Because the entries generate H, the stabiliser of every
  tuple is the centre Z(H), so every H-orbit on Ni(C) has |H| / |Z(H)|
  elements.
* ``total_inner_classes`` = |Ni^in(C)| for the fixed ordering.  It is
  computed as the number of orbits of C_H(g_a) on the set
  E = {x in Ni(C) : x_a = g_a}, where a = ``fixed_position`` is the position
  of a largest class (the first one in case of ties).  Every H-orbit on
  Ni(C) meets E in exactly one C_H(g_a)-orbit, so this is exact; the
  consistency check |E| * |Z(H)| = |Ni^in(C)| * |C_H(g_a)| is enforced.
* ``orderings`` = r! / prod_k m_k! is the number of distinct ordered class
  vectors obtained by permuting the positions of C, where m_k are the
  multiplicities of the distinct classes among C_1, ..., C_r.
* A braid orbit is an orbit of the Hurwitz braid group H_r = <Q_1, ..., Q_{r-1}>
  acting by ``tasks.generic.verifier._hurwitz_move`` on inner classes of
  tuples in *all* orderings of C.  Every orbit's ``size`` is the number of
  inner classes it contains over all orderings, exactly as
  ``tasks.generic.verifier.braid_orbit`` counts them.  The braid group maps
  the inner classes in one ordering bijectively onto those in any other,
  so each orbit contains ``size / orderings`` inner classes of the fixed
  ordering (recorded as ``fixed_ordering_classes``), every orbit meets the
  fixed ordering, and
  ``total_over_orderings`` = sum of sizes = ``total_inner_classes`` * ``orderings``.
  Both identities are enforced; a violation raises ``NielsenUnsupported``
  with the message "consistency check failed".
* ``orbit_sha256`` is ``braid_orbit_digest(representative)`` of
  ``tasks.generic.verifier``, the digest the generic braid-orbit checkpoint
  reports, so a checkpoint-1 witness is matched to its orbit by digest.
  The orbit containing the seed is listed first, with the seed itself as
  ``representative`` and ``contains_seed`` True; the other orbits use their
  first enumerated inner-class representative (in the seed's labeling).
* ``reduced_curve`` (r = 4 only, else None): ``tasks.generic.hurwitz.reduced_curve``
  on the orbit, restricted to ``degree`` (degree of O / Q'' over the j-line),
  ``genus``, ``cusp_widths`` (cycle lengths of gamma_inf = Q_2, descending),
  ``elliptic_2`` (fixed points of gamma_1728 = Q_1 Q_2 Q_3, the elliptic
  points of order 2), ``elliptic_3`` (fixed points of gamma_0 = Q_1 Q_2, the
  elliptic points of order 3).  If ``reduced_curve`` raises (a braid
  relation fails on O / Q''), the field is None and ``reduced_curve_error``
  holds the message.
* ``cap`` bounds the number of *candidate tuples*
  prod_{i not in {a, b}} |C_i| that the GAP enumeration would visit, where
  b = ``determined_position`` is the position of a largest class other than
  a (its entry is determined by the product-one relation).  When the
  candidate count exceeds ``cap`` the function raises
  ``NielsenUnsupported`` before enumerating, so a returned table always has
  ``complete`` True unless a braid orbit exceeds ``IGPBENCH_ORBIT_CAP``
  (``verifier.braid_orbit``'s cap): then the orbits found so far are
  returned with ``complete`` False and ``reason`` set;
  ``total_inner_classes`` is still exact in that case.

Algorithm (GAP part, one script per call, memoized by ``run_gap``): fix
x_a = g_a; run the free entries x_i (i not in {a, b}) over g_i^t for t in
``RightTransversal(H, Centralizer(H, g_i))`` (each conjugate exactly once);
set x_b by the product-one relation (the verifier's convention is
g_1 o ... o g_r = id with (g o h)(i) = g(h(i)); in GAP's left-to-right
product this reads x_r * ... * x_1 = 1, so
x_b = (x_{b-1} * ... * x_1 * x_r * ... * x_{b+1})^-1), keep it when its cycle
structure matches g_b and (when H has several classes of that cycle
structure) ``x_b in C_b``; keep the tuple when ``Size(Group(tuple)) = |H|``;
merge C_H(g_a)-conjugates (orbit closure under the centralizer's
generators) and print one representative per inner class.  This is the N4
enumeration pattern of ``tasks.generic.facts_gap_maxes``.  The Python part
canonicalises every representative with
``tasks.generic.verifier._canonical_labeling``, closes braid orbits with
``tasks.generic.hurwitz._BraidOrbit`` (the indexed form of
``verifier.braid_orbit``; a membership test in H separates inner classes
inside one relabeling class when ``spec.sym_normalizer_index != 1``) and
marks the representatives an orbit contains.
"""

from __future__ import annotations

import copy
import json
import os
from math import factorial
from typing import Any, Mapping, Sequence

from igpbench import VerificationStatus
from tasks import common_verifier as common
from tasks.generic.groups import GroupSpec
from tasks.generic.hurwitz import _BraidOrbit, reduced_curve
from tasks.generic.verifier import Perm, _canonical_labeling, _cycle_type, _element_order, braid_orbit_digest

DEFAULT_NIELSEN_CAP = 2_000_000
ENV_CAP = "IGPBENCH_NIELSEN_CAP"

METHOD = (
    "GAP: H = Group(seed), C_i = ConjugacyClass(H, g_i); x_a = g_a fixed at a largest class, "
    "x_b at the largest remaining class determined by the product-one relation and tested for membership in C_b, "
    "the other entries over right transversals of their centralizers; generating tuples (Size(Group) = |H|) "
    "modulo C_H(g_a) give the inner classes of the fixed ordering; braid orbits over all orderings by "
    "tasks.generic.verifier.braid_orbit / tasks.generic.hurwitz._BraidOrbit; reduced curve (r = 4) by "
    "tasks.generic.hurwitz.reduced_curve"
)

_TABLE_CACHE: dict[str, dict[str, Any]] = {}


class NielsenUnsupported(RuntimeError):
    """The enumeration is not available (no GAP) or exceeds the cap."""


def clear_cache() -> None:
    _TABLE_CACHE.clear()


def resolve_cap(cap: int | None = None) -> int:
    """``cap`` if given, else ``IGPBENCH_NIELSEN_CAP``, else ``DEFAULT_NIELSEN_CAP``; always >= 1."""

    if cap is None:
        raw = os.environ.get(ENV_CAP, "").strip()
        try:
            cap = int(raw) if raw else DEFAULT_NIELSEN_CAP
        except ValueError:
            cap = DEFAULT_NIELSEN_CAP
    return max(1, int(cap))


# --------------------------------------------------------------------------
# GAP enumeration of E = {x in Ni(C) : x_a = g_a} modulo C_H(g_a)
# --------------------------------------------------------------------------

_SCRIPT = r'''
SetPrintFormattingStatus("*stdout*", false);;
IGPBENCH_Unsupported := function(msg)
  Print("IGPBENCH_DATA:{\"error\":\"", msg, "\"}\n");
  Print("IGPBENCH_RESULT:UNSUPPORTED\n");
end;;
IGPBENCH_Nielsen := function(gens, degree, order, cap)
  local seed, H, r, cls, sizes, distinct, ids, i, j, a, b, free, cand, centre, cent, centGens,
        transversals, cycB, sameCycle, tuple, found, generating, inner, seen, recurse;
  seed := List(gens, PermList);
  H := Group(seed);
  if Size(H) <> order then
    IGPBENCH_Unsupported(Concatenation("seed generates a group of order ", String(Size(H)), ", not ", String(order)));
    return;
  fi;
  r := Length(seed);
  if Product(Reversed(seed)) <> One(H) then
    IGPBENCH_Unsupported("seed is not product one (g_1 o ... o g_r = id in the verifier's convention)");
    return;
  fi;
  cls := List(seed, g -> ConjugacyClass(H, g));
  sizes := List(cls, Size);
  distinct := []; ids := [];
  for i in [1..r] do
    j := First([1..Length(distinct)], k -> seed[i] in cls[distinct[k]]);
    if j = fail then Add(distinct, i); Add(ids, Length(distinct)); else Add(ids, j); fi;
  od;
  a := 1;
  for i in [2..r] do if sizes[i] > sizes[a] then a := i; fi; od;
  b := First([1..r], i -> i <> a);
  for i in [1..r] do if i <> a and sizes[i] > sizes[b] then b := i; fi; od;
  free := Filtered([1..r], i -> i <> a and i <> b);
  cand := Product(sizes{free});
  Print("IGPBENCH_DATA:{\"class_sizes\":", String(sizes), ",\"class_ids\":", String(ids),
        ",\"fixed_position\":", a, ",\"determined_position\":", b, ",\"candidates\":", cand,
        ",\"group_order\":", Size(H), "}\n");
  if cand > cap then
    IGPBENCH_Unsupported(Concatenation("candidate tuples ", String(cand), " exceed the Nielsen cap ", String(cap)));
    return;
  fi;
  centre := Size(Centre(H));
  cent := Centralizer(H, seed[a]);
  centGens := GeneratorsOfGroup(cent);
  cycB := CycleStructurePerm(seed[b]);
  sameCycle := Number(ConjugacyClasses(H), c -> CycleStructurePerm(Representative(c)) = cycB);
  transversals := List(free, i -> RightTransversal(H, Centralizer(H, seed[i])));
  found := 0; generating := 0; inner := []; seen := [];
  tuple := ShallowCopy(seed);
  recurse := function(k)
    local g, h, i, t, s, orbit, x, y, c;
    if k > Length(free) then
      h := One(H);
      for i in Concatenation(Reversed([1..b-1]), Reversed([b+1..r])) do h := h * tuple[i]; od;
      g := h^-1;
      if CycleStructurePerm(g) <> cycB then return; fi;
      if sameCycle > 1 and not g in cls[b] then return; fi;
      found := found + 1;
      tuple[b] := g;
      if Size(Group(tuple)) <> order then return; fi;
      generating := generating + 1;
      s := ShallowCopy(tuple);
      if s in seen then return; fi;
      Add(inner, s);
      orbit := [s]; AddSet(seen, s);
      for x in orbit do
        for c in centGens do
          y := List(x, p -> p^c);
          if not y in seen then AddSet(seen, y); Add(orbit, y); fi;
        od;
      od;
      return;
    fi;
    for t in transversals[k] do
      tuple[free[k]] := seed[free[k]]^t;
      recurse(k+1);
    od;
  end;
  recurse(1);
  if generating * centre <> Length(inner) * Size(cent) then
    IGPBENCH_Unsupported(Concatenation("consistency check failed: ", String(generating), " generating tuples, ",
        String(Length(inner)), " inner classes, centralizer ", String(Size(cent)), ", centre ", String(centre)));
    return;
  fi;
  Print("IGPBENCH_DATA:{\"centre_order\":", centre, ",\"centralizer_order\":", Size(cent),
        ",\"product_one_with_fixed_entry\":", found, ",\"generating_with_fixed_entry\":", generating,
        ",\"inner_classes\":", String(List(inner, t -> List(t, g -> ListPerm(g, degree)))), "}\n");
  Print("IGPBENCH_RESULT:VERIFIED\n");
end;;
IGPBENCH_Nielsen(%s, %d, %d, %d);
'''


def nielsen_script(seed: Sequence[Perm], spec: GroupSpec, cap: int) -> str:
    gens = "[" + ", ".join("[" + ", ".join(str(i) for i in g) + "]" for g in seed) + "]"
    return _SCRIPT % (gens, spec.degree, spec.order, cap)


def _run_enumeration(seed: Sequence[Perm], spec: GroupSpec, cap: int) -> dict[str, Any]:
    if not common.gap_available():
        raise NielsenUnsupported("GAP is unavailable; set IGPBENCH_GAP to a working executable")
    result = common.run_gap(nielsen_script(seed, spec, cap), label=f"nielsen-{spec.table_name or spec.name}")
    payload: dict[str, Any] = {}
    for item in result.data:
        if isinstance(item, Mapping):
            payload.update(item)
    error = payload.pop("error", None)
    if result.status != VerificationStatus.VERIFIED or "inner_classes" not in payload:
        raise NielsenUnsupported(str(error or result.message or "GAP did not return the Nielsen class"))
    return payload


def inner_class_representatives(seed: Sequence[Perm], spec: GroupSpec, cap: int | None = None) -> dict[str, Any]:
    """Every inner class of Ni^in(C) for the seed's fixed ordering, one representative each.

    Returns ``{"representatives": [tuple of image vectors, ...], "class_ids",
    "class_sizes", "candidates", "centralizer_order", "centre_order",
    "generating_with_fixed_entry", "product_one_with_fixed_entry", "cap"}``
    straight from the GAP enumeration of ``enumerate_nielsen_class`` (same
    conventions, same cap), without the braid-orbit decomposition.  The
    representatives are in the seed's own labeling of the points and every
    one generates the group.  Raises ``NielsenUnsupported`` as the full
    enumeration does.  Used by ``tasks/open/census.py`` (real structures).
    """

    perms = tuple(tuple(int(i) for i in p) for p in seed)
    if len(perms) < 3:
        raise NielsenUnsupported("a branch-cycle tuple needs at least 3 entries")
    if any(len(p) != spec.degree for p in perms):
        raise NielsenUnsupported(f"seed entries must be image vectors of degree {spec.degree}")
    bound = resolve_cap(cap)
    key = json.dumps(["inner", spec.name, bound, [list(p) for p in perms]], separators=(",", ":"))
    cached = _TABLE_CACHE.get(key)
    if cached is not None:
        return copy.deepcopy(cached)
    data = _run_enumeration(perms, spec, bound)
    table = {
        "representatives": [tuple(tuple(int(i) for i in p) for p in t) for t in data["inner_classes"]],
        "class_ids": [int(c) for c in data["class_ids"]],
        "class_sizes": [int(s) for s in data["class_sizes"]],
        "candidates": int(data["candidates"]),
        "centralizer_order": int(data["centralizer_order"]),
        "centre_order": int(data["centre_order"]),
        "generating_with_fixed_entry": int(data["generating_with_fixed_entry"]),
        "product_one_with_fixed_entry": int(data["product_one_with_fixed_entry"]),
        "cap": bound,
    }
    _TABLE_CACHE[key] = copy.deepcopy(table)
    return table


# --------------------------------------------------------------------------
# braid orbits
# --------------------------------------------------------------------------

def _orderings(class_ids: Sequence[int]) -> int:
    count = factorial(len(class_ids))
    for cid in set(class_ids):
        count //= factorial(sum(1 for c in class_ids if c == cid))
    return count


def _curve_summary(orbit: _BraidOrbit) -> tuple[dict[str, Any] | None, str | None]:
    try:
        curve = reduced_curve(orbit)
    except RuntimeError as exc:
        return None, str(exc)
    return {
        "degree": int(curve["degree"]),
        "genus": int(curve["genus"]),
        "cusp_widths": [int(w) for w in curve["cusp_widths"]],
        "elliptic_2": int(curve["cycles_over_1728"].get("1", 0)),
        "elliptic_3": int(curve["cycles_over_0"].get("1", 0)),
    }, None


def _decompose(seed: tuple[Perm, ...], reps: list[tuple[Perm, ...]], spec: GroupSpec, orderings: int) -> tuple[list[dict[str, Any]], str | None]:
    """Braid orbits covering every fixed-ordering inner class; ``(orbits, reason)`` with reason set on an orbit-cap hit."""

    degree = spec.degree
    forms: dict[tuple[Perm, ...], list[int]] = {}
    for j, rep in enumerate(reps):
        form, _pi = _canonical_labeling(rep, degree)
        forms.setdefault(form, []).append(j)
    visited = [False] * len(reps)
    orbits: list[dict[str, Any]] = []

    def close(start: tuple[Perm, ...], contains_seed: bool) -> str | None:
        try:
            orbit = _BraidOrbit(start, spec)
            count, digest = braid_orbit_digest(start, spec)
        except OverflowError as exc:
            return f"braid orbit exceeds the evaluator cap of {exc.args[0]} inner classes (IGPBENCH_ORBIT_CAP)"
        hits = 0
        for form in orbit.classes:
            for j in forms.get(form, ()):
                if not visited[j] and orbit.index(reps[j]) is not None:
                    visited[j] = True
                    hits += 1
        if orbit.size != count or orbit.size % orderings or hits != orbit.size // orderings:
            raise NielsenUnsupported(
                f"consistency check failed: orbit of {orbit.size} inner classes ({count} by braid_orbit) over {orderings} orderings "
                f"meets the fixed ordering in {hits} enumerated inner classes"
            )
        entry: dict[str, Any] = {
            "representative": [list(p) for p in start],
            "size": orbit.size,
            "fixed_ordering_classes": hits,
            "relabeling_classes": orbit.relabeling_classes,
            "orbit_sha256": digest,
            "contains_seed": contains_seed,
            "reduced_curve": None,
        }
        if len(start) == 4:
            curve, error = _curve_summary(orbit)
            entry["reduced_curve"] = curve
            if error is not None:
                entry["reduced_curve_error"] = error
        orbits.append(entry)
        return None

    # the seed's own orbit first, then the enumerated representatives in order
    reason = close(seed, True)
    for j, rep in enumerate(reps):
        if reason is not None:
            break
        if not visited[j]:
            reason = close(rep, False)
    return orbits, reason


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------

def enumerate_nielsen_class(seed: Sequence[Perm], spec: GroupSpec, cap: int | None = None) -> dict[str, Any]:
    """The NielsenTable of the seed's ordered class vector; see the module docstring for the conventions."""

    perms = tuple(tuple(int(i) for i in p) for p in seed)
    if len(perms) < 3:
        raise NielsenUnsupported("a branch-cycle tuple needs at least 3 entries")
    if any(len(p) != spec.degree for p in perms):
        raise NielsenUnsupported(f"seed entries must be image vectors of degree {spec.degree}")
    bound = resolve_cap(cap)
    key = json.dumps([spec.name, bound, [list(p) for p in perms]], separators=(",", ":"))
    cached = _TABLE_CACHE.get(key)
    if cached is not None:
        return copy.deepcopy(cached)

    data = _run_enumeration(perms, spec, bound)
    reps = [tuple(tuple(int(i) for i in p) for p in t) for t in data["inner_classes"]]
    class_ids = [int(c) for c in data["class_ids"]]
    orderings = _orderings(class_ids)
    total = len(reps)
    orbits, reason = _decompose(perms, reps, spec, orderings)
    complete = reason is None
    total_over_orderings = sum(o["size"] for o in orbits)
    if complete and total_over_orderings != total * orderings:
        raise NielsenUnsupported(
            f"consistency check failed: orbit sizes sum to {total_over_orderings}, expected {total} inner classes x {orderings} orderings"
        )
    cycle_types = [_cycle_type(p) for p in perms]
    table: dict[str, Any] = {
        "orbits": orbits,
        "total_inner_classes": total,
        "total_over_orderings": total_over_orderings,
        "orderings": orderings,
        "complete": complete,
        "cap": bound,
        "class_vector": [
            {
                "position": i + 1,
                "cycle_type": list(ct),
                "order": _element_order(ct),
                "class_size": int(data["class_sizes"][i]),
                "class_id": class_ids[i],
            }
            for i, ct in enumerate(cycle_types)
        ],
        "group": spec.name,
        "degree": spec.degree,
        "group_order": int(data["group_order"]),
        "tuple_length": len(perms),
        "fixed_position": int(data["fixed_position"]),
        "determined_position": int(data["determined_position"]),
        "candidates": int(data["candidates"]),
        "centralizer_order": int(data["centralizer_order"]),
        "centre_order": int(data["centre_order"]),
        "product_one_with_fixed_entry": int(data["product_one_with_fixed_entry"]),
        "generating_with_fixed_entry": int(data["generating_with_fixed_entry"]),
        "equivalence": "inner conjugation (conjugation by the generated group)",
        "method": METHOD,
    }
    if reason is not None:
        table["reason"] = reason
    _TABLE_CACHE[key] = copy.deepcopy(table)
    return table


__all__ = [
    "DEFAULT_NIELSEN_CAP", "ENV_CAP", "METHOD", "NielsenUnsupported", "clear_cache",
    "enumerate_nielsen_class", "inner_class_representatives", "nielsen_script", "resolve_cap",
]
