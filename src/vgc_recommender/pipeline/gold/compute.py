"""Gold layer — heuristic calculations using base stats and type coverage.

These are Phase 1 approximations. Real composite score and synergy will use
Pikalytics usage data and tournament results (Phase 2).
"""

from __future__ import annotations

from datetime import date
from typing import Any, TypedDict, cast

import psycopg2

from vgc_recommender.pipeline.config.logging import get_logger

logger = get_logger(__name__)


# ═══════════════════════════════════════════════════════════════════════
# Row types — typed wrappers for RealDictRow (which is untyped)
# ═══════════════════════════════════════════════════════════════════════


class _BstRow(TypedDict):
    species_id: int
    bst: int


class _SpeciesTypeRow(TypedDict):
    species_id: int
    type_id: int


class _WeaknessRow(TypedDict):
    defending_type_id: int
    attacking_type_id: int


class _RoleRow(TypedDict):
    species_id: int
    base_hp: int
    base_atk: int
    base_def: int
    base_spatk: int
    base_spdef: int
    base_spe: int


# ═══════════════════════════════════════════════════════════════════════
# SQL constants
# ═══════════════════════════════════════════════════════════════════════

SQLUPSERT_COMPOSITE = """
    INSERT INTO gold_composite_score
        (species_id, format_id, region_id, snapshot_date, composite_score)
    VALUES (%s, %s, %s, %s, %s)
    ON CONFLICT (species_id, format_id, region_id, snapshot_date)
    DO UPDATE SET composite_score = EXCLUDED.composite_score
"""

SQLUPSERT_SYNERGY = """
    INSERT INTO gold_synergy_matrix
        (species_a_id, species_b_id, format_id, synergy_score, sample_size)
    VALUES (%s, %s, %s, %s, NULL)
    ON CONFLICT (species_a_id, species_b_id, format_id)
    DO UPDATE SET synergy_score = EXCLUDED.synergy_score
"""

SQLUPSERT_ROLE = """
    INSERT INTO gold_role_vector (species_id, role_template, score)
    VALUES (%s, %s, %s)
    ON CONFLICT (species_id, role_template)
    DO UPDATE SET score = EXCLUDED.score
"""


# ═══════════════════════════════════════════════════════════════════════
# Composite score — normalized BST (0-1)
# ═══════════════════════════════════════════════════════════════════════


def compute_composite_score(conn: psycopg2.extensions.connection) -> int:
    """Compute composite_score for all species based on Base Stat Total.

    Normalizes BST to 0-1 range. Max possible BST = 255*6 = 1530,
    but real max is ~1000 (e.g. Arceus). We use a dynamic max from the data.
    """
    logger.info("computing_composite_score")
    today = date.today().isoformat()

    with conn.cursor() as cur:
        cur.execute(
            "SELECT species_id, "
            "(base_hp + base_atk + base_def + base_spatk + base_spdef + base_spe) "
            "AS bst FROM dim_pokemon_species"
        )
        raw_rows = cur.fetchall()

    if not raw_rows:
        logger.warning("composite_score_no_species")
        return 0

    rows = cast(list[_BstRow], raw_rows)
    max_bst = max(r["bst"] for r in rows)
    if max_bst == 0:
        return 0

    inserted = 0
    with conn.cursor() as cur:
        for row in rows:
            score = round(row["bst"] / max_bst, 3)
            cur.execute(
                SQLUPSERT_COMPOSITE,
                (row["species_id"], 1, 0, today, score),
                # format_id=1, region_id=0 (global)
            )
            inserted += 1

    conn.commit()
    logger.info("composite_score_computed species=%d max_bst=%d", inserted, max_bst)
    return inserted


# ═══════════════════════════════════════════════════════════════════════
# Synergy matrix — type coverage complementarity
# ═══════════════════════════════════════════════════════════════════════


def _get_species_types(
    conn: psycopg2.extensions.connection,
) -> dict[int, list[int]]:
    """Get types for each species: {species_id: [type_id, ...]}"""
    with conn.cursor() as cur:
        cur.execute("SELECT species_id, type_id FROM species_type")
        raw_rows = cur.fetchall()

    result: dict[int, list[int]] = {}
    for row in raw_rows:
        r = cast(_SpeciesTypeRow, row)
        result.setdefault(r["species_id"], []).append(r["type_id"])
    return result


def _get_weaknesses(
    conn: psycopg2.extensions.connection,
) -> dict[int, set[int]]:
    """For each defending type, get attacking types that are super effective.

    Returns: {defending_type_id: {attacking_type_ids...}}
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT defending_type_id, attacking_type_id "
            "FROM dim_type_effectiveness WHERE multiplier = 2.0"
        )
        raw_rows = cur.fetchall()

    result: dict[int, set[int]] = {}
    for row in raw_rows:
        r = cast(_WeaknessRow, row)
        result.setdefault(r["defending_type_id"], set()).add(r["attacking_type_id"])
    return result


def compute_synergy_matrix(conn: psycopg2.extensions.connection) -> int:
    """Compute synergy between all species pairs based on type coverage.

    Score: -1 (terrible) to 1 (great).
    Positive = B covers A's weaknesses AND A covers B's weaknesses.
    Negative = both share weaknesses (easy to counter).
    """
    logger.info("computing_synergy_matrix")

    species_types = _get_species_types(conn)
    weaknesses = _get_weaknesses(conn)

    # Build reverse map: for each type, what types are weak to it
    # {attacking_type_id: {defending_type_ids...}}
    super_effective_vs: dict[int, set[int]] = {}
    for def_type, atk_types in weaknesses.items():
        for atk_type in atk_types:
            super_effective_vs.setdefault(atk_type, set()).add(def_type)

    species_ids = sorted(species_types.keys())
    inserted = 0

    with conn.cursor() as cur:
        for i, sid_a in enumerate(species_ids):
            types_a = set(species_types[sid_a])
            # What types hit A super effectively
            weaknesses_a: set[int] = set()
            for t in types_a:
                weaknesses_a |= super_effective_vs.get(t, set())

            for sid_b in species_ids[i + 1 :]:
                types_b = set(species_types[sid_b])
                weaknesses_b: set[int] = set()
                for t in types_b:
                    weaknesses_b |= super_effective_vs.get(t, set())

                shared_weak = len(weaknesses_a & weaknesses_b)

                coverage = 0
                for w in weaknesses_a:
                    if w in types_b:
                        coverage += 1
                for w in weaknesses_b:
                    if w in types_a:
                        coverage += 1

                total_weak = max(len(weaknesses_a) + len(weaknesses_b), 1)
                raw_score = (coverage - shared_weak) / total_weak
                synergy = max(-1.0, min(1.0, round(raw_score, 3)))

                cur.execute(
                    SQLUPSERT_SYNERGY,
                    (sid_a, sid_b, 1, synergy),  # format_id=1
                )
                inserted += 1

    conn.commit()
    logger.info("synergy_matrix_computed pairs=%d", inserted)
    return inserted


# ═══════════════════════════════════════════════════════════════════════
# Role vector — stat distribution -> role archetype
# ═══════════════════════════════════════════════════════════════════════


def _role_physical_attacker(s: _RoleRow) -> float:
    return float(s["base_atk"] + s["base_spe"])


def _role_special_attacker(s: _RoleRow) -> float:
    return float(s["base_spatk"] + s["base_spe"])


def _role_physical_wall(s: _RoleRow) -> float:
    return float(s["base_hp"] + s["base_def"])


def _role_special_wall(s: _RoleRow) -> float:
    return float(s["base_hp"] + s["base_spdef"])


def _role_mixed_tank(s: _RoleRow) -> float:
    return float(s["base_hp"] + s["base_def"] + s["base_spdef"])


def _role_fast_support(s: _RoleRow) -> float:
    return float(s["base_spe"] + (s["base_hp"] // 2))


ROLE_TEMPLATES: dict[str, Any] = {
    "physical_attacker": _role_physical_attacker,
    "special_attacker": _role_special_attacker,
    "physical_wall": _role_physical_wall,
    "special_wall": _role_special_wall,
    "mixed_tank": _role_mixed_tank,
    "fast_support": _role_fast_support,
}


def compute_role_vectors(conn: psycopg2.extensions.connection) -> int:
    """Assign role scores to each species based on stat distribution.

    Each species gets a score (0-100) for each role template.
    Score is the percentile of that stat combination relative to all species.
    """
    logger.info("computing_role_vectors")

    with conn.cursor() as cur:
        cur.execute(
            "SELECT species_id, base_hp, base_atk, base_def, "
            "base_spatk, base_spdef, base_spe "
            "FROM dim_pokemon_species"
        )
        raw_rows = cur.fetchall()

    if not raw_rows:
        return 0

    rows = cast(list[_RoleRow], raw_rows)

    # Compute raw scores for each role
    role_raw: dict[str, list[tuple[int, float]]] = {}
    for role_name, fn in ROLE_TEMPLATES.items():
        scores = [(r["species_id"], fn(r)) for r in rows]
        scores.sort(key=lambda x: x[1])
        role_raw[role_name] = scores

    inserted = 0
    with conn.cursor() as cur:
        for role_name, scores in role_raw.items():
            max_score = scores[-1][1] if scores else 1
            if max_score == 0:
                continue
            for species_id, raw in scores:
                normalized = round((raw / max_score) * 100, 2)
                cur.execute(
                    SQLUPSERT_ROLE,
                    (species_id, role_name, normalized),
                )
                inserted += 1

    conn.commit()
    logger.info(
        "role_vectors_computed species=%d roles=%d entries=%d",
        len(rows),
        len(ROLE_TEMPLATES),
        inserted,
    )
    return inserted


# ═══════════════════════════════════════════════════════════════════════
# Runner
# ═══════════════════════════════════════════════════════════════════════


def compute_all_gold(conn: psycopg2.extensions.connection) -> None:
    """Run all gold layer computations."""
    logger.info("gold_layer_started")
    compute_composite_score(conn)
    compute_synergy_matrix(conn)
    compute_role_vectors(conn)
    logger.info("gold_layer_completed")
