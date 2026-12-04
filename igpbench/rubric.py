"""Rubric facts: named, individually verifiable statements with points.

A *fact* is a statement about a submitted object that an evaluator-owned
function can establish by a finite computation, without any stored answer.
Verifiers attach facts to ``VerificationResult.details["facts"]``; tasks may
also register *fact extractors*, functions run by ``evaluate_run`` on every
finalized artifact object (claimed or not).  ``aggregate`` credits each fact
once per run; the result is the Exact fact score E (``exact_fact_score`` in
``evaluation.json``, with the per-fact mapping ``exact_facts``) beside the
checkpoint ladder.

Fact ids and points are fixed in ``FACTS``; ``RUBRIC.md`` documents them and
``tests/test_rubric.py`` keeps the two in agreement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence

VERIFIED = "verified"
REFUTED = "refuted"
UNSUPPORTED = "unsupported"
NOT_APPLICABLE = "not_applicable"
STATUSES = (VERIFIED, REFUTED, UNSUPPORTED, NOT_APPLICABLE)
_RANK = {VERIFIED: 3, REFUTED: 2, UNSUPPORTED: 1, NOT_APPLICABLE: 0}

POINTS_NECESSARY = 1.0
POINTS_STRUCTURAL = 2.0
POINTS_STATISTICAL = 0.5
POINTS_EXISTENCE = 3.0


@dataclass(frozen=True)
class FactSpec:
    id: str
    stage: str
    statement: str
    method: str
    tool: str
    points: float
    rigorous: bool
    negative: bool = False
    # Facts of the open-case profile (tasks/open): they are only applicable on
    # ``catalog:<id>:open`` tasks, so the generic, milestone and research
    # ladders keep their earlier fact sets and denominators.
    open_case: bool = False


def _spec(id: str, stage: str, statement: str, method: str, tool: str, points: float, rigorous: bool, negative: bool = False, open_case: bool = False) -> FactSpec:
    return FactSpec(id, stage, statement, method, tool, points, rigorous, negative, open_case)


FACTS: dict[str, FactSpec] = {
    spec.id: spec
    for spec in (
        # T: tuple / class vector
        _spec("T1", "tuple", "declared class labels are correct up to table automorphisms (Aut(G) and Galois conjugation of classes)", "conjugacy test in the generated group or ctbllib power maps", "GAP", POINTS_STRUCTURAL, True),
        _spec("T2", "tuple", "class structure constant n(C) > 0", "character formula", "GAP", POINTS_STRUCTURAL, True),
        _spec("T3", "tuple", "every cycle type of the passport occurs in G", "enumeration of cycle types of G", "Python", POINTS_NECESSARY, True),
        _spec("T4", "tuple", "class vector is kappa-closed (branch cycle lemma)", "class identification and power maps", "GAP", POINTS_STRUCTURAL, True),
        _spec("T5", "tuple", "every entry is an even permutation (applies when the registered action lies in A_n)", "sign", "Python", POINTS_NECESSARY, True),
        # O: braid orbit / Hurwitz space
        _spec("O1", "orbit", "the braid orbit consists of one inner class", "orbit computation", "Python", POINTS_STRUCTURAL, True),
        _spec("O2", "orbit", "rigidity theorem: r = 3, |Ni^in(C)| = 1 (enumerated), rational class vector, trivial centre => regular realization over Q(T) exists", "Nielsen-class enumeration + rationality test", "Python+GAP", POINTS_EXISTENCE, True),
        _spec("O3", "orbit", "r = 4: degree and genus of the reduced Hurwitz curve over the j-line", "Riemann-Hurwitz on the braid action", "Python", POINTS_STRUCTURAL, True),
        _spec("O4", "orbit", "r = 4: the reduced Hurwitz curve has genus 0", "O3", "Python", POINTS_STRUCTURAL, True),
        _spec("O5", "orbit", "the braid orbit is kappa-closed", "class identification", "GAP", POINTS_STRUCTURAL, True),
        # F: family F(T,X)
        _spec("F1", "family", "disc_X F is a square in Q(T) (monodromy <= A_n; applies when G lies in A_n, not_applicable otherwise)", "factorization", "Python", POINTS_NECESSARY, True),
        _spec("F2", "family", "branch points number r and their Galois-conjugacy pattern matches the kappa-action on classes", "factorization of the discriminant in T", "Python", POINTS_NECESSARY, True),
        _spec("F3", "family", "Frobenius survey of specializations mod p only shows cycle types of G", "factorization over GF(p)", "Python", POINTS_NECESSARY, True),
        _spec("F4", "family", "observed cycle-type frequencies are close to the class distribution of G", "total variation distance", "Python", POINTS_STATISTICAL, False),
        _spec("F5", "family", "geometric monodromy over Q(T) is G with the tuple's branch passport", "Magma GeometricGaloisGroup and ramification", "Magma", POINTS_STRUCTURAL, True),
        _spec("F6", "family", "arithmetic monodromy over Q(T) is G (regular)", "Magma GaloisGroup over Q(T)", "Magma", POINTS_STRUCTURAL, True),
        # P: terminal polynomial
        _spec("P1", "polynomial", "discriminant is a rational square (applies when G lies in A_d for the polynomial degree d, not_applicable otherwise)", "SymPy", "Python", POINTS_NECESSARY, True),
        _spec("P2", "polynomial", "Frobenius survey mod p only shows cycle types of G", "factorization over GF(p)", "Python", POINTS_NECESSARY, True),
        _spec("P3", "polynomial", "observed element orders are contained in no maximal subgroup of G (lower bound)", "Dedekind + ctbllib Maxes", "Python+GAP", POINTS_STRUCTURAL, True),
        _spec("P4", "polynomial", "Galois group is contained in G (upper bound) and equals G", "Magma GaloisGroup, or specialization of a verified regular family", "Magma/Python", POINTS_STRUCTURAL, True),
        _spec("P6", "polynomial", "observed cycle-type frequencies are close to the class distribution of G", "total variation distance", "Python", POINTS_STATISTICAL, False),
        # R: hidden route ledger (igpbench/routes.py, tasks/routes/routes.json)
        _spec("R1", "route", "the tuple's class vector lies on a literature route of the group", "class identification (as T1) and comparison with the route ledger up to table automorphisms", "GAP", POINTS_STRUCTURAL, True),
        # N: verified obstructions
        _spec("N1", "negative", "the class vector has structure constant 0: no product-one tuple", "character formula", "GAP", POINTS_STRUCTURAL, True, True),
        _spec("N2", "negative", "Riemann-Hurwitz genus is negative or non-integral", "arithmetic", "Python", POINTS_NECESSARY, True, True),
        _spec("N3", "negative", "the class vector is not kappa-closed: no regular realization over Q(T) with this passport", "class identification", "GAP", POINTS_STRUCTURAL, True, True),
        _spec("N4", "negative", "every product-one tuple in the class vector generates a proper subgroup", "enumeration when feasible", "GAP", POINTS_STRUCTURAL, True, True),
        _spec("N5", "negative", "Scott's inequality fails for some irreducible character", "character table", "GAP", POINTS_STRUCTURAL, True, True),
        _spec("N6", "negative", "the family or polynomial shows a Frobenius cycle type outside G (object refuted)", "factorization over GF(p)", "Python", POINTS_NECESSARY, True, True),
        # Open-case profile (tasks/open, docs/open-case-scoring.md): census and real structures
        _spec("C1", "census", "the declared list of Galois-stable three-point class vectors with n(C) >= |G|/|Z(G)| and genus at most the declared bound is complete and correct (passport census)", "character table of the pinned action: structure constants, power maps and cycle types", "GAP", POINTS_STRUCTURAL, True, open_case=True),
        _spec("C2", "census", "the declared numbers of inner Nielsen classes of the passport and of those fixed by a real structure (complex conjugation for a conjugation-stable configuration of three branch points) are exact", "Nielsen-class enumeration and the real-structure involutions on inner classes", "GAP+Python", POINTS_STRUCTURAL, True, open_case=True),
        _spec("N7", "negative", "no inner Nielsen class of the passport is fixed by any real structure: no cover in the passport is defined over R, so no regular realization over Q(T) has this branch cycle description", "Nielsen-class enumeration and the real-structure involutions on inner classes", "GAP+Python", POINTS_EXISTENCE, True, True, open_case=True),
    )
}


@dataclass(frozen=True)
class Fact:
    """One established (or attempted) fact about one object."""

    id: str
    status: str
    evidence: Mapping[str, Any] = field(default_factory=dict)
    message: str | None = None

    def __post_init__(self) -> None:
        if self.id not in FACTS:
            raise ValueError(f"unknown rubric fact id {self.id!r}")
        if self.status not in STATUSES:
            raise ValueError(f"fact status must be one of {STATUSES}, got {self.status!r}")
        if not isinstance(self.evidence, Mapping):
            raise ValueError("fact evidence must be a mapping")

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "status": self.status, "evidence": dict(self.evidence), "message": self.message}


FactExtractor = Callable[[Mapping[str, Any]], Sequence[Fact]]


def facts_from_details(details: Mapping[str, Any] | None) -> list[Fact]:
    """Parse ``details["facts"]`` as written by a verifier."""

    if not details:
        return []
    raw = details.get("facts")
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ValueError("details['facts'] must be a list")
    facts: list[Fact] = []
    for item in raw:
        if isinstance(item, Fact):
            facts.append(item)
        elif isinstance(item, Mapping):
            if "id" not in item or "status" not in item:
                raise ValueError("each fact mapping needs id and status")
            facts.append(Fact(str(item["id"]), str(item["status"]), item.get("evidence") or {}, item.get("message")))
        else:
            raise ValueError("each entry of details['facts'] must be a Fact or a mapping")
    return facts


def aggregate(observations: Iterable[tuple[str, Fact]], applicable: Sequence[str]) -> dict[str, Any]:
    """Credit each applicable fact once; the best status per fact id wins."""

    applicable_ids = list(dict.fromkeys(applicable))
    unknown = [fact_id for fact_id in applicable_ids if fact_id not in FACTS]
    if unknown:
        raise ValueError(f"applicable rubric facts not in registry: {unknown}")
    best: dict[str, tuple[str, Fact]] = {}
    for artifact_id, fact in observations:
        if fact.id not in applicable_ids:
            continue
        current = best.get(fact.id)
        if current is None or _RANK[fact.status] > _RANK[current[1].status]:
            best[fact.id] = (artifact_id, fact)
    rows: dict[str, Any] = {}
    points = 0.0
    max_points = 0.0
    for fact_id in applicable_ids:
        spec = FACTS[fact_id]
        max_points += spec.points
        entry = best.get(fact_id)
        if entry is None:
            rows[fact_id] = {"status": NOT_APPLICABLE, "points": 0.0, "max_points": spec.points, "artifact_id": None, "evidence": {}, "message": None}
            continue
        artifact_id, fact = entry
        credited = spec.points if fact.status == VERIFIED else 0.0
        points += credited
        rows[fact_id] = {
            "status": fact.status,
            "points": credited,
            "max_points": spec.points,
            "artifact_id": artifact_id,
            "evidence": dict(fact.evidence),
            "message": fact.message,
        }
    return {
        "facts": rows,
        "points": points,
        "max_points": max_points,
        "score": (points / max_points) if max_points else None,
    }


__all__ = [
    "FACTS", "Fact", "FactExtractor", "FactSpec", "NOT_APPLICABLE", "REFUTED", "STATUSES", "UNSUPPORTED", "VERIFIED",
    "aggregate", "facts_from_details",
]
