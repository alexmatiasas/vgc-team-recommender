"""Gold layer — heuristic calculations for Regulation M-B.

Computes composite scores, synergy matrices, and role vectors for
legal Pokémon in the current format.

Phase 1 approximations. Real scores will use Pikalytics usage data (Phase 2).
"""

from __future__ import annotations

from datetime import date
from typing import Any, TypedDict, cast

import psycopg2

from vgc_recommender.pipeline.config.logging import get_logger

logger = get_logger(__name__)

NUM_TYPES = 18

# Approximate type usage weights in VGC Regulation M-B meta.
# Source: Victory Road / Pikalytics usage stats (Phase 1 manual estimate).
# Used to weight type quality: hitting SE at common types = more valuable,
# being weak to common types = more penalizing.
# Keys are dim_type.type_id, values sum to ~1.0.
TYPE_USAGE_WEIGHTS: dict[int, float] = {
    1: 0.06,  # Normal
    2: 0.07,  # Fire
    3: 0.08,  # Water
    4: 0.04,  # Electric
    5: 0.03,  # Grass
    6: 0.03,  # Ice
    7: 0.04,  # Fighting
    8: 0.02,  # Poison
    9: 0.10,  # Ground
    10: 0.07,  # Flying
    11: 0.04,  # Psychic
    12: 0.02,  # Bug
    13: 0.10,  # Rock
    14: 0.03,  # Ghost
    15: 0.07,  # Dragon
    16: 0.06,  # Dark
    17: 0.11,  # Steel
    18: 0.08,  # Fairy
}


# ═══════════════════════════════════════════════════════════════════════
# Row types — typed wrappers for RealDictRow (which is untyped)
# ═══════════════════════════════════════════════════════════════════════


class _SpeciesRow(TypedDict):
    species_id: int
    base_hp: int
    base_atk: int
    base_def: int
    base_spatk: int
    base_spdef: int
    base_spe: int


class _SpeciesTypeRow(TypedDict):
    species_id: int
    type_id: int


class _WeaknessRow(TypedDict):
    defending_type_id: int
    attacking_type_id: int


class _MovepoolRow(TypedDict):
    species_id: int
    type_id: int
    category: str


# ═══════════════════════════════════════════════════════════════════════
# SQL constants
# ═══════════════════════════════════════════════════════════════════════

SQL_LEGAL_SPECIES = """
    SELECT species_id FROM dim_pokemon_species
    WHERE species_id NOT IN (
        SELECT species_id FROM dim_format_banned_species WHERE format_id = %s
    )
"""

SQLUPSERT_COMPOSITE = """
    INSERT INTO gold_composite_score
        (species_id, format_id, region_id, snapshot_date, composite_score,
         stat_power, type_offensive, type_defensive, movepool_quality)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (species_id, format_id, region_id, snapshot_date)
    DO UPDATE SET
        composite_score = EXCLUDED.composite_score,
        stat_power = EXCLUDED.stat_power,
        type_offensive = EXCLUDED.type_offensive,
        type_defensive = EXCLUDED.type_defensive,
        movepool_quality = EXCLUDED.movepool_quality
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
# Helpers
# ═══════════════════════════════════════════════════════════════════════


def get_legal_species_ids(
    conn: psycopg2.extensions.connection, format_id: int
) -> set[int]:
    """Return set of legal species IDs for the given format."""
    with conn.cursor() as cur:
        cur.execute(SQL_LEGAL_SPECIES, (format_id,))
        return {cast(_SpeciesRow, row)["species_id"] for row in cur.fetchall()}


# ═══════════════════════════════════════════════════════════════════════
# Composite score — BST + type quality + movepool quality
# ═══════════════════════════════════════════════════════════════════════


def compute_composite_score(
    conn: psycopg2.extensions.connection,
    format_id: int,
    weights: dict[str, float] | None = None,
) -> int:
    """Compute composite_score for legal species.

    Formula: stat_weight * stat_power + type_weight * type_quality + movepool_weight * movepool_quality

    - stat_power: BST normalized to max (0-1)
    - type_quality: offensive (types hit SE / NUM_TYPES) + defensive (1 - types hit SE / NUM_TYPES)
    - movepool_quality: diversity of move types and categories
    """
    if weights is None:
        from vgc_recommender.pipeline.config.settings import settings

        weights = {
            "stat_power": settings.gold_composite_stat_weight,
            "type_quality": settings.gold_composite_type_weight,
            "movepool_quality": settings.gold_composite_movepool_weight,
        }

    logger.info("computing_composite_score format_id=%d", format_id)
    today = date.today().isoformat()
    legal_ids = get_legal_species_ids(conn, format_id)

    if not legal_ids:
        logger.warning("composite_score_no_legal_species")
        return 0

    # Fetch stats for legal species
    with conn.cursor() as cur:
        cur.execute(
            "SELECT species_id, base_hp, base_atk, base_def, "
            "base_spatk, base_spdef, base_spe "
            "FROM dim_pokemon_species "
            "WHERE species_id = ANY(%s)",
            (list(legal_ids),),
        )
        raw_rows = cur.fetchall()

    if not raw_rows:
        return 0

    rows = cast(list[_SpeciesRow], raw_rows)
    max_bst = max(
        r["base_hp"]
        + r["base_atk"]
        + r["base_def"]
        + r["base_spatk"]
        + r["base_spdef"]
        + r["base_spe"]
        for r in rows
    )
    if max_bst == 0:
        return 0

    # Fetch type effectiveness map
    weaknesses = get_weaknesses(conn)

    # Fetch species types
    species_types = get_species_types(conn)

    # Fetch movepool data: for each legal species, get move types and categories
    movepool = _get_movepool_features(conn, legal_ids)

    # Compute type quality for each species
    type_quality = _compute_type_quality(rows, species_types, weaknesses)

    # Compute movepool quality for each species
    movepool_quality = _compute_movepool_quality(rows, movepool)

    inserted = 0
    with conn.cursor() as cur:
        for row in rows:
            sid = row["species_id"]
            bst = (
                row["base_hp"]
                + row["base_atk"]
                + row["base_def"]
                + row["base_spatk"]
                + row["base_spdef"]
                + row["base_spe"]
            )
            stat_power = bst / max_bst
            tq_off, tq_def = type_quality.get(sid, (0.0, 0.0))
            tq = round(0.5 * tq_off + 0.5 * tq_def, 3)
            mq = movepool_quality.get(sid, 0.0)

            score = round(
                weights["stat_power"] * stat_power
                + weights["type_quality"] * tq
                + weights["movepool_quality"] * mq,
                3,
            )
            cur.execute(
                SQLUPSERT_COMPOSITE,
                (sid, format_id, 0, today, score, stat_power, tq_off, tq_def, mq),
            )
            inserted += 1

    conn.commit()
    logger.info("composite_score_computed species=%d", inserted)
    return inserted


def get_weaknesses(
    conn: psycopg2.extensions.connection,
) -> dict[int, set[int]]:
    """For each defending type, get attacking types that are super effective."""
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


def get_species_types(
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


def _get_movepool_features(
    conn: psycopg2.extensions.connection, legal_ids: set[int]
) -> dict[int, dict[str, Any]]:
    """Get movepool features for each legal species.

    Returns: {species_id: {types: set, categories: set, count: int}}
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT sm.species_id, m.type_id, m.category "
            "FROM species_move sm "
            "JOIN dim_move m ON m.move_id = sm.move_id "
            "WHERE sm.species_id = ANY(%s)",
            (list(legal_ids),),
        )
        raw_rows = cur.fetchall()

    result: dict[int, dict[str, Any]] = {}
    for row in raw_rows:
        r = cast(_MovepoolRow, row)
        sid = r["species_id"]
        if sid not in result:
            result[sid] = {"types": set(), "categories": set(), "count": 0}
        result[sid]["types"].add(r["type_id"])
        result[sid]["categories"].add(r["category"])
        result[sid]["count"] += 1
    return result


def _compute_type_quality(
    rows: list[_SpeciesRow],
    species_types: dict[int, list[int]],
    weaknesses: dict[int, set[int]],
) -> dict[int, tuple[float, float]]:
    """Compute meta-weighted type quality scores (0-1) for each species.

    Offensive: weighted sum of SE coverage by type usage rate.
    Defensive: 1 - weighted sum of weaknesses by type usage rate.

    Returns: {species_id: (offensive_score, defensive_score)}
    """
    total_weight = sum(TYPE_USAGE_WEIGHTS.values())

    # Build reverse map: for each type, what types does it hit SE
    super_effective_vs: dict[int, set[int]] = {}
    for def_type, atk_types in weaknesses.items():
        for atk_type in atk_types:
            super_effective_vs.setdefault(atk_type, set()).add(def_type)

    result: dict[int, tuple[float, float]] = {}
    for row in rows:
        sid = row["species_id"]
        types = set(species_types.get(sid, []))

        # Offensive: weighted coverage
        offensive_weighted = 0.0
        for t in types:
            se_targets = super_effective_vs.get(t, set())
            for target in se_targets:
                offensive_weighted += TYPE_USAGE_WEIGHTS.get(target, 0.0)
        offensive = min(offensive_weighted / total_weight, 1.0)

        # Defensive: weighted weaknesses
        defensive_weak_weighted = 0.0
        for t in types:
            attackers = weaknesses.get(t, set())
            for attacker in attackers:
                defensive_weak_weighted += TYPE_USAGE_WEIGHTS.get(attacker, 0.0)
        defensive = 1.0 - min(defensive_weak_weighted / total_weight, 1.0)

        result[sid] = (round(offensive, 3), round(defensive, 3))
    return result


def _compute_movepool_quality(
    rows: list[_SpeciesRow],
    movepool: dict[int, dict[str, Any]],
) -> dict[int, float]:
    """Compute movepool quality score (0-1) for each species.

    Factors: move count, type diversity, category diversity.
    Normalized against max across all species.
    """
    if not movepool:
        return {row["species_id"]: 0.0 for row in rows}

    max_count = max(m["count"] for m in movepool.values())
    max_types = max(len(m["types"]) for m in movepool.values())
    max_categories = max(len(m["categories"]) for m in movepool.values())

    if max_count == 0:
        return {row["species_id"]: 0.0 for row in rows}

    result: dict[int, float] = {}
    for row in rows:
        sid = row["species_id"]
        m = movepool.get(sid, {"types": set(), "categories": set(), "count": 0})

        count_score = m["count"] / max_count if max_count > 0 else 0
        type_score = len(m["types"]) / max_types if max_types > 0 else 0
        cat_score = len(m["categories"]) / max_categories if max_categories > 0 else 0

        result[sid] = round(0.4 * count_score + 0.3 * type_score + 0.3 * cat_score, 3)
    return result


# ═══════════════════════════════════════════════════════════════════════
# Synergy matrix — type coverage complementarity (legal species only)
# ═══════════════════════════════════════════════════════════════════════


def compute_synergy_matrix(conn: psycopg2.extensions.connection, format_id: int) -> int:
    """Compute synergy between all legal species pairs based on type coverage.

    Score: -1 (terrible) to 1 (great).
    """
    logger.info("computing_synergy_matrix format_id=%d", format_id)
    legal_ids = get_legal_species_ids(conn, format_id)

    if not legal_ids:
        return 0

    species_types = get_species_types(conn)
    weaknesses = get_weaknesses(conn)

    # Filter to legal species only
    legal_types = {
        sid: types for sid, types in species_types.items() if sid in legal_ids
    }

    # Build reverse map
    super_effective_vs: dict[int, set[int]] = {}
    for def_type, atk_types in weaknesses.items():
        for atk_type in atk_types:
            super_effective_vs.setdefault(atk_type, set()).add(def_type)

    species_ids = sorted(legal_types.keys())
    inserted = 0

    with conn.cursor() as cur:
        for i, sid_a in enumerate(species_ids):
            types_a = set(legal_types[sid_a])
            weaknesses_a: set[int] = set()
            for t in types_a:
                weaknesses_a |= super_effective_vs.get(t, set())

            for sid_b in species_ids[i + 1 :]:
                types_b = set(legal_types[sid_b])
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
                    (sid_a, sid_b, format_id, synergy),
                )
                inserted += 1

    conn.commit()
    logger.info("synergy_matrix_computed pairs=%d", inserted)
    return inserted


# ═══════════════════════════════════════════════════════════════════════
# Role vector — stat distribution -> role archetype
# ═══════════════════════════════════════════════════════════════════════


def role_physical_attacker(s: _SpeciesRow) -> float:
    return float(s["base_atk"] + s["base_spe"])


def role_special_attacker(s: _SpeciesRow) -> float:
    return float(s["base_spatk"] + s["base_spe"])


def role_physical_wall(s: _SpeciesRow) -> float:
    return float(s["base_hp"] + s["base_def"])


def role_special_wall(s: _SpeciesRow) -> float:
    return float(s["base_hp"] + s["base_spdef"])


def role_mixed_tank(s: _SpeciesRow) -> float:
    return float(s["base_hp"] + s["base_def"] + s["base_spdef"])


def role_fast_support(s: _SpeciesRow) -> float:
    return float(s["base_spe"] + (s["base_hp"] // 2))


ROLE_TEMPLATES: dict[str, Any] = {
    "physical_attacker": role_physical_attacker,
    "special_attacker": role_special_attacker,
    "physical_wall": role_physical_wall,
    "special_wall": role_special_wall,
    "mixed_tank": role_mixed_tank,
    "fast_support": role_fast_support,
}


def compute_role_vectors(conn: psycopg2.extensions.connection, format_id: int) -> int:
    """Assign role scores to each legal species based on stat distribution."""
    logger.info("computing_role_vectors")
    legal_ids = get_legal_species_ids(conn, format_id)

    if not legal_ids:
        return 0

    with conn.cursor() as cur:
        cur.execute(
            "SELECT species_id, base_hp, base_atk, base_def, "
            "base_spatk, base_spdef, base_spe "
            "FROM dim_pokemon_species "
            "WHERE species_id = ANY(%s)",
            (list(legal_ids),),
        )
        raw_rows = cur.fetchall()

    if not raw_rows:
        return 0

    rows = cast(list[_SpeciesRow], raw_rows)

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


def compute_all_gold(
    conn: psycopg2.extensions.connection,
    format_id: int,
    weights: dict[str, float] | None = None,
) -> None:
    """Run all gold layer computations."""
    logger.info("gold_layer_started format_id=%d", format_id)
    compute_composite_score(conn, format_id, weights)
    compute_synergy_matrix(conn, format_id)
    compute_role_vectors(conn, format_id)
    logger.info("gold_layer_completed format_id=%d", format_id)
