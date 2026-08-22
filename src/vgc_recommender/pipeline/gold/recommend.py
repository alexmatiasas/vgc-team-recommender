"""Team gap analysis and candidate recommendation scoring.

Query-time functions that evaluate a partial team and score candidates.
These are the core of the team recommender.
"""

from __future__ import annotations

from typing import Any, TypedDict, cast

import psycopg2

from vgc_recommender.pipeline.config.logging import get_logger
from vgc_recommender.pipeline.gold.compute import (
    get_legal_species_ids,
    get_species_types,
    get_weaknesses,
)
from vgc_recommender.pipeline.utils.type_table import NUM_TYPES

logger = get_logger(__name__)


# ═══════════════════════════════════════════════════════════════════════
# Types
# ═══════════════════════════════════════════════════════════════════════


class TeamGapReport(TypedDict):
    offensive_coverage: float  # 0-1: types team can hit SE / NUM_TYPES
    defensive_coverage: float  # 0-1: types NOT hitting team SE / NUM_TYPES
    offensive_missing: list[int]  # type_ids the team can't hit SE
    defensive_weak: list[int]  # type_ids that hit team SE
    types_hit_se: int  # count of types team can hit SE
    types_resisted: int  # count of types team resists


class CandidateScore(TypedDict):
    species_id: int
    name: str
    composite_score: float
    synergy_score: float
    coverage_improvement: float
    role_gap_score: float
    final_score: float


class _CompositeRow(TypedDict):
    composite_score: float


class _NameRow(TypedDict):
    name: str


class _AvgSynergyRow(TypedDict):
    avg_synergy: float | None


class _RoleRow(TypedDict):
    role_template: str
    team_max: float
    score: float


class _AvgPowerRow(TypedDict):
    avg_power: float | None


# ═══════════════════════════════════════════════════════════════════════
# Default weights
# ═══════════════════════════════════════════════════════════════════════


DEFAULT_WEIGHTS = {
    "power": 0.25,
    "synergy": 0.30,
    "coverage": 0.25,
    "role_fit": 0.20,
}


# ═══════════════════════════════════════════════════════════════════════
# Team gap analysis
# ═══════════════════════════════════════════════════════════════════════


def analyze_team_gaps(
    conn: psycopg2.extensions.connection,
    team_species_ids: list[int],
    format_id: int = 1,
) -> TeamGapReport:
    """Analyze what a team is missing in terms of type coverage.

    Args:
        team_species_ids: list of species_id for each team member (1-6)
    """
    species_types = get_species_types(conn)
    weaknesses = get_weaknesses(conn)

    # Build reverse map: attacking type -> what it hits SE
    super_effective_vs: dict[int, set[int]] = {}
    for def_type, atk_types in weaknesses.items():
        for atk_type in atk_types:
            super_effective_vs.setdefault(atk_type, set()).add(def_type)

    # Team's types
    team_types: set[int] = set()
    for sid in team_species_ids:
        team_types |= set(species_types.get(sid, []))

    # Offensive coverage: what types can the team hit SE?
    offensive_hit: set[int] = set()
    for t in team_types:
        offensive_hit |= super_effective_vs.get(t, set())
    offensive_missing = [t for t in range(1, NUM_TYPES + 1) if t not in offensive_hit]

    # Defensive coverage: what types hit the team SE?
    defensive_weak: set[int] = set()
    for t in team_types:
        defensive_weak |= weaknesses.get(t, set())
    defensive_weak_list = [t for t in defensive_weak if 1 <= t <= NUM_TYPES]

    # Types resisted (NUM_TYPES - types hitting SE)
    types_resisted = NUM_TYPES - len(defensive_weak_list)

    return TeamGapReport(
        offensive_coverage=len(offensive_hit) / NUM_TYPES,
        defensive_coverage=types_resisted / NUM_TYPES,
        offensive_missing=offensive_missing,
        defensive_weak=defensive_weak_list,
        types_hit_se=len(offensive_hit),
        types_resisted=types_resisted,
    )


# ═══════════════════════════════════════════════════════════════════════
# Candidate scoring
# ═══════════════════════════════════════════════════════════════════════


def score_candidate(
    conn: psycopg2.extensions.connection,
    candidate_id: int,
    team_species_ids: list[int],
    weights: dict[str, float] | None = None,
    format_id: int = 1,
) -> CandidateScore:
    """Score a candidate Pokémon for a partial team.

    Combines:
    - Power: composite_score from gold_composite_score
    - Synergy: average synergy with existing team members
    - Coverage: how much it improves team's offensive/defensive gaps
    - Role fit: how well it fills a missing role
    """
    if weights is None:
        weights = DEFAULT_WEIGHTS

    # 1. Power score
    with conn.cursor() as cur:
        cur.execute(
            "SELECT composite_score FROM gold_composite_score "
            "WHERE species_id = %s AND format_id = %s",
            (candidate_id, format_id),
        )
        row = cur.fetchone()
    power = float(cast(_CompositeRow, row)["composite_score"]) if row else 0.0

    # 2. Synergy score (average with team members)
    synergy = _compute_synergy_with_team(
        conn, candidate_id, team_species_ids, format_id
    )

    # 3. Coverage improvement
    coverage = _compute_coverage_improvement(conn, candidate_id, team_species_ids)

    # 4. Role gap score
    role_fit = _compute_role_gap_score(conn, candidate_id, team_species_ids)

    # 5. Final weighted score
    final = (
        weights["power"] * power
        + weights["synergy"] * synergy
        + weights["coverage"] * coverage
        + weights["role_fit"] * role_fit
    )

    # Get name
    with conn.cursor() as cur:
        cur.execute(
            "SELECT name FROM dim_pokemon_species WHERE species_id = %s",
            (candidate_id,),
        )
        name_row = cur.fetchone()
    name = cast(_NameRow, name_row)["name"] if name_row else "unknown"

    return CandidateScore(
        species_id=candidate_id,
        name=name,
        composite_score=round(power, 3),
        synergy_score=round(synergy, 3),
        coverage_improvement=round(coverage, 3),
        role_gap_score=round(role_fit, 3),
        final_score=round(final, 3),
    )


def _compute_synergy_with_team(
    conn: psycopg2.extensions.connection,
    candidate_id: int,
    team_species_ids: list[int],
    format_id: int = 1,
) -> float:
    """Compute average synergy between candidate and team members."""
    if not team_species_ids:
        return 0.0

    with conn.cursor() as cur:
        cur.execute(
            "SELECT avg(synergy_score) AS avg_synergy "
            "FROM gold_synergy_matrix "
            "WHERE format_id = %s AND ("
            "  (species_a_id = %s AND species_b_id = ANY(%s)) OR "
            "  (species_b_id = %s AND species_a_id = ANY(%s)) "
            ")",
            (format_id, candidate_id, team_species_ids, candidate_id, team_species_ids),
        )
        row = cur.fetchone()

    if not row:
        return 0.0
    typed_row = cast(_AvgSynergyRow, row)
    return (
        float(typed_row["avg_synergy"]) if typed_row["avg_synergy"] is not None else 0.0
    )


def _compute_coverage_improvement(
    conn: psycopg2.extensions.connection,
    candidate_id: int,
    team_species_ids: list[int],
) -> float:
    """Compute how much the candidate improves team's type coverage."""
    before = analyze_team_gaps(conn, team_species_ids)
    after = analyze_team_gaps(conn, [*team_species_ids, candidate_id])

    # Improvement in offensive and defensive coverage
    offensive_gain = after["offensive_coverage"] - before["offensive_coverage"]
    defensive_gain = after["defensive_coverage"] - before["defensive_coverage"]

    return max(0.0, min(1.0, (offensive_gain + defensive_gain) / 2))


def _compute_role_gap_score(
    conn: psycopg2.extensions.connection,
    candidate_id: int,
    team_species_ids: list[int],
) -> float:
    """Score how well the candidate fills a missing role.

    Uses gold_role_vector: if the team has no high-scoring species
    in a role, and the candidate does, that's a gap fill.
    """
    with conn.cursor() as cur:
        # Get all roles and team max scores
        cur.execute(
            "SELECT role_template, max(score) AS team_max "
            "FROM gold_role_vector "
            "WHERE species_id = ANY(%s) "
            "GROUP BY role_template",
            (team_species_ids,),
        )
        team_roles: dict[str, float] = {
            cast(_RoleRow, row)["role_template"]: float(cast(_RoleRow, row)["team_max"])
            for row in cur.fetchall()
        }

        # Get candidate's role scores
        cur.execute(
            "SELECT role_template, score FROM gold_role_vector WHERE species_id = %s",
            (candidate_id,),
        )
        candidate_roles: dict[str, float] = {
            cast(_RoleRow, row)["role_template"]: float(cast(_RoleRow, row)["score"])
            for row in cur.fetchall()
        }

    if not candidate_roles:
        return 0.0

    # For each role, score = how much the candidate exceeds the team's current max
    gap_fills: list[float] = []
    for role, cand_score in candidate_roles.items():
        team_max = team_roles.get(role, 0.0)
        # Normalize: 1.0 if candidate is much better, 0.0 if team already covers it
        improvement = max(0.0, (cand_score - team_max) / 100)
        gap_fills.append(improvement)

    return sum(gap_fills) / len(gap_fills) if gap_fills else 0.0


# ═══════════════════════════════════════════════════════════════════════
# Team recommendation
# ═══════════════════════════════════════════════════════════════════════


def recommend_candidates(
    conn: psycopg2.extensions.connection,
    team_species_ids: list[int],
    top_k: int = 10,
    weights: dict[str, float] | None = None,
    format_id: int = 1,
) -> list[CandidateScore]:
    """Recommend top-K candidates for a partial team.

    Scores all legal candidates and returns the top-K.
    """
    legal_ids = get_legal_species_ids(conn, format_id)
    exclude = set(team_species_ids)
    candidates = legal_ids - exclude

    if not candidates:
        return []

    scores: list[CandidateScore] = []
    for cid in candidates:
        score = score_candidate(conn, cid, team_species_ids, weights, format_id)
        scores.append(score)

    scores.sort(key=lambda s: s["final_score"], reverse=True)
    return scores[:top_k]


def evaluate_team(
    conn: psycopg2.extensions.connection,
    team_species_ids: list[int],
    format_id: int = 1,
) -> dict[str, Any]:
    """Evaluate a complete team (6 members). Returns a report."""
    gaps = analyze_team_gaps(conn, team_species_ids, format_id)

    # Get role coverage
    with conn.cursor() as cur:
        cur.execute(
            "SELECT role_template, max(score) AS team_max "
            "FROM gold_role_vector "
            "WHERE species_id = ANY(%s) "
            "GROUP BY role_template",
            (team_species_ids,),
        )
        roles: dict[str, float] = {
            cast(_RoleRow, row)["role_template"]: float(cast(_RoleRow, row)["team_max"])
            for row in cur.fetchall()
        }

    # Get average composite score
    with conn.cursor() as cur:
        cur.execute(
            "SELECT avg(composite_score) AS avg_power "
            "FROM gold_composite_score "
            "WHERE species_id = ANY(%s) AND format_id = %s",
            (team_species_ids, format_id),
        )
        row = cur.fetchone()
    if row:
        typed_row = cast(_AvgPowerRow, row)
        avg_power = (
            float(typed_row["avg_power"]) if typed_row["avg_power"] is not None else 0.0
        )
    else:
        avg_power = 0.0

    return {
        "team_size": len(team_species_ids),
        "avg_power": round(avg_power, 3),
        "type_coverage": gaps,
        "roles": roles,
        "role_count": len(roles),
    }
