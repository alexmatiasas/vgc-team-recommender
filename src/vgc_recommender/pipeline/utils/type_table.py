"""Type interaction tables — compute defensive/offensive profiles for any type combo.

Used by gold score functions to determine how a Pokemon's typing interacts
with all 18 attacking types. Results are cached in gold_type_combo tables.
"""

from __future__ import annotations

from typing import Any, TypedDict, cast

import psycopg2

from vgc_recommender.pipeline.config.logging import get_logger

logger = get_logger(__name__)

NUM_TYPES = 18

# Approximate type usage weights in VGC Regulation M-B meta.
# Keys are dim_type.type_id, values sum to ~1.0.
# Source: Victory Road / Pikalytics usage stats (Phase 1 manual estimate).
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

# Category weights for defensive scoring.
# Higher = better (immune is best, 4x weak is worst).
DEFENSIVE_CATEGORY_WEIGHTS: dict[float, float] = {
    0.0: 1.0,  # immune
    0.25: 0.75,  # very little damage
    0.5: 0.5,  # not very effective
    1.0: 0.0,  # neutral
    2.0: -0.5,  # super effective
    4.0: -1.0,  # 4x weak
}

# Category weights for offensive scoring.
# Higher = better (4x SE is best, immune is worst).
OFFENSIVE_CATEGORY_WEIGHTS: dict[float, float] = {
    4.0: 1.0,  # we hit 4x SE
    2.0: 0.75,  # we hit SE
    1.0: 0.0,  # neutral
    0.5: -0.25,  # not very effective
    0.25: -0.5,  # resisted
    0.0: -0.75,  # immune to our attack
}


# ===========================================================
# Type table computation
# ===========================================================


class TypeTable(TypedDict):
    types: list[int]
    defensive: dict[float, list[int]]
    offensive: dict[float, list[int]]


def compute_type_table(
    types: list[int],
    effectiveness: dict[tuple[int, int], float],
) -> TypeTable:
    """Compute defensive and offensive type interaction table.

    Args:
        types: list of 1 or 2 type IDs (the Pokemon's typing)
        effectiveness: dict of (attacking_type_id, defending_type_id) -> multiplier

    Returns:
        TypeTable with defensive/offensive categories
    """
    defensive: dict[float, list[int]] = {m: [] for m in DEFENSIVE_CATEGORY_WEIGHTS}
    offensive: dict[float, list[int]] = {m: [] for m in OFFENSIVE_CATEGORY_WEIGHTS}

    # Defensive: for each attacking type, what multiplier does it deal to us?
    for atk_type in range(1, NUM_TYPES + 1):
        combined = 1.0
        for my_type in types:
            combined *= effectiveness.get((atk_type, my_type), 1.0)
        combined = round(combined, 2)
        if combined in defensive:
            defensive[combined].append(atk_type)
        else:
            defensive.setdefault(combined, []).append(atk_type)

    # Offensive: for each defending type, what's the best multiplier we hit with?
    for def_type in range(1, NUM_TYPES + 1):
        best_mult = 0.0
        for my_type in types:
            mult = effectiveness.get((my_type, def_type), 1.0)
            best_mult = max(best_mult, mult)
        best_mult = round(best_mult, 2)
        if best_mult in offensive:
            offensive[best_mult].append(def_type)
        else:
            offensive.setdefault(best_mult, []).append(def_type)

    return TypeTable(types=types, defensive=defensive, offensive=offensive)


# ===========================================================
# Load effectiveness matrix from DB
# ===========================================================


def load_effectiveness(
    conn: psycopg2.extensions.connection,
) -> dict[tuple[int, int], float]:
    """Load full type effectiveness matrix from dim_type_effectiveness."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT attacking_type_id, defending_type_id, multiplier "
            "FROM dim_type_effectiveness"
        )
        result: dict[tuple[int, int], float] = {}
        for row in cur.fetchall():
            atk_id = int(row["attacking_type_id"])  # type: ignore[index]
            dfn_id = int(row["defending_type_id"])  # type: ignore[index]
            mult = float(row["multiplier"])  # type: ignore[index]
            result[(atk_id, dfn_id)] = mult
        return result


# ===========================================================
# Score functions
# ===========================================================


def compute_defensive_score(type_table: TypeTable) -> float:
    """Compute defensive score (0-1, higher = better) from type table.

    Uses TYPE_USAGE_WEIGHTS * DEFENSIVE_CATEGORY_WEIGHTS.
    """
    total_weight = sum(TYPE_USAGE_WEIGHTS.values())
    weighted_sum = 0.0

    for mult, type_ids in type_table["defensive"].items():
        cat_weight = DEFENSIVE_CATEGORY_WEIGHTS.get(mult, 0.0)
        for tid in type_ids:
            weighted_sum += TYPE_USAGE_WEIGHTS.get(tid, 0.0) * cat_weight

    raw = weighted_sum / total_weight
    return round((raw + 1) / 2, 4)


def compute_offensive_score(type_table: TypeTable) -> float:
    """Compute offensive score (0-1, higher = better) from type table.

    Uses TYPE_USAGE_WEIGHTS * OFFENSIVE_CATEGORY_WEIGHTS.
    """
    total_weight = sum(TYPE_USAGE_WEIGHTS.values())
    weighted_sum = 0.0

    for mult, type_ids in type_table["offensive"].items():
        cat_weight = OFFENSIVE_CATEGORY_WEIGHTS.get(mult, 0.0)
        for tid in type_ids:
            weighted_sum += TYPE_USAGE_WEIGHTS.get(tid, 0.0) * cat_weight

    raw = weighted_sum / total_weight
    return round((raw + 0.75) / 1.75, 4)


# ===========================================================
# DB read/write for cache
# ===========================================================


def save_type_combo(
    conn: psycopg2.extensions.connection,
    type_table: TypeTable,
) -> int:
    """Save a computed type table to gold_type_combo + gold_type_combo_detail."""
    t1 = type_table["types"][0]
    t2 = type_table["types"][1] if len(type_table["types"]) > 1 else None

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO gold_type_combo (type_1_id, type_2_id) "
            "VALUES (%s, %s) "
            "ON CONFLICT (type_1_id, type_2_id) DO NOTHING "
            "RETURNING type_combo_id",
            (t1, t2),
        )
        row = cur.fetchone()
        if row is None:
            cur.execute(
                "SELECT type_combo_id FROM gold_type_combo "
                "WHERE type_1_id = %s AND type_2_id IS NOT DISTINCT FROM %s",
                (t1, t2),
            )
            result = cur.fetchone()
            combo_id = cast(int, result["type_combo_id"]) if result is not None else 0  # type: ignore[index]
        else:
            combo_id = cast(int, row["type_combo_id"])  # type: ignore[index]

        for direction in ("defensive", "offensive"):
            for mult, type_ids in type_table[direction].items():
                for tid in type_ids:
                    params: list[Any] = [combo_id, direction, mult, tid]
                    cur.execute(
                        "INSERT INTO gold_type_combo_detail "
                        "(type_combo_id, direction, multiplier, type_id) "
                        "VALUES (%s, %s, %s, %s) "
                        "ON CONFLICT (type_combo_id, direction, multiplier, type_id) "
                        "DO NOTHING",
                        params,
                    )
    conn.commit()
    return combo_id


def load_type_combo(
    conn: psycopg2.extensions.connection,
    type_1_id: int,
    type_2_id: int | None = None,
) -> TypeTable | None:
    """Load a cached type table from gold_type_combo tables."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT type_combo_id FROM gold_type_combo "
            "WHERE type_1_id = %s AND type_2_id IS NOT DISTINCT FROM %s",
            (type_1_id, type_2_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        combo_id = cast(int, row["type_combo_id"])  # type: ignore[index]

        cur.execute(
            "SELECT direction, multiplier, type_id "
            "FROM gold_type_combo_detail "
            "WHERE type_combo_id = %s",
            (combo_id,),
        )
        defensive: dict[float, list[int]] = {m: [] for m in DEFENSIVE_CATEGORY_WEIGHTS}
        offensive: dict[float, list[int]] = {m: [] for m in OFFENSIVE_CATEGORY_WEIGHTS}

        for r in cur.fetchall():
            direction: str = r["direction"]  # type: ignore[index]
            mult_f = float(r["multiplier"])  # type: ignore[index]
            tid = cast(int, r["type_id"])  # type: ignore[index]
            target = defensive if direction == "defensive" else offensive
            target.setdefault(mult_f, []).append(tid)

    types = [type_1_id] + ([type_2_id] if type_2_id is not None else [])
    return TypeTable(types=types, defensive=defensive, offensive=offensive)
