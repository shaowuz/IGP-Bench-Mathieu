"""Rational rigidity of a class vector, certified from ctbllib character tables alone.

Statement certified
-------------------

Let G be the group of the ctbllib table ``t`` and C = (C_1, ..., C_r), r >= 3,
a vector of conjugacy classes of G given by ctbllib class names.  Write

    n(C) = #{(x_1, ..., x_r) in C_1 x ... x C_r : x_1 ... x_r = 1}
         = (|C_1| ... |C_r| / |G|) sum_chi chi(C_1) ... chi(C_r) / chi(1)^(r-2)

(Frobenius; the sum runs over the irreducible characters of G, exact
cyclotomic arithmetic in GAP), g(C) for the number of those tuples that
generate G, and Ni^in(C) for the set of generating product-one tuples modulo
simultaneous conjugation.  When Z(G) = 1 the conjugation action on generating
tuples is free (the stabiliser of a generating tuple is the centre), so

    g(C) = |G| * |Ni^in(C)|.

A tuple that does not generate G lies in a maximal subgroup, i.e. in a
conjugate of some M in ``Maxes(t)``.  With ``tM = CharacterTable(M)`` and a
class fusion ``fus: classes of M -> classes of G`` the number of product-one
tuples of M whose i-th entry fuses into C_i is

    n_M(C) = (1/|M|) sum_psi (1/psi(1)^(r-2)) prod_i ( sum_{c: fus(c) = C_i} |c| psi(c) ),

the Frobenius formula summed over the r-tuples of classes of M that fuse to
(C_1, ..., C_r) (it is multilinear in the class sums, so only the classes of
M fusing into each C_i are touched, never all class r-tuples of M).  M has at
most [G : M] conjugates, hence the union bound

    n(C) - g(C) <= b := sum_{M in Maxes(t)} [G : M] * n_M(C).

When the table of M stores no fusion into t, ``PossibleClassFusions(tM, t)``
lists every fusion compatible with the tables; the true fusion is among them,
so the maximum of n_M(C) over the candidates is still an upper bound
(recorded as ``fusion: "possible-max"``, with the candidate count).  A maximal
subgroup whose element orders miss some ord(C_i) contains no tuple of C and
contributes 0 without a fusion (``fusion: "not_needed"``).

Decision rule (with hi = floor(n(C)/|G|) and lo = ceil(max(n(C) - b, 0)/|G|),
so that |Ni^in(C)| lies in [lo, hi] once Z(G) = 1):

  not_verified  a label is not a class name of the table, or a class is the
                identity, or Z(G) != 1 (more than one class of size 1), or
                some C_i is not rational (PowerMap(t, k)[i] != i for some k
                prime to ord C_i), or hi = 0 (n(C) < |G|: no generating
                tuple), or lo >= 2 (|Ni^in(C)| >= 2: not rigid; in particular
                b = 0 and n(C) > |G|, where |Ni^in(C)| = n(C)/|G|).
  verified      every class rational, Z(G) = 1 and lo = hi = 1; the exact
                case n(C) = |G|, b = 0 (every product-one tuple generates)
                is reported as ``resolution: all_product_one_tuples_generate``,
                the case 0 < b < |G| with n(C) = |G| as
                ``maximal_subgroup_bound_exact``.
  unsupported   lo < hi (n(C) >= |G| but the bound does not decide between
                several values of |Ni^in(C)|, e.g. n(C) = |G| and b >= |G|),
                or lo > hi (inconsistent tables), or ``Maxes(t)`` is not
                stored, or a maximal subgroup has no ctbllib table or no
                fusion, or GAP is unavailable or exceeds
                ``IGPBENCH_GAP_TIMEOUT``.

Conclusion in the verified case: C is a rationally rigid class vector of the
centreless group G, so the Basic Rigidity Theorem (Belyi, Fried, Matzat,
Thompson; Malle-Matzat, Inverse Galois Theory, Theorem I.4.8) gives a
regular Galois extension of Q(T) with group G and branch classes C.  This is
the statement of the ``igp.rigidity-certificate/1.0`` certificates of the
IGP-working character-table lane (fields ``rigid``, ``galois_stable``,
``centreless``, ``all_classes_rational``, ``generating_inner_count``, case
``rational_rigid``), recomputed here from the tables.  The rationality test is
the strongest form of Galois stability: the certificate does not use the
weaker Galois-stable (non-rational) variant.

Complexity: one character-table load per maximal subgroup (B: 30, M: 46),
class sums linear in the classes of M times its irreducible characters, and
``PossibleClassFusions`` only for the maximal subgroups that both lack a
stored fusion and contain elements of every order ord(C_i).  The whole GAP
run is bounded by ``IGPBENCH_GAP_TIMEOUT`` (``tasks.common_verifier.run_gap``).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

from igpbench import VerificationResult, VerificationStatus
from igpbench.objects import ObjectValidationError, canonicalize_object
from tasks.common_verifier import WitnessError, gap_available, not_verified, run_gap, unsupported, verified

THEOREM = "Basic Rigidity Theorem (Belyi, Fried, Matzat, Thompson); Malle-Matzat I.4.8"
HYPOTHESES: tuple[str, ...] = (
    "every class C_i is rational (PowerMap(t, k)[i] = i for all k prime to ord C_i)",
    "Z(G) = 1 (exactly one class of size 1)",
    "|Ni^in(C)| = 1: n(C) - b <= g(C) <= n(C) with g(C) = |G| |Ni^in(C)|, b the maximal-subgroup union bound",
)
FUSION_KINDS = ("stored", "possible-max", "not_needed")
CLASS_LABEL = re.compile(r"^[0-9]+[A-Za-z]+$")
MIN_LENGTH = 3


# --------------------------------------------------------------------------
# object parsing
# --------------------------------------------------------------------------

def table_slug(table: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in table).strip("-")


def parse_labels(labels: Any) -> list[str]:
    """A list of at least three ctbllib class names such as ``["2A", "4H", "55A"]``."""

    if not isinstance(labels, list) or isinstance(labels, str):
        raise WitnessError("class_labels must be a list of ctbllib class names")
    cleaned: list[str] = []
    for item in labels:
        if not isinstance(item, str) or not CLASS_LABEL.match(item.strip()):
            raise WitnessError(f"class label {item!r} is not a ctbllib class name such as '2A'")
        cleaned.append(item.strip())
    if len(cleaned) < MIN_LENGTH:
        raise WitnessError(f"a class vector needs at least {MIN_LENGTH} classes; got {len(cleaned)}")
    return cleaned


def parse_certificate_object(obj: Mapping[str, Any], table: str) -> list[str]:
    """``structured_json{class_labels[, table]}``; returns the labels or raises ``WitnessError``."""

    try:
        canon = canonicalize_object(obj)
    except ObjectValidationError as exc:
        raise WitnessError(str(exc)) from exc
    if canon["type"] != "structured_json" or not isinstance(canon["value"], Mapping):
        raise WitnessError("the certificate must be a structured_json object")
    value = canon["value"]
    keys = set(value)
    if "class_labels" not in keys or not keys <= {"class_labels", "table"}:
        raise WitnessError("structured_json keys must be class_labels and optionally table")
    if "table" in value:
        declared = value["table"]
        if not isinstance(declared, str) or declared.strip().lower() != table.lower():
            raise WitnessError(f"table must equal {table!r}; got {declared!r}")
    return parse_labels(value["class_labels"])


# --------------------------------------------------------------------------
# GAP script
# --------------------------------------------------------------------------

_GAP_SCRIPT = r'''
SetPrintFormattingStatus("*stdout*", false);
LoadPackage("ctbllib");;
IGPBENCH_JsonString := function(s)
  return Concatenation("\"", ReplacedString(ReplacedString(s, "\\", "\\\\"), "\"", "\\\""), "\"");
end;;
IGPBENCH_Json := function(x)
  local parts, key;
  if x = fail then return "null";
  elif x = true then return "true";
  elif x = false then return "false";
  elif IsInt(x) then return String(x);
  elif IsList(x) and Length(x) = 0 then return "[]";
  elif IsString(x) then return IGPBENCH_JsonString(x);
  elif IsList(x) then return Concatenation("[", JoinStringsWithSeparator(List(x, IGPBENCH_Json), ","), "]");
  elif IsRecord(x) then
    parts := [];
    for key in RecNames(x) do Add(parts, Concatenation(IGPBENCH_JsonString(key), ":", IGPBENCH_Json(x.(key)))); od;
    return Concatenation("{", JoinStringsWithSeparator(parts, ","), "}");
  fi;
  return IGPBENCH_JsonString(String(x));
end;;
IGPBENCH_Emit := function(out, status)
  Print("IGPBENCH_DATA:", IGPBENCH_Json(out), "\n");
  Print("IGPBENCH_RESULT:", status, "\n");
end;;
# n(C): product-one tuples in C_1 x ... x C_r (Frobenius formula, exact cyclotomics).
IGPBENCH_StructureConstant := function(t, cls)
  local sizes, r, total, chi, prod, i;
  sizes := SizesConjugacyClasses(t); r := Length(cls); total := 0;
  for chi in Irr(t) do
    prod := 1;
    for i in cls do prod := prod * chi[i]; od;
    total := total + prod / chi[1]^(r - 2);
  od;
  return Product(List(cls, i -> sizes[i])) / Size(t) * total;
end;;
# n_M(C): product-one tuples of M whose i-th entry fuses into class pos[i] of G
# (the Frobenius formula summed over the fused class tuples: multilinear in
# the class sums, so only the classes of M fusing into each C_i are visited).
IGPBENCH_FusedCount := function(tM, fus, pos)
  local sizes, irr, r, sets, total, psi, prod, j, s, c;
  sizes := SizesConjugacyClasses(tM); irr := Irr(tM); r := Length(pos);
  sets := List(pos, p -> Filtered([1..Length(fus)], c -> fus[c] = p));
  if ForAny(sets, s -> Length(s) = 0) then return 0; fi;
  total := 0;
  for psi in irr do
    prod := 1;
    for j in [1..r] do
      s := 0;
      for c in sets[j] do s := s + sizes[c] * psi[c]; od;
      prod := prod * s;
    od;
    total := total + prod / psi[1]^(r - 2);
  od;
  return total / Size(tM);
end;;
IGPBENCH_Rigidity := function(name, labels)
  local t0, out, t, names, lower, pos, ords, n, centre, bound, rows, m, tM, row, fus, cands, nM, best, f, p, lo, hi;
  t0 := Runtime();
  out := rec(table := name, gap_version := GAPInfo.Version, ctbllib_version := InstalledPackageVersion("ctbllib"), class_labels := labels);
  t := CharacterTable(name);
  if t = fail then
    out.error := Concatenation("ctbllib has no character table named ", name);
    IGPBENCH_Emit(out, "UNSUPPORTED"); return;
  fi;
  names := ClassNames(t);
  lower := List(names, LowercaseString);
  pos := List(labels, l -> Position(lower, LowercaseString(l)));
  out.order := Size(t);
  out.class_count := Length(names);
  out.irreducible_characters := Length(Irr(t));
  if fail in pos then
    out.error := Concatenation("unknown class label ", labels[Position(pos, fail)], " (not a class name of the ctbllib table ", name, ")");
    out.class_names_of_table := names;
    IGPBENCH_Emit(out, "NOT_VERIFIED"); return;
  fi;
  out.class_names := names{pos};
  out.class_positions := pos;
  ords := OrdersClassRepresentatives(t){pos};
  out.class_orders := ords;
  out.class_sizes := SizesConjugacyClasses(t){pos};
  out.centralizer_orders := SizesCentralizers(t){pos};
  if 1 in ords then
    out.error := "the class vector contains the identity class";
    IGPBENCH_Emit(out, "NOT_VERIFIED"); return;
  fi;
  n := IGPBENCH_StructureConstant(t, pos);
  if not IsInt(n) or n < 0 then
    out.error := "the structure constant is not a non-negative integer";
    IGPBENCH_Emit(out, "UNSUPPORTED"); return;
  fi;
  out.structure_constant := n;
  out.normalized_structure_constant := String(n / Size(t));
  centre := Number(SizesConjugacyClasses(t), s -> s = 1);
  out.centre_order := centre;
  out.centreless := centre = 1;
  out.rational_classes := List(pos, p -> ForAll(PrimeResidues(OrdersClassRepresentatives(t)[p]), k -> PowerMap(t, k)[p] = p));
  out.class_power_orbits := List(pos, p -> Set(List(PrimeResidues(OrdersClassRepresentatives(t)[p]), k -> names[PowerMap(t, k)[p]])));
  out.bound := fail;
  out.maxes := fail;
  if out.centreless and n >= Size(t) then
    if not HasMaxes(t) then
      out.error := Concatenation("ctbllib stores no list of maximal subgroups (Maxes) for ", name);
      IGPBENCH_Emit(out, "UNSUPPORTED"); return;
    fi;
    out.maxes_count := Length(Maxes(t));
    bound := 0; rows := [];
    for m in Maxes(t) do
      tM := CharacterTable(m);
      if tM = fail then
        out.error := Concatenation("no ctbllib table for the maximal subgroup ", m, " of ", name);
        IGPBENCH_Emit(out, "UNSUPPORTED"); return;
      fi;
      if Size(t) mod Size(tM) <> 0 then
        out.error := Concatenation("the order of ", m, " does not divide the order of ", name);
        IGPBENCH_Emit(out, "UNSUPPORTED"); return;
      fi;
      row := rec(name := m, order := Size(tM), index := Size(t) / Size(tM));
      if ForAny(ords, o -> not o in OrdersClassRepresentatives(tM)) then
        row.n_M := 0;
        row.fusion := "not_needed";
        row.missing_orders := Filtered(Set(ords), o -> not o in OrdersClassRepresentatives(tM));
      else
        fus := GetFusionMap(tM, t);
        if fus <> fail then
          nM := IGPBENCH_FusedCount(tM, fus, pos);
          row.fusion := "stored";
        else
          cands := PossibleClassFusions(tM, t);
          if cands = fail or Length(cands) = 0 then
            out.error := Concatenation("no class fusion of ", m, " into ", name, " is stored or computable");
            IGPBENCH_Emit(out, "UNSUPPORTED"); return;
          fi;
          best := 0;
          for f in cands do
            nM := IGPBENCH_FusedCount(tM, f, pos);
            if not IsInt(nM) or nM < 0 then best := fail; break; fi;
            if nM > best then best := nM; fi;
          od;
          nM := best;
          row.fusion := "possible-max";
          row.fusion_candidates := Length(cands);
        fi;
        if nM = fail or not IsInt(nM) or nM < 0 then
          out.error := Concatenation("the fused product-one count in ", m, " is not a non-negative integer");
          IGPBENCH_Emit(out, "UNSUPPORTED"); return;
        fi;
        row.n_M := nM;
      fi;
      bound := bound + row.index * row.n_M;
      Add(rows, row);
    od;
    out.bound := bound;
    out.maxes := rows;
  fi;
  out.elapsed_ms := Runtime() - t0;
  # The marker follows the decision rule of the Python side: |Ni^in(C)| in [lo, hi] must be {1}.
  if out.bound <> fail then
    lo := Int((Maximum(n - out.bound, 0) + Size(t) - 1) / Size(t));
    hi := Int(n / Size(t));
  else
    lo := 0; hi := 0;
  fi;
  if out.centreless and ForAll(out.rational_classes, x -> x) and lo = 1 and hi = 1 then
    IGPBENCH_Emit(out, "VERIFIED");
  else
    IGPBENCH_Emit(out, "NOT_VERIFIED");
  fi;
end;;
IGPBENCH_Rigidity({table}, [{labels}]);
'''


def _gap_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def gap_script(table: str, labels: Sequence[str]) -> str:
    return _GAP_SCRIPT.replace("{table}", _gap_string(table)).replace("{labels}", ", ".join(_gap_string(label) for label in labels))


# --------------------------------------------------------------------------
# decision
# --------------------------------------------------------------------------

def _ceil_div(a: int, b: int) -> int:
    return -((-a) // b)


def _data_record(result: Any) -> dict[str, Any] | None:
    for item in result.data:
        if isinstance(item, Mapping):
            return dict(item)
    return None


def _decide(data: dict[str, Any], table: str, labels: Sequence[str]) -> VerificationResult:
    """Apply the decision rule of the module docstring to the GAP data."""

    evidence: dict[str, Any] = {"table": table, "class_labels": list(labels), "theorem": THEOREM, "hypotheses": list(HYPOTHESES)}
    evidence.update({k: v for k, v in data.items() if k != "error"})
    try:
        order = int(data["order"])
        n = int(data["structure_constant"])
        centreless = bool(data["centreless"])
        rational = [bool(x) for x in data["rational_classes"]]
        class_names = [str(x) for x in data["class_names"]]
        orbits = data.get("class_power_orbits") or [[] for _ in class_names]
        bound = data.get("bound")
    except (KeyError, TypeError, ValueError) as exc:
        return unsupported(f"GAP returned incomplete data for the rigidity certificate: {exc}", **evidence)
    hi = n // order
    evidence["generating_inner_count_upper"] = hi
    failures: list[str] = []
    if not centreless:
        failures.append(f"the centre of {table} has order {data.get('centre_order')} (classes of size 1); the theorem needs Z(G) = 1")
    irrational = [f"{name} (Galois orbit {sorted(str(o) for o in orbit)})" for name, ok, orbit in zip(class_names, rational, orbits) if not ok]
    if irrational:
        failures.append("non-rational class(es): " + ", ".join(irrational))
    if hi == 0:
        failures.append(f"n(C) = {n} < |G| = {order}: the class vector contains no generating product-one tuple")

    resolution: str | None = None
    interval: list[int] | None = None
    undecided: str | None = None
    inconsistent: str | None = None
    if centreless and hi >= 1:
        if bound is None:
            undecided = "the maximal-subgroup bound was not computed"
        else:
            b = int(bound)
            lo = _ceil_div(max(n - b, 0), order)
            interval = [lo, hi]
            evidence["inner_classes_interval"] = interval
            evidence["nongenerating_upper_bound"] = b
            if lo > hi:
                inconsistent = f"the bound b = {b} leaves no multiple of |G| in [n(C) - b, n(C)] = [{n - b}, {n}]"
            elif lo == hi == 1:
                resolution = "all_product_one_tuples_generate" if b == 0 else "maximal_subgroup_bound_exact"
                evidence["generating_inner_count"] = 1
            elif lo >= 2:
                if lo == hi:
                    evidence["generating_inner_count"] = lo
                failures.append(f"|Ni^in(C)| lies in [{lo}, {hi}] (n(C) = {n}, |G| = {order}, non-generation bound b = {b}): not rigid")
            else:
                undecided = f"|Ni^in(C)| lies in [{lo}, {hi}]: n(C) = {n}, |G| = {order}, non-generation bound b = {b}; the union bound over the {len(data.get('maxes') or [])} maximal subgroups does not decide"
    evidence["resolution"] = resolution
    evidence["rigid"] = resolution is not None
    evidence["all_classes_rational"] = not irrational

    if failures:
        message = "rigidity hypothesis fails: " + "; ".join(failures)
        if resolution is not None:
            message += f" (the class vector is rigid: |Ni^in(C)| = 1 with resolution {resolution})"
        return not_verified(message, **evidence)
    if inconsistent is not None:
        return unsupported(f"inconsistent character-table data: {inconsistent}", **evidence)
    if undecided is not None:
        return unsupported(f"rigidity not decided: {undecided}", **evidence)
    evidence["conclusion"] = (
        f"{table} has a regular realization over Q(T) with branch classes {tuple(class_names)}: the class vector is rationally rigid "
        f"(n(C) = |G| = {order}, non-generation bound {bound}, so |Ni^in(C)| = 1), every class is rational and Z(G) = 1 ({THEOREM})"
    )
    return verified(band=1, message=f"{table}: rationally rigid class vector {tuple(class_names)} of a centreless group; regular realization over Q(T) by the {THEOREM}", **evidence)


def certify(table: str, labels: Sequence[str]) -> VerificationResult:
    """Run the GAP certificate for ``labels`` on ``CharacterTable(table)`` and decide."""

    base = {"table": table, "class_labels": list(labels), "theorem": THEOREM}
    if not gap_available():
        return unsupported("GAP is unavailable; set IGPBENCH_GAP to a working executable with ctbllib", **base)
    result = run_gap(gap_script(table, labels), label=f"rigidity-{table_slug(table)}")
    data = _data_record(result)
    if data is None:
        message = result.message or "GAP did not complete the rigidity certificate"
        if "timeout" in message:
            message += " (IGPBENCH_GAP_TIMEOUT bounds the work)"
        return unsupported(message, **base)
    if "error" in data:
        evidence = {**base, **{k: v for k, v in data.items() if k != "error"}}
        if result.status == VerificationStatus.NOT_VERIFIED:
            return not_verified(str(data["error"]), **evidence)
        return unsupported(str(data["error"]), **evidence)
    return _decide(data, table, labels)


def make_verifier(table: str) -> Callable[[Mapping[str, Any]], VerificationResult]:
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            labels = parse_certificate_object(obj, table)
        except (WitnessError, TypeError, ValueError, AttributeError) as exc:
            return not_verified(f"invalid rigidity certificate object: {exc}", table=table)
        return certify(table, labels)

    return verify


def make_final_verifier(table: str) -> Callable[[Any], bool]:
    verify = make_verifier(table)

    def final(value: Any) -> bool:
        if not isinstance(value, Mapping):
            return False
        try:
            return verify(value).status == VerificationStatus.VERIFIED
        except Exception:
            return False

    return final


__all__ = [
    "CLASS_LABEL", "FUSION_KINDS", "HYPOTHESES", "MIN_LENGTH", "THEOREM",
    "certify", "gap_script", "make_final_verifier", "make_verifier", "parse_certificate_object", "parse_labels", "table_slug",
]
