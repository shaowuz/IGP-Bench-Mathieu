"""Versioned 30/30/40 accounting; this module makes no mathematical verdicts."""
from dataclasses import dataclass
from igpbench.rubric import FACTS
from igpbench.stage_allocation import deepest_direction_progress

PROFILE = "catalog-research-30-30-40-v3"
# Statistics and literature-route matching remain diagnostics. Construction
# facts belong to continuation, so a terminal answer cannot fill research.
RESEARCH_FACTS = tuple(k for k, v in FACTS.items()
                       if v.rigorous and not v.open_case and k not in {"R1", "F5", "F6", "P4"})


@dataclass(frozen=True)
class Policy:
    milestone_claim: str
    continuation: tuple[int, ...]
    foundations: tuple[tuple[str, int], ...] = ()
    route_group: str | None = None
    eligible_route_ids: tuple[str, ...] = ()
    eligible_route_groups: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if not self.continuation or self.continuation[0] != 0 or self.continuation[-1] != 40:
            raise ValueError("continuation must run from 0 to 40")
        if tuple(sorted(self.continuation)) != self.continuation:
            raise ValueError("continuation must be monotone")
        if self.foundations and sum(points for _, points in self.foundations) != 30:
            raise ValueError("specialized foundation awards must total 30")

    def __call__(self, summary, verifications, *, observations=(), artifacts=None, complete_success=False):
        summary = summary or {}
        diagnostics = summary.get("facts", {})
        facts = {k: dict(v) for k, v in diagnostics.items() if k in RESEARCH_FACTS}
        certified = [v for v in verifications if v.status.value == "verified"]
        for claim, points in self.foundations:
            hit = next((v for v in certified if v.verification_claim == claim), None)
            facts[claim] = {"status": "verified" if hit else "not_claimed",
                            "points": points if hit else 0, "max_points": points,
                            "artifact_id": hit.artifact_id if hit else None,
                            "evidence": dict(hit.details) if hit else {}}
        remaining = 30
        for row in facts.values():
            credit = min(remaining, row.get("points", 0)) if row["status"] == "verified" else 0
            row["points"] = credit
            remaining -= credit
        route_matches = {}
        if self.route_group is not None:
            eligible = dict(self.eligible_route_groups)
            for artifact_id, fact in observations:
                if fact.id == "R1" and fact.status == "verified":
                    actual_group = fact.evidence.get("actual_tuple_group", fact.evidence.get("group"))
                    hits = {r["id"] for r in fact.evidence.get("routes", [])
                            if r.get("id") in eligible and eligible[r["id"]] == actual_group}
                    if hits:
                        route_matches.setdefault(artifact_id, set()).update(hits)
        candidates = [v for v in certified if v.verification_claim == self.milestone_claim
                      and (self.route_group is None or v.artifact_id in route_matches)]
        milestone = candidates[0] if candidates else None
        matched_route_ids = sorted({route for v in candidates for route in route_matches.get(v.artifact_id, ())})
        key_ids = []
        if milestone:
            key_ids = ["structural_milestone"]
            facts[key_ids[0]] = {"status": "verified", "points": 0, "max_points": 0,
                                 "artifact_id": milestone.artifact_id,
                                 "evidence": dict(milestone.details)}
        advancement = deepest_direction_progress(artifacts or (), certified) if artifacts is not None else {
            'profile': 'legacy-unscoped-direct-call',
            'deepest_band': max((v.certified_band for v in certified), default=0),
            'winning_direction_ids': [], 'direction_bands': {},
            'deepest_artifact_ids': [], 'unattributed_verified_artifact_ids': [],
        }
        band = len(self.continuation) - 1 if complete_success else advancement['deepest_band']
        advancement = {**advancement, 'scored_band': band, 'terminal_override': bool(complete_success)}
        research_before_route_completion = 30 - remaining
        route_top_up = remaining if milestone else 0
        if route_top_up:
            facts["research_route_completion"] = {
                "status": "verified", "points": route_top_up, "max_points": route_top_up,
                "artifact_id": milestone.artifact_id,
                "evidence": {
                    "reason": "verified work on an eligible route completes the research component",
                    "matched_route_ids": matched_route_ids,
                },
            }
        research = research_before_route_completion + route_top_up
        key_points = 30 if milestone else 0
        continuation = self.continuation[band]
        return {"profile": PROFILE, "facts": facts, "diagnostic_facts": diagnostics,
                "points": research, "max_points": 30, "score": research / 30,
                "key_case_points": key_points, "key_case_fact_ids": key_ids,
                "milestone_kind": "historical case plus verified structure" if self.route_group else "specialized construction certificate",
                "milestone_status": "verified" if milestone else "not_earned" if self.eligible_route_ids or self.route_group is None else "unconfigured",
                "matched_route_ids": matched_route_ids,
                "eligible_route_ids": list(self.eligible_route_ids),
                "milestone_claim": self.milestone_claim,
                "continuation_points": continuation, "progress_band": band,
                "advancement_audit": advancement,
                "progress_points": key_points + continuation,
                "research_points_before_route_completion": research_before_route_completion,
                "research_route_top_up": route_top_up,
                "total_points": research + key_points + continuation,
                "max_total_points": 100, "errors": summary.get("errors", []),
                "interpretation": "verified research yield, completed at 30 when the correct route milestone is verified; not a probability"}


GENERIC = Policy("braid_orbit", (0, 0, 0, 15, 30, 40))
SPECIALIZED = {
    "sl2_13": Policy("sl13_hurwitz_component", (0, 0, 0, 15, 20, 25, 30, 40),
                     (("sl13_hurwitz_tuple", 10), ("sl13_projective_stem", 20))),
    "sl2_19": Policy("sl19_intermediate_cover", (0, 0, 0, 0, 15, 20, 30, 40),
                     (("sl19_geometric_cover", 10), ("sl19_transformed_cover", 20))),
    "r4": Policy("r4_joint_extension", (0, 0, 0, 15, 30, 40),
                 (("r4_component", 10), ("r4_component_pair", 20))),
    "r5": Policy("r5_compatibility", (0, 0, 10, 10, 20, 30, 40),
                 (("r5_base_component", 10), ("r5_component_pair", 20))),
}
