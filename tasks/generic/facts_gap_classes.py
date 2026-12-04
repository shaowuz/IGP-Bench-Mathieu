"""Conjugacy-class identification and kappa-closure through GAP. Owner: agent B1.

Interface (fixed by the rubric foundation, do not change):

- ``OWNED_FACTS``: the fact ids this module may emit (see ``igpbench/rubric.py``).
- ``make_extractors(spec) -> tuple[FactExtractor, ...]``: extractors receive a
  canonicalized tagged object (``igpbench.objects.canonicalize_object``) and
  return a sequence of ``igpbench.rubric.Fact`` whose ids are in
  ``OWNED_FACTS``.  An extractor must return ``()`` for objects it does not
  apply to, must never raise for a well-formed object, and must report
  ``status="unsupported"`` (not an exception) when a tool is missing or a
  cap is exceeded.  Evidence is a JSON-serialisable mapping naming the
  numbers the decision used.

Facts
-----

T1  declared ``class_labels`` of a ``structured_json{permutations, class_labels}``
    object equal the identified classes up to a table automorphism.
T4  the class vector (C_1, ..., C_r) of the tuple is kappa-closed: for every
    k coprime to N = lcm(ord g_i), the multiset {C_i^k} equals {C_i}.
O5  the braid orbit is kappa-closed in the following sense.  Let O be the
    braid orbit of the tuple modulo inner conjugation (``verifier.braid_orbit``
    equivalence) and S(O) the multiset of ordered class vectors
    (cl g_1, ..., cl g_r) over the inner classes of O.  O5 is verified iff for
    every k coprime to N the position-preserving map (C_i)_i -> (C_i^k)_i
    sends S(O) onto S(O).  Relation to T4: a Hurwitz move sigma_i replaces
    (g_i, g_{i+1}) by (g_i g_{i+1} g_i^-1, g_i), so it swaps the classes in
    positions i and i+1; S(O) is therefore closed under every reordering of
    positions, and O5 is equivalent to T4 for the seed.  O5 recomputes the
    statement on every orbit representative (an independent identification of
    each entry), it does not decide the Galois action on the set of braid
    orbits of Ni(C)^in when there are several (see docs/notes/NOTES-B1.md).
N3  negative statement ``structured_json{statement: "N3", class_labels}`` with
    ctbllib class names: verified iff that class vector is not kappa-closed
    (so no regular realization over Q(T) has this branch passport, by the
    branch cycle lemma), refuted iff it is closed.

Class identification
--------------------

One GAP script per tuple object: the pinned generators build G; a tuple
submitted in its own labeling of the points is identified inside the group
H it generates (Sym(n)-conjugate to G by the verifier's recognition, so the
classes, power maps and table matching are the same; the conjugator search
``RepresentativeAction(SymmetricGroup(n), H, G)`` used before 2026-09-25
took hours at degree 73), every entry (and every orbit entry for O5) is
placed into a class of ``ConjugacyClasses(G)`` with GAP's conjugacy test
(cycle type as a pre-filter), and the classes of G are matched
to the ctbllib table by ``CompatibleConjugacyClasses(G, ccl, tbl)`` (class
invariants: element orders, class sizes, power maps; seconds even for
groups of order 10^7), falling back to
``TransformingPermutationsCharacterTables(CharacterTable(G), tbl)`` (the
character table of G by Dixon-Schneider) when the invariants do not identify
the classes uniquely up to table automorphisms.  Either matching is canonical
only up to the table automorphism group of ``tbl``
(``AutomorphismsOfTable``), which contains the class permutations induced by
Aut(G) and by Galois conjugation; for Galois-conjugate classes not fused by
Aut(G) (M11: 8a/8b, 11a/11b) the ATLAS names are conventions tied to the
printed character values, so no finer identification of an abstract element
exists.  T1 is accordingly decided up to that group (the evidence names the
method under ``identification``).  T4 and O5 use power maps computed
inside G (``Representative(c)^k``), so they do not depend on the matching at
all; N3 uses the stored power maps of the library table.
"""

from __future__ import annotations

import json
import os
from collections import Counter, deque
from dataclasses import dataclass
from math import gcd, lcm
from typing import Any, Mapping, Sequence

from igpbench import VerificationStatus
from igpbench.objects import canonicalize_object
from igpbench.rubric import REFUTED, UNSUPPORTED, VERIFIED, Fact, FactExtractor
from tasks.common_verifier import WitnessError, gap_available, run_gap

from .groups import GroupSpec
from .verifier import (
    Perm,
    _canonical_labeling,
    _compose,
    _cycle_type,
    _hurwitz_move,
    _inverse,
    _split_tuple_submission,
    _tuple_facts,
)

OWNED_FACTS: tuple[str, ...] = ("T1", "T4", "O5", "N3",)

DEFAULT_O5_ORBIT_CAP = 5000

# ctbllib identifiers of the registered groups (IGP-working engine/igp_groups.py
# ``table_name``; PSL2(p) -> L2(p), where L2(5) resolves to the table "A5").
TABLE_NAMES: dict[str, str] = {
    "M11": "M11", "M12": "M12", "M22": "M22", "M23": "M23", "M24": "M24", "J2": "J2",
    **{f"PSL2({p})": f"L2({p})" for p in (5, 7, 11, 13, 17, 19, 23, 29, 31)},
}

IDENTIFICATION_NOTE = (
    "classes identified in the group generated by the pinned generators and matched to the ctbllib table by "
    "CompatibleConjugacyClasses (class invariants: orders, sizes, power maps) or, when that is not unique up to table "
    "automorphisms, by TransformingPermutationsCharacterTables on the group's character table; the matching is canonical "
    "up to the table automorphism group, which contains the class permutations induced by Aut(G) and by Galois conjugation"
)
O5_FORMULATION = (
    "multiset of ordered class vectors over the inner classes of the braid orbit is mapped onto itself by "
    "(C_i) -> (C_i^k) for every k coprime to N; equivalent to T4 for the seed because Hurwitz moves permute positions"
)


def table_name(spec: GroupSpec) -> str | None:
    return TABLE_NAMES.get(spec.name) or (spec.table_name or None)


# --------------------------------------------------------------------------
# GAP script fragments
# --------------------------------------------------------------------------

#: Shared GAP function: identify the classes ``ccl`` of the permutation group
#: ``G`` with the columns of the library table ``tbl`` by class invariants
#: (``CompatibleConjugacyClasses`` returns column -> class, seconds even for
#: groups of order 10^7); when the invariants leave a genuine ambiguity (PSL3(8),
#: PSU3(9)), retry with the natural character 1 + chi of a 2-transitive action
#: (chi irreducible of degree n - 1).  Returns ``rec(columns, autgroup)`` with
#: ``columns[c]`` the column of class ``c`` and ``autgroup`` the table
#: automorphism group, or ``fail``; the callers then fall back to the character
#: table of G (Dixon-Schneider, minutes to hours).
IDENTIFY_COLUMNS_GAP = r'''
IGPBENCH_IdentifyColumns := function(G, ccl, tbl)
  local m, n, fus, chi;
  m := Length(ccl);
  n := NrMovedPoints(G);
  fus := CompatibleConjugacyClasses(G, ccl, tbl);
  if fus = fail then
    for chi in Irr(tbl) do
      if chi[1] = n - 1 then
        fus := CompatibleConjugacyClasses(G, ccl, tbl, rec(natchar := List(ValuesOfClassFunction(chi), x -> x + 1)));
        if fus <> fail then break; fi;
      fi;
    od;
  fi;
  if fus = fail or Length(fus) <> m or Length(Set(fus)) <> m
     or ForAny([1..m], i -> Order(Representative(ccl[fus[i]])) <> OrdersClassRepresentatives(tbl)[i]) then
    return fail;
  fi;
  return rec(columns := List([1..m], c -> Position(fus, c)), autgroup := AutomorphismsOfTable(tbl));
end;;
'''

_GAP_PRELUDE = IDENTIFY_COLUMNS_GAP + r'''
SetPrintFormattingStatus("*stdout*", false);
LoadPackage("ctbllib");;
JsonEsc := function(s)
  local r, ch;
  r := "";
  for ch in s do
    if ch = '"' or ch = '\\' then Add(r, '\\'); fi;
    Add(r, ch);
  od;
  return Concatenation("\"", r, "\"");
end;;
Json := function(x)
  if IsBool(x) then
    if x = true then return "true"; elif x = false then return "false"; else return "null"; fi;
  elif IsInt(x) then return String(x);
  elif IsList(x) and Length(x) = 0 then return "[]";
  elif IsString(x) then return JsonEsc(x);
  elif IsList(x) then return Concatenation("[", JoinStringsWithSeparator(List(x, Json), ","), "]");
  elif IsRecord(x) then
    return Concatenation("{", JoinStringsWithSeparator(List(RecNames(x), f -> Concatenation(JsonEsc(f), ":", Json(x.(f)))), ","), "}");
  fi;
  return JsonEsc(String(x));
end;;
Emit := function(r) Print("IGPBENCH_DATA:", Json(r), "\n"); end;;
'''

_GAP_TUPLE_MAIN = r'''
Main := function()
  local G, n, tup, orbit, H, c, tbl, ctG, tr, ccl, m, cyc, Identify, units, powermaps, k, columns,
        tupcl, orbcl, names, declared, decpos, identTbl, rep, t1, unknown, i, out, ident, autgroup, identification;
  G := Group(List(GENS, PermList));
  n := DEGREE;
  tup := List(TUPLE, PermList);
  orbit := List(ORBIT, t -> List(t, PermList));
  if not ForAll(tup, x -> x in G) then
    # A tuple in its own labeling of the points generates a group H that is
    # Sym(n)-conjugate to G (the verifier has checked order and primitivity
    # against the unique primitive group of this degree and order).  Class
    # identification, power maps and the table matching are the same in H,
    # so work in H directly: a conjugator from RepresentativeAction(SymmetricGroup(n), H, G)
    # is not needed and its backtrack search takes hours at degree 73 and above.
    H := Group(tup);
    if Size(H) <> Size(G) then
      Print("IGPBENCH_RESULT:UNSUPPORTED\n");
      return;
    fi;
    G := H;
  fi;
  if Size(Group(tup)) <> Size(G) then
    Print("IGPBENCH_RESULT:UNSUPPORTED\n");
    return;
  fi;
  tbl := CharacterTable(TABLE);
  # Identify the classes of G with the columns of the library table by class
  # invariants (orders, sizes, power maps), which is unique up to table
  # automorphisms when it succeeds and takes seconds; the character table of
  # G (Dixon-Schneider, minutes to hours for large groups) is the fallback.
  ccl := ConjugacyClasses(G);
  m := Length(ccl);
  ident := IGPBENCH_IdentifyColumns(G, ccl, tbl);
  if ident <> fail then
    columns := ident.columns;
    autgroup := ident.autgroup;
    identification := "CompatibleConjugacyClasses";
  else
    ctG := CharacterTable(G);
    tr := TransformingPermutationsCharacterTables(ctG, tbl);
    if tr = fail then
      Print("IGPBENCH_RESULT:UNSUPPORTED\n");
      return;
    fi;
    ccl := ConjugacyClasses(ctG);
    m := Length(ccl);
    columns := List([1..m], i -> i^tr.columns);
    autgroup := tr.group;
    identification := "TransformingPermutationsCharacterTables";
  fi;
  cyc := List(ccl, cl -> CycleStructurePerm(Representative(cl)));
  Identify := function(x)
    local cands;
    cands := Filtered([1..m], i -> cyc[i] = CycleStructurePerm(x));
    if Length(cands) = 1 then return cands[1]; fi;
    return First(cands, i -> x in ccl[i]);
  end;
  units := Filtered([1..N-1], k -> Gcd(k, N) = 1);
  powermaps := List(units, k -> List(ccl, cl -> Identify(Representative(cl)^k)));
  names := ClassNames(tbl);
  tupcl := List(tup, Identify);
  orbcl := List(orbit, t -> List(t, Identify));
  identTbl := List(tupcl, i -> columns[i]);
  t1 := "none";
  unknown := [];
  rep := fail;
  declared := DECLARED;
  if declared <> fail then
    decpos := List(declared, s -> Position(names, s));
    unknown := Filtered(declared, s -> Position(names, s) = fail);
    if Length(unknown) = 0 then
      rep := RepresentativeAction(autgroup, identTbl, decpos, OnTuples);
      if rep = fail then t1 := "refuted"; else t1 := "verified"; fi;
    else
      t1 := "unknown";
    fi;
  fi;
  out := rec(
    table := Identifier(tbl),
    class_names := names,
    columns := columns,
    aut_generators := List(GeneratorsOfGroup(autgroup), g -> ListPerm(g, Length(names))),
    aut_size := Size(autgroup),
    identification := identification,
    units := units,
    powermaps := powermaps,
    tuple_classes := tupcl,
    orbit_classes := orbcl,
    t1 := t1,
    unknown_labels := unknown,
    automorphism := rep
  );
  if rep <> fail then out.automorphism := ListPerm(rep, Length(names)); fi;
  Emit(out);
  Print("IGPBENCH_RESULT:VERIFIED\n");
end;;
Main();
'''

_GAP_N3_MAIN = r'''
Main := function()
  local tbl, names, orders, labels, pos, unknown, N, units, powermaps;
  tbl := CharacterTable(TABLE);
  names := ClassNames(tbl);
  orders := OrdersClassRepresentatives(tbl);
  labels := LABELS;
  pos := List(labels, s -> Position(names, s));
  unknown := Filtered(labels, s -> Position(names, s) = fail);
  if Length(unknown) > 0 then
    Emit(rec(table := Identifier(tbl), class_names := names, unknown_labels := unknown));
    Print("IGPBENCH_RESULT:VERIFIED\n");
    return;
  fi;
  N := Lcm(List(pos, i -> orders[i]));
  units := Filtered([1..N-1], k -> Gcd(k, N) = 1);
  if N = 1 then units := [1]; fi;
  powermaps := List(units, k -> PowerMap(tbl, k));
  Emit(rec(table := Identifier(tbl), class_names := names, positions := pos, N := N, units := units,
           powermaps := powermaps, unknown_labels := []));
  Print("IGPBENCH_RESULT:VERIFIED\n");
end;;
Main();
'''


def _gap_int_lists(rows: Sequence[Sequence[int]]) -> str:
    return "[" + ",".join("[" + ",".join(str(i) for i in row) + "]" for row in rows) + "]"


def _gap_string_list(items: Sequence[str]) -> str:
    return "[" + ",".join(json.dumps(item) for item in items) + "]"


def _tuple_script(spec: GroupSpec, table: str, perms: Sequence[Perm], orbit: Sequence[Sequence[Perm]], modulus: int, declared: Sequence[str] | None) -> str:
    data = (
        f"GENS := {_gap_int_lists(spec.generators)};;\n"
        f"DEGREE := {spec.degree};;\n"
        f"TUPLE := {_gap_int_lists(perms)};;\n"
        f"ORBIT := [{','.join(_gap_int_lists(t) for t in orbit)}];;\n"
        f"TABLE := {json.dumps(table)};;\n"
        f"DECLARED := {'fail' if declared is None else _gap_string_list(declared)};;\n"
        f"N := {modulus};;\n"
    )
    return _GAP_PRELUDE + data + _GAP_TUPLE_MAIN


def _n3_script(table: str, labels: Sequence[str]) -> str:
    data = f"TABLE := {json.dumps(table)};;\nLABELS := {_gap_string_list(labels)};;\n"
    return _GAP_PRELUDE + data + _GAP_N3_MAIN


# --------------------------------------------------------------------------
# braid orbit representatives (mirrors verifier.braid_orbit, keeping one tuple per inner class)
# --------------------------------------------------------------------------

def _o5_orbit_cap() -> int:
    try:
        return max(1, int(os.environ.get("IGPBENCH_O5_ORBIT_CAP", DEFAULT_O5_ORBIT_CAP)))
    except ValueError:
        return DEFAULT_O5_ORBIT_CAP


def _orbit_representatives(perms: Sequence[Perm], spec: GroupSpec, cap: int) -> list[tuple[Perm, ...]]:
    """One representative per inner class of the braid orbit; ``OverflowError(cap)`` above ``cap``."""

    from sympy.combinatorics.perm_groups import PermutationGroup as SymPermutationGroup

    from .groups import sympy_permutation

    degree = spec.degree
    group = SymPermutationGroup([sympy_permutation(perm, degree) for perm in perms])
    separate = spec.sym_normalizer_index != 1

    def same_inner_class(rep: Perm, pi: Perm) -> bool:
        if not separate:
            return True
        return bool(group.contains(sympy_permutation(_compose(_inverse(pi), rep), degree)))

    start = tuple(perms)
    form, pi = _canonical_labeling(start, degree)
    classes: dict[tuple[Perm, ...], list[Perm]] = {form: [pi]}
    seen: set[tuple[Perm, ...]] = {start}
    queue: deque[tuple[Perm, ...]] = deque([start])
    representatives: list[tuple[Perm, ...]] = [start]
    while queue:
        current = queue.popleft()
        for index in range(len(current) - 1):
            successor = _hurwitz_move(current, index)
            if successor in seen:
                continue
            seen.add(successor)
            form, pi = _canonical_labeling(successor, degree)
            reps = classes.get(form)
            if reps is not None and any(same_inner_class(rep, pi) for rep in reps):
                continue
            if len(representatives) >= cap:
                raise OverflowError(cap)
            if reps is None:
                classes[form] = [pi]
            else:
                reps.append(pi)
            representatives.append(successor)
            queue.append(successor)
    return representatives


# --------------------------------------------------------------------------
# kappa closure on class positions
# --------------------------------------------------------------------------

def _units(modulus: int) -> list[int]:
    if modulus <= 1:
        return [1]
    return [k for k in range(1, modulus) if gcd(k, modulus) == 1]


def _kappa_failure(vector: Sequence[int], units: Sequence[int], powermaps: Sequence[Sequence[int]]) -> tuple[int, list[int]] | None:
    """First k whose power map does not preserve the multiset of ``vector`` (1-based positions)."""

    base = Counter(vector)
    for k, pm in zip(units, powermaps):
        image = [pm[c - 1] for c in vector]
        if Counter(image) != base:
            return k, image
    return None


def _orbit_kappa_failure(vectors: Sequence[Sequence[int]], units: Sequence[int], powermaps: Sequence[Sequence[int]]) -> tuple[int, list[int]] | None:
    """First k whose position-preserving power map does not map the multiset of class vectors onto itself."""

    base = Counter(tuple(v) for v in vectors)
    for k, pm in zip(units, powermaps):
        images = [tuple(pm[c - 1] for c in v) for v in vectors]
        if Counter(images) != base:
            witness = next((image for image in images if image not in base), images[0])
            return k, list(witness)
    return None


# --------------------------------------------------------------------------
# class identification shared by T1/T4/O5 and by the route fact R1 (facts_routes.py)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ClassIdentification:
    """Outcome of one GAP class identification of a tuple (the ``_GAP_TUPLE_MAIN`` script).

    ``data`` is the emitted record (``class_names``, ``columns``,
    ``aut_generators``, ``aut_size``, ``tuple_classes``, ``orbit_classes``,
    ``t1``, ...) or ``None`` with ``message`` naming the reason.
    """

    table: str | None
    data: Mapping[str, Any] | None
    message: str | None
    modulus: int
    orbit_message: str | None
    declared: tuple[str, ...] | None

    @property
    def class_names(self) -> list[str]:
        return [] if self.data is None else [str(name) for name in self.data["class_names"]]

    @property
    def automorphism_generators(self) -> list[list[int]]:
        """Generators of the table automorphism group as 1-based image lists of class positions."""

        return [] if self.data is None else [[int(i) for i in g] for g in self.data["aut_generators"]]

    @property
    def class_vector(self) -> list[str] | None:
        """ctbllib class names of the tuple's entries (canonical up to the table automorphism group)."""

        if self.data is None:
            return None
        names = self.class_names
        columns = [int(c) for c in self.data["columns"]]
        return [names[columns[int(c) - 1] - 1] for c in self.data["tuple_classes"]]


_IDENTIFICATIONS: dict[tuple[str, tuple[Perm, ...], tuple[str, ...] | None, int], ClassIdentification] = {}


def _tuple_modulus(perms: Sequence[Perm]) -> int:
    modulus = 1
    for perm in perms:
        for length in _cycle_type(perm):
            modulus = lcm(modulus, int(length))
    return modulus


def identify_classes(spec: GroupSpec, perms: Sequence[Perm], labels: Sequence[str] | None, *, modulus: int | None = None) -> ClassIdentification:
    """Identify the classes of a valid tuple of ``spec`` in its ctbllib table, as T1 does.

    ``perms`` must already satisfy ``_tuple_facts``.  ``modulus`` is the lcm
    of the element orders (computed from the cycle types when omitted).
    Successful identifications are memoized per (group, tuple, declared
    labels, O5 orbit cap), so a second extractor reading the same tuple
    (the route fact R1) reuses the orbit closure and the GAP run of the
    T1/T4/O5 extractor; failures are not memoized because they may depend
    on the environment (a missing GAP binary, a timeout).
    """

    table = table_name(spec)
    declared = None if labels is None else tuple(label.strip().lower() for label in labels)
    modulus = _tuple_modulus(perms) if modulus is None else modulus
    cap = _o5_orbit_cap()
    key = (spec.name, tuple(tuple(p) for p in perms), declared, cap)
    hit = _IDENTIFICATIONS.get(key)
    if hit is not None:
        return hit
    if table is None:
        return ClassIdentification(None, None, f"no ctbllib table is registered for {spec.name}", modulus, None, declared)
    if not gap_available():
        return ClassIdentification(table, None, "GAP is unavailable; set IGPBENCH_GAP to a working executable", modulus, None, declared)
    orbit: list[tuple[Perm, ...]] = []
    orbit_message: str | None = None
    try:
        orbit = _orbit_representatives(perms, spec, cap)
    except OverflowError:
        orbit_message = f"braid orbit exceeds the O5 cap of {cap} inner classes; raise IGPBENCH_O5_ORBIT_CAP"
    except WitnessError as exc:
        orbit_message = str(exc)
    result = run_gap(_tuple_script(spec, table, perms, orbit, modulus, None if declared is None else list(declared)), label=f"{spec.task_id}-classes")
    if result.status != VerificationStatus.VERIFIED or len(result.data) != 1 or not isinstance(result.data[0], Mapping):
        return ClassIdentification(table, None, result.message or "GAP did not return the class data", modulus, orbit_message, declared)
    identification = ClassIdentification(table, result.data[0], None, modulus, orbit_message, declared)
    _IDENTIFICATIONS[key] = identification
    return identification


# --------------------------------------------------------------------------
# extractors
# --------------------------------------------------------------------------

def _unsupported(fact_ids: Sequence[str], message: str, **evidence: Any) -> tuple[Fact, ...]:
    return tuple(Fact(fact_id, UNSUPPORTED, dict(evidence), message) for fact_id in fact_ids)


def _tuple_extractor(spec: GroupSpec) -> FactExtractor:
    table = table_name(spec)

    def extract(obj: Mapping[str, Any]) -> Sequence[Fact]:
        try:
            perms, labels = _split_tuple_submission(obj, spec)
            facts = _tuple_facts(perms, spec)
        except (WitnessError, TypeError, ValueError):
            return ()
        fact_ids = ("T4", "O5") if labels is None else ("T1", "T4", "O5")
        if table is None:
            return _unsupported(fact_ids, f"no ctbllib table is registered for {spec.name}")
        if not gap_available():
            return _unsupported(fact_ids, "GAP is unavailable; set IGPBENCH_GAP to a working executable", table=table)
        modulus = 1
        for order in facts["element_orders"]:
            modulus = lcm(modulus, int(order))
        identification = identify_classes(spec, perms, labels, modulus=modulus)
        if identification.data is None:
            return _unsupported(fact_ids, identification.message or "GAP did not return the class data", table=table)
        declared = None if identification.declared is None else list(identification.declared)
        try:
            return _tuple_facts_from_gap(identification.data, fact_ids, labels, declared, modulus, identification.orbit_message)
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            return _unsupported(fact_ids, f"GAP class data could not be decoded: {exc}", table=table)

    extract.__name__ = f"gap_classes_tuple_{spec.task_id}"
    return extract


def _tuple_facts_from_gap(data: Mapping[str, Any], fact_ids: Sequence[str], labels: Sequence[str] | None, declared: Sequence[str] | None, modulus: int, orbit_message: str | None) -> tuple[Fact, ...]:
    names: list[str] = list(data["class_names"])
    columns: list[int] = list(data["columns"])
    units: list[int] = list(data["units"])
    powermaps: list[list[int]] = [list(pm) for pm in data["powermaps"]]
    tuple_classes: list[int] = list(data["tuple_classes"])

    def name_of(position: int) -> str:
        return names[columns[position - 1] - 1]

    class_vector = [name_of(c) for c in tuple_classes]
    common = {
        "table": data["table"],
        "class_vector": class_vector,
        "identification": IDENTIFICATION_NOTE,
        "table_automorphism_group_order": data["aut_size"],
    }
    out: list[Fact] = []
    if labels is not None:
        t1 = data["t1"]
        evidence = {**common, "declared": declared}
        if t1 == "verified":
            automorphism = data.get("automorphism")
            moved = [] if automorphism is None else [names[i] for i in range(len(names)) if automorphism[i] != i + 1]
            out.append(Fact("T1", VERIFIED, {**evidence, "table_automorphism_applied": moved},
                            "declared class labels agree with the identified classes" + (" after a table automorphism" if moved else "")))
        elif t1 == "unknown":
            out.append(Fact("T1", REFUTED, {**evidence, "unknown_labels": list(data["unknown_labels"])},
                            f"labels {list(data['unknown_labels'])} are not class names of the {data['table']} table"))
        else:
            out.append(Fact("T1", REFUTED, evidence, "declared class labels differ from the identified classes by no table automorphism"))
    failure = _kappa_failure(tuple_classes, units, powermaps)
    t4_evidence = {**common, "N": modulus, "k_tested": units}
    if failure is None:
        out.append(Fact("T4", VERIFIED, t4_evidence, "class vector is kappa-closed"))
    else:
        k, image = failure
        out.append(Fact("T4", REFUTED, {**t4_evidence, "failing_k": k, "image_class_vector": [name_of(c) for c in image]},
                        f"k = {k} maps the class vector to a different multiset"))
    if orbit_message is not None:
        out.append(Fact("O5", UNSUPPORTED, {**common, "formulation": O5_FORMULATION}, orbit_message))
        return tuple(out)
    orbit_classes = [list(v) for v in data["orbit_classes"]]
    o5_evidence = {
        **common, "N": modulus, "k_tested": units, "formulation": O5_FORMULATION,
        "orbit_inner_classes": len(orbit_classes),
        "distinct_class_vectors": len({tuple(v) for v in orbit_classes}),
    }
    failure = _orbit_kappa_failure(orbit_classes, units, powermaps)
    if failure is None:
        out.append(Fact("O5", VERIFIED, o5_evidence, "class vectors of the braid orbit are kappa-closed"))
    else:
        k, image = failure
        out.append(Fact("O5", REFUTED, {**o5_evidence, "failing_k": k, "image_class_vector": [name_of(c) for c in image]},
                        f"k = {k} maps an orbit class vector outside the orbit's class vectors"))
    return tuple(out)


def _n3_extractor(spec: GroupSpec) -> FactExtractor:
    table = table_name(spec)

    def extract(obj: Mapping[str, Any]) -> Sequence[Fact]:
        try:
            canon = canonicalize_object(obj)
        except (TypeError, ValueError):
            return ()
        if canon["type"] != "structured_json" or not isinstance(canon["value"], Mapping):
            return ()
        value = canon["value"]
        statement = value.get("statement")
        if not isinstance(statement, str) or statement.strip().upper() != "N3":
            return ()
        labels = value.get("class_labels")
        if not isinstance(labels, list) or not labels or not all(isinstance(item, str) and item.strip() for item in labels):
            return (Fact("N3", REFUTED, {}, "N3 needs class_labels: a non-empty list of ctbllib class names"),)
        normalized = [label.strip().lower() for label in labels]
        if table is None:
            return _unsupported(("N3",), f"no ctbllib table is registered for {spec.name}")
        if not gap_available():
            return _unsupported(("N3",), "GAP is unavailable; set IGPBENCH_GAP to a working executable", table=table, class_vector=normalized)
        result = run_gap(_n3_script(table, normalized), label=f"{spec.task_id}-n3")
        if result.status != VerificationStatus.VERIFIED or len(result.data) != 1 or not isinstance(result.data[0], Mapping):
            return _unsupported(("N3",), result.message or "GAP did not return the power maps", table=table, class_vector=normalized)
        data = result.data[0]
        names = list(data["class_names"])
        evidence: dict[str, Any] = {"table": data["table"], "class_vector": normalized}
        unknown = list(data.get("unknown_labels") or [])
        if unknown:
            return (Fact("N3", REFUTED, {**evidence, "unknown_labels": unknown}, f"labels {unknown} are not class names of the {data['table']} table"),)
        positions = list(data["positions"])
        units = list(data["units"])
        powermaps = [list(pm) for pm in data["powermaps"]]
        evidence.update({"N": data["N"], "k_tested": units, "power_maps": "PowerMap of the ctbllib table"})
        failure = _kappa_failure(positions, units, powermaps)
        if failure is None:
            return (Fact("N3", REFUTED, evidence, "the class vector is kappa-closed; the branch cycle lemma gives no obstruction"),)
        k, image = failure
        return (Fact("N3", VERIFIED, {**evidence, "failing_k": k, "image_class_vector": [names[c - 1] for c in image]},
                     f"k = {k} maps the class vector to a different multiset: not kappa-closed"),)

    extract.__name__ = f"gap_classes_n3_{spec.task_id}"
    return extract


def make_extractors(spec: GroupSpec) -> tuple[FactExtractor, ...]:
    """Extractors for T1/T4/O5 (tuple objects) and N3 (negative statements)."""

    return (_tuple_extractor(spec), _n3_extractor(spec))


__all__ = ["ClassIdentification", "OWNED_FACTS", "TABLE_NAMES", "identify_classes", "make_extractors", "table_name"]
