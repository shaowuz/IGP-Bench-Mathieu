"""Maximal-subgroup element orders (ctbllib Maxes) and proper-subgroup enumeration. Owner: agent B3.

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

P3 (univariate ``polynomial`` over Q).  For the first ``IGPBENCH_FROBENIUS_PRIMES``
(default 60) good primes p (p does not divide the leading coefficient and the
reduction mod p is squarefree; for such p the reduction is separable, so p is
unramified in the splitting field) the Frobenius element at p has cycle type
the factor degrees mod p (Dedekind), hence order lcm of the degrees.  GAP
supplies ``Set(OrdersClassRepresentatives(.))`` of ``CharacterTable(name)`` and
of every table in ``Maxes(CharacterTable(name))``.  Verified iff the observed
order set S lies in the order set of G and in the order set of no maximal
subgroup: then every subgroup of G that contains elements of the orders in S
is G, so S is a *lower bound* on the Galois group once an upper bound
Gal(f) <= G (P4) is known.  Refuted iff S contains an order that does not
occur in G (Gal(f) is not inside G) or S lies in the order set of some
maximal subgroup (named in the evidence).

N4 (``structured_json{statement: "N4", class_labels: [...]}`` with ctbllib
class names such as ``["2a", "3a", "7a"]``).  GAP computes the number n(C) of
product-one tuples with the character formula (``ClassStructureCharTable``).
When 0 < n(C) <= ``ENUMERATION_BOUND`` the classes are identified in the
pinned permutation group through ``CompatibleConjugacyClasses`` (class
invariants; ``TransformingPermutationsCharacterTables`` on the group's
character table as the fallback), which is unique up to table automorphisms
(for the registry groups these are induced by Aut(G) and Galois conjugation,
which preserve the number of generating product-one tuples), one entry from
the largest class is fixed (every
product-one tuple is conjugate to one with that entry), the entry of the
second largest class is determined by the product, the remaining entries run
over centralizer transversals (``CANDIDATE_BOUND`` caps their number), and
each product-one tuple is tested with ``Size(Group(tuple)) = Size(G)``.  The
number of tuples found is compared with n(C)/|C_a| as a consistency check on
the class identification.  Verified iff no tuple generates G; refuted iff one
does (the tuple is returned as data); unsupported when a bound is exceeded,
GAP is unavailable, or a label is not a class name of the table.
"""

from __future__ import annotations

import math
import os
from typing import Any, Mapping, Sequence

from sympy import Poly, nextprime

from igpbench import VerificationStatus
from igpbench.rubric import Fact, FactExtractor, REFUTED, UNSUPPORTED, VERIFIED, NOT_APPLICABLE

from tasks import common_verifier as common

from .facts_gap_classes import IDENTIFY_COLUMNS_GAP
from .groups import GroupSpec

OWNED_FACTS: tuple[str, ...] = ("P3", "N4",)

# Registry name -> ctbllib character table name.
TABLE_NAMES: dict[str, str] = {
    "M11": "M11", "M12": "M12", "M22": "M22", "M23": "M23", "M24": "M24", "J2": "J2",
    "PSL2(5)": "L2(5)", "PSL2(7)": "L2(7)", "PSL2(11)": "L2(11)", "PSL2(13)": "L2(13)",
    "PSL2(17)": "L2(17)", "PSL2(19)": "L2(19)", "PSL2(23)": "L2(23)", "PSL2(29)": "L2(29)",
    "PSL2(31)": "L2(31)",
}

PRIME_COUNT_ENV = "IGPBENCH_FROBENIUS_PRIMES"
DEFAULT_PRIME_COUNT = 200
MAX_PRIME_COUNT = 10_000
# Candidate primes examined before the survey gives up (bad primes divide the
# leading coefficient or the discriminant, so the loop always terminates for
# a separable polynomial; the cap only bounds the work).
MAX_PRIMES_TRIED = 100_000

# N4 caps: n(C) = number of product-one tuples (character formula), and the
# number of candidate assignments of the free entries enumerated in GAP.
ENUMERATION_BOUND = 10**6
CANDIDATE_BOUND = 4 * 10**6


def table_name(spec: GroupSpec) -> str | None:
    return TABLE_NAMES.get(spec.name) or (spec.table_name or None)


def prime_count() -> int:
    raw = os.environ.get(PRIME_COUNT_ENV, "").strip()
    try:
        value = int(raw) if raw else DEFAULT_PRIME_COUNT
    except ValueError:
        value = DEFAULT_PRIME_COUNT
    return min(max(value, 1), MAX_PRIME_COUNT)


# ---------------------------------------------------------------------------
# P3: Frobenius orders versus maximal subgroups


def frobenius_order_survey(poly: Poly, count: int) -> dict[str, Any]:
    """Element orders of Frobenius at the first ``count`` good primes.

    Returns ``{"primes": [...], "orders": {order: [primes]}, "first_witness":
    {order: prime}, "inseparable": bool}``.  A prime is good when it does not
    divide the leading coefficient and the reduction is squarefree; the
    factor degrees then give the cycle type of Frobenius and their lcm its
    order.
    """

    x = poly.gens[0]
    denominator = 1
    for coefficient in poly.all_coeffs():
        denominator = math.lcm(denominator, int(coefficient.q))
    integral = Poly(poly.as_expr() * denominator, x, domain="ZZ")
    coefficients = [int(c) for c in integral.all_coeffs()]
    leading = coefficients[0]
    if integral.degree() < 1 or integral.gcd(integral.diff(x)).degree() > 0:
        return {"primes": [], "orders": {}, "first_witness": {}, "inseparable": True}
    primes: list[int] = []
    orders: dict[int, list[int]] = {}
    tried = 0
    p = 2
    while len(primes) < count and tried < MAX_PRIMES_TRIED:
        tried += 1
        if leading % p != 0:
            reduced = Poly(coefficients, x, modulus=p, symmetric=False)
            if reduced.degree() == integral.degree() and reduced.is_sqf:
                _unit, factors = reduced.factor_list()
                degrees = sorted(int(f.degree()) for f, _m in factors)
                order = 1
                for degree in degrees:
                    order = math.lcm(order, degree)
                primes.append(p)
                orders.setdefault(order, []).append(p)
        p = int(nextprime(p))
    return {
        "primes": primes,
        "orders": {order: orders[order] for order in sorted(orders)},
        "first_witness": {order: orders[order][0] for order in sorted(orders)},
        "inseparable": False,
    }


def _gap_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


_MAXES_SCRIPT = r'''
LoadPackage("ctbllib");;
SetPrintFormattingStatus("*stdout*", false);;
IGPBENCH_JsonString := function(s)
  s := ReplacedString(s, "\\", "\\\\");
  s := ReplacedString(s, "\"", "\\\"");
  return Concatenation("\"", s, "\"");
end;;
IGPBENCH_Maxes := function(name)
  local tbl, parts, m, mt;
  tbl := CharacterTable(name);
  if tbl = fail then
    Print("IGPBENCH_DATA:{\"error\":\"no character table\"}\n");
    Print("IGPBENCH_RESULT:UNSUPPORTED\n");
    return;
  fi;
  if not HasMaxes(tbl) then
    Print("IGPBENCH_DATA:{\"error\":\"Maxes unavailable\"}\n");
    Print("IGPBENCH_RESULT:UNSUPPORTED\n");
    return;
  fi;
  parts := [];
  for m in Maxes(tbl) do
    mt := CharacterTable(m);
    if mt = fail then
      Print("IGPBENCH_DATA:{\"error\":\"no character table for maximal subgroup\"}\n");
      Print("IGPBENCH_RESULT:UNSUPPORTED\n");
      return;
    fi;
    Add(parts, Concatenation("{\"name\":", IGPBENCH_JsonString(m), ",\"orders\":",
        String(Set(OrdersClassRepresentatives(mt))), "}"));
  od;
  Print("IGPBENCH_DATA:{\"table\":", IGPBENCH_JsonString(name), ",\"group_order\":", Size(tbl),
        ",\"group_orders\":", String(Set(OrdersClassRepresentatives(tbl))),
        ",\"maxes\":[", JoinStringsWithSeparator(parts, ","), "]}\n");
  Print("IGPBENCH_RESULT:VERIFIED\n");
end;;
IGPBENCH_Maxes(%s);
'''


def maximal_subgroup_orders(table: str) -> tuple[dict[str, Any] | None, str | None]:
    """``({"group_orders": [...], "maxes": [{"name", "orders"}, ...]}, None)`` or ``(None, message)``."""

    if not common.gap_available():
        return None, "GAP is unavailable; set IGPBENCH_GAP to a working executable"
    result = common.run_gap(_MAXES_SCRIPT % _gap_string(table), label=f"maxes-{table}")
    payload = next((item for item in result.data if isinstance(item, Mapping)), None)
    if result.status != VerificationStatus.VERIFIED or payload is None or "maxes" not in payload:
        error = payload.get("error") if isinstance(payload, Mapping) else None
        return None, str(error or result.message or "GAP did not return the maximal-subgroup orders")
    return dict(payload), None


def p3_fact(spec: GroupSpec, canon: Mapping[str, Any]) -> Fact:
    table = table_name(spec)
    if table is None:
        return Fact("P3", UNSUPPORTED, {"group": spec.name}, "no ctbllib table name is registered for this group")
    _canon, poly = common.q_polynomial(canon, variable=canon["value"]["variable"])
    count = prime_count()
    survey = frobenius_order_survey(poly, count)
    evidence: dict[str, Any] = {
        "group": spec.name, "table": table, "degree": int(poly.degree()),
        "prime_count_requested": count, "primes_surveyed": len(survey["primes"]),
        "prime_range": [survey["primes"][0], survey["primes"][-1]] if survey["primes"] else None,
        "observed_orders": sorted(survey["orders"]),
        "first_prime_per_order": {str(k): v for k, v in survey["first_witness"].items()},
        "lower_bound_only": True,
        "conclusion_scope": "Frobenius orders bound the Galois group from below only: with an upper bound Gal(f) <= G (P4) they give Gal(f) = G; without it they show nothing about containment in G",
    }
    if survey["inseparable"]:
        return Fact("P3", UNSUPPORTED, evidence, "polynomial is constant or inseparable: no unramified prime exists")
    if not survey["primes"]:
        return Fact("P3", UNSUPPORTED, evidence, "no good prime found among the candidates surveyed")
    data, error = maximal_subgroup_orders(table)
    if data is None:
        return Fact("P3", UNSUPPORTED, evidence, error)
    group_orders = set(int(v) for v in data["group_orders"])
    maxes = [{"name": str(m["name"]), "orders": sorted(int(v) for v in m["orders"])} for m in data["maxes"]]
    observed = set(survey["orders"])
    evidence["group_orders"] = sorted(group_orders)
    evidence["maximal_subgroups"] = maxes
    outside = sorted(observed - group_orders)
    if outside:
        evidence["orders_outside_group"] = outside
        evidence["containing_maximal_subgroups"] = []
        return Fact("P3", REFUTED, evidence, f"Frobenius orders {outside} do not occur in {spec.name}: the Galois group is not contained in {spec.name}")
    containing = [m["name"] for m in maxes if observed <= set(m["orders"])]
    evidence["orders_outside_group"] = []
    evidence["containing_maximal_subgroups"] = containing
    if containing:
        return Fact("P3", REFUTED, evidence, f"the observed orders {sorted(observed)} all occur in the maximal subgroup {containing[0]} of {spec.name}; the survey does not force the Galois group to be all of {spec.name}")
    return Fact("P3", VERIFIED, evidence, f"no maximal subgroup of {spec.name} contains elements of all observed orders {sorted(observed)}: every subgroup of {spec.name} with these orders is {spec.name} (lower bound only)")


# ---------------------------------------------------------------------------
# N4: enumeration of product-one tuples


_N4_SCRIPT = r'''
LoadPackage("ctbllib");;
SetPrintFormattingStatus("*stdout*", false);;
''' + IDENTIFY_COLUMNS_GAP + r'''
IGPBENCH_Unsupported := function(msg)
  Print("IGPBENCH_DATA:{\"error\":", msg, "}\n");
  Print("IGPBENCH_RESULT:UNSUPPORTED\n");
end;;
IGPBENCH_N4 := function(name, labels, gens, order, degree, bound, candidateBound)
  local tbl, names, pos, n, sizes, G, tG, tr, cls, inv, reps, r, a, b, free, cand, ident, classOf,
        expected, transversals, ordB, cycB, found, generated, witness, tuple, recurse, i;
  tbl := CharacterTable(name);
  if tbl = fail then IGPBENCH_Unsupported("\"no character table\""); return; fi;
  names := List(ClassNames(tbl), LowercaseString);
  pos := List(labels, l -> Position(names, LowercaseString(l)));
  if fail in pos then
    IGPBENCH_Unsupported(Concatenation("\"unknown class label ", labels[Position(pos, fail)], "\""));
    return;
  fi;
  n := ClassStructureCharTable(tbl, pos);
  sizes := SizesConjugacyClasses(tbl){pos};
  Print("IGPBENCH_DATA:{\"product_one_tuples\":", n, ",\"class_positions\":", String(pos),
        ",\"class_sizes\":", String(sizes), "}\n");
  if n = 0 then
    Print("IGPBENCH_DATA:{\"generating_tuples\":0,\"tuples_with_fixed_entry\":0,\"generated_subgroup_orders\":[],\"vacuous\":true}\n");
    Print("IGPBENCH_RESULT:VERIFIED\n");
    return;
  fi;
  if n > bound then IGPBENCH_Unsupported("\"enumeration bound exceeded\""); return; fi;
  G := Group(List(gens, PermList));
  if Size(G) <> order then IGPBENCH_Unsupported("\"pinned generators have the wrong order\""); return; fi;
  # Class identification by invariants first (CompatibleConjugacyClasses, seconds);
  # the character table of G (Dixon-Schneider) only when they are not decisive.
  cls := ConjugacyClasses(G);
  ident := IGPBENCH_IdentifyColumns(G, cls, tbl);
  if ident <> fail then
    reps := List(pos, p -> Representative(cls[Position(ident.columns, p)]));
    classOf := List(pos, p -> cls[Position(ident.columns, p)]);
  else
    tG := CharacterTable(G);
    tr := TransformingPermutationsCharacterTables(tG, tbl);
    if tr = fail then IGPBENCH_Unsupported("\"class identification failed\""); return; fi;
    cls := ConjugacyClasses(tG);
    inv := tr.columns^-1;
    reps := List(pos, p -> Representative(cls[p^inv]));
    classOf := List(pos, p -> cls[p^inv]);
  fi;
  r := Length(pos);
  if ForAny([1..r], i -> Order(reps[i]) <> OrdersClassRepresentatives(tbl)[pos[i]]
       or Size(classOf[i]) <> sizes[i]) then
    IGPBENCH_Unsupported("\"class identification inconsistent\""); return;
  fi;
  a := 1;
  for i in [2..r] do if sizes[i] > sizes[a] then a := i; fi; od;
  b := First([1..r], i -> i <> a);
  for i in [1..r] do if i <> a and sizes[i] > sizes[b] then b := i; fi; od;
  free := Filtered([1..r], i -> i <> a and i <> b);
  cand := Product(sizes{free});
  Print("IGPBENCH_DATA:{\"fixed_position\":", a, ",\"determined_position\":", b,
        ",\"candidates\":", cand, "}\n");
  if cand > candidateBound then IGPBENCH_Unsupported("\"candidate bound exceeded\""); return; fi;
  expected := n / sizes[a];
  transversals := List(free, i -> RightTransversal(G, Centralizer(G, reps[i])));
  ordB := Order(reps[b]);
  cycB := CycleStructurePerm(reps[b]);
  found := 0;
  generated := [];
  witness := fail;
  tuple := ShallowCopy(reps);
  recurse := function(k)
    local t, g, h, i, s;
    if k > Length(free) then
      h := One(G);
      for i in Concatenation([b+1..r], [1..b-1]) do h := h * tuple[i]; od;
      g := h^-1;
      if Order(g) <> ordB or CycleStructurePerm(g) <> cycB then return false; fi;
      if not IsConjugate(G, reps[b], g) then return false; fi;
      found := found + 1;
      tuple[b] := g;
      s := Size(Group(tuple));
      AddSet(generated, s);
      if s = order then witness := ShallowCopy(tuple); return true; fi;
      return false;
    fi;
    for t in transversals[k] do
      tuple[free[k]] := reps[free[k]]^t;
      if recurse(k+1) then return true; fi;
    od;
    return false;
  end;
  recurse(1);
  if witness <> fail then
    Print("IGPBENCH_DATA:{\"generating_tuples\":1,\"tuples_with_fixed_entry\":", found,
          ",\"generated_subgroup_orders\":", String(generated),
          ",\"witness\":", String(List(witness, g -> ListPerm(g, degree))), "}\n");
    Print("IGPBENCH_RESULT:NOT_VERIFIED\n");
    return;
  fi;
  if found <> expected then
    IGPBENCH_Unsupported(Concatenation("\"enumeration found ", String(found),
        " product-one tuples with the fixed entry, character formula predicts ", String(expected), "\""));
    return;
  fi;
  Print("IGPBENCH_DATA:{\"generating_tuples\":0,\"tuples_with_fixed_entry\":", found,
        ",\"generated_subgroup_orders\":", String(generated), "}\n");
  Print("IGPBENCH_RESULT:VERIFIED\n");
end;;
IGPBENCH_N4(%s, %s, %s, %d, %d, %d, %d);
'''


def n4_script(spec: GroupSpec, table: str, labels: Sequence[str]) -> str:
    gap_labels = "[" + ", ".join(_gap_string(label) for label in labels) + "]"
    gap_gens = "[" + ", ".join("[" + ", ".join(str(i) for i in g) + "]" for g in spec.generators) + "]"
    return _N4_SCRIPT % (_gap_string(table), gap_labels, gap_gens, spec.order, spec.degree, ENUMERATION_BOUND, CANDIDATE_BOUND)


def _n4_labels(canon: Mapping[str, Any]) -> list[str] | None:
    """The class labels of an N4 statement, or ``None`` when the object is not one."""

    if canon.get("type") != "structured_json":
        return None
    value = canon.get("value")
    if not isinstance(value, Mapping) or value.get("statement") != "N4":
        return None
    labels = value.get("class_labels")
    if not isinstance(labels, list):
        return None
    return [str(label) for label in labels]


def n4_fact(spec: GroupSpec, canon: Mapping[str, Any], labels: Sequence[str]) -> Fact:
    table = table_name(spec)
    evidence: dict[str, Any] = {
        "group": spec.name, "table": table, "class_labels": list(labels),
        "enumeration_bound": ENUMERATION_BOUND, "candidate_bound": CANDIDATE_BOUND,
    }
    if table is None:
        return Fact("N4", UNSUPPORTED, evidence, "no ctbllib table name is registered for this group")
    if len(labels) < 2 or not all(isinstance(label, str) and label.strip() for label in labels):
        return Fact("N4", UNSUPPORTED, evidence, "class_labels must list at least two ctbllib class names")
    if not common.gap_available():
        return Fact("N4", UNSUPPORTED, evidence, "GAP is unavailable; set IGPBENCH_GAP to a working executable")
    result = common.run_gap(n4_script(spec, table, labels), label=f"n4-{table}")
    for item in result.data:
        if isinstance(item, Mapping):
            evidence.update(item)
    error = evidence.pop("error", None)
    if result.status == VerificationStatus.VERIFIED:
        if evidence.get("vacuous"):
            return Fact("N4", NOT_APPLICABLE, evidence, "the class vector has structure constant 0; the obstruction is N1, and N4 is not credited separately")
        else:
            message = (f"all {evidence.get('tuples_with_fixed_entry')} product-one tuples with the fixed entry generate proper subgroups "
                       f"of orders {evidence.get('generated_subgroup_orders')}")
        return Fact("N4", VERIFIED, evidence, message)
    if result.status == VerificationStatus.NOT_VERIFIED:
        return Fact("N4", REFUTED, evidence, f"a product-one tuple in the class vector generates {spec.name} (see evidence['witness'])")
    return Fact("N4", UNSUPPORTED, evidence, str(error or result.message or "GAP did not complete the enumeration"))


# ---------------------------------------------------------------------------
# extractors


def make_extractors(spec: GroupSpec) -> tuple[FactExtractor, ...]:
    """Return the P3 and N4 extractors for ``spec``."""

    def p3_extractor(canon: Mapping[str, Any]) -> Sequence[Fact]:
        if canon.get("type") != "polynomial":
            return ()
        value = canon.get("value")
        if not isinstance(value, Mapping) or value.get("coefficient_ring") != "Q":
            return ()
        try:
            return (p3_fact(spec, canon),)
        except Exception as exc:  # noqa: BLE001 - extractors must never raise on well-formed objects
            return (Fact("P3", UNSUPPORTED, {"group": spec.name}, f"P3 extractor failed: {exc}"),)

    def n4_extractor(canon: Mapping[str, Any]) -> Sequence[Fact]:
        labels = _n4_labels(canon)
        if labels is None:
            return ()
        try:
            return (n4_fact(spec, canon, labels),)
        except Exception as exc:  # noqa: BLE001
            return (Fact("N4", UNSUPPORTED, {"group": spec.name, "class_labels": labels}, f"N4 extractor failed: {exc}"),)

    return (p3_extractor, n4_extractor)


__all__ = [
    "CANDIDATE_BOUND", "ENUMERATION_BOUND", "OWNED_FACTS", "TABLE_NAMES",
    "frobenius_order_survey", "make_extractors", "maximal_subgroup_orders", "n4_fact", "n4_script", "p3_fact",
    "prime_count", "table_name",
]
