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
DEFAULT_LEVEL = 50  # VGC standard; Big formats use 100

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
# Type offensive score v2: move-based, meta-weighted
# ===========================================================


def get_species_moves(
    conn: psycopg2.extensions.connection,
    species_id: int,
) -> list[dict[str, Any]]:
    """Get all moves for a species with base power, type, category, and accuracy."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT m.move_id, m.name, m.base_power, m.type_id, m.category, "
            "m.accuracy "
            "FROM species_move sm "
            "JOIN dim_move m USING (move_id) "
            "WHERE sm.species_id = %s AND m.base_power IS NOT NULL",
            (species_id,),
        )
        return [dict(row) for row in cur.fetchall()]


def get_meta_type_combos(
    conn: psycopg2.extensions.connection,
    format_id: int,
) -> dict[tuple[int, ...], float]:
    """Get frequency of each type combo in the meta (all legal species).

    Returns: {(type1,): freq, (type1, type2): freq, ...}
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT st.species_id, t.type_id "
            "FROM species_type st "
            "JOIN dim_type t ON st.type_id = t.type_id "
            "ORDER BY st.species_id, st.slot"
        )
        rows = cur.fetchall()

    species_types: dict[int, list[int]] = {}
    for row in rows:
        sid = int(row["species_id"])
        tid = int(row["type_id"])
        species_types.setdefault(sid, []).append(tid)

    combo_counts: dict[tuple[int, ...], int] = {}
    for types in species_types.values():
        key = tuple(sorted(types))
        combo_counts[key] = combo_counts.get(key, 0) + 1

    total = sum(combo_counts.values())
    return {combo: count / total for combo, count in combo_counts.items()}


def get_effectiveness_multiplier(
    attacking_type: int,
    defending_types: tuple[int, ...],
    effectiveness: dict[tuple[int, int], float],
) -> float:
    """Calculate effectiveness of an attacking type against defending types."""
    multiplier = 1.0
    for def_type in defending_types:
        multiplier *= effectiveness.get((attacking_type, def_type), 1.0)
    return multiplier


def get_average_defense(
    conn: psycopg2.extensions.connection,
    format_id: int,
    physical: bool = True,
) -> float:
    """Calculate average defense stat from legal species.

    If usage data exists: weighted by usage_pct.
    Otherwise: simple average of legal species' defense stats.
    No hardcoding - all values computed from database.
    """
    stat_col = "base_def" if physical else "base_spdef"
    with conn.cursor() as cur:
        # Try weighted by usage first
        cur.execute(
            f"SELECT SUM(s.{stat_col} * u.usage_pct) / SUM(u.usage_pct) AS avg "
            "FROM dim_pokemon_species s "
            "JOIN fact_ladder_usage u USING (species_id) "
            "WHERE u.format_id = %s",
            (format_id,),
        )
        row = cur.fetchone()
        if row and row["avg"]:
            return float(row["avg"])

        # Fallback: average of legal species
        cur.execute(
            f"SELECT AVG(s.{stat_col}) AS avg "
            "FROM dim_pokemon_species s "
            "WHERE s.species_id NOT IN ("
            "  SELECT species_id FROM dim_format_banned_species "
            "  WHERE format_id = %s"
            ")",
            (format_id,),
        )
        row = cur.fetchone()
        return float(row["avg"]) if row and row["avg"] else 100.0


def get_species_types(
    conn: psycopg2.extensions.connection,
    species_id: int,
) -> list[int]:
    """Get types for a species."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT type_id FROM species_type WHERE species_id = %s ORDER BY slot",
            (species_id,),
        )
        return [int(row["type_id"]) for row in cur.fetchall()]


def get_stab_bonus(species_types: list[int], move_type: int) -> float:
    """Calculate STAB bonus: 1.5 if move type matches species type, 1.0 otherwise."""
    return 1.5 if move_type in species_types else 1.0


def calculate_damage(  # noqa: PLR0917
    base_power: int,
    stat: int,
    avg_def: float,
    effectiveness: float,
    stab: float,
    accuracy: int | None = None,
    level: int = DEFAULT_LEVEL,
) -> float:
    """Calculate expected damage using Gen V+ formula.

    Damage = (floor((floor((floor(2*Level/5)+2)*Power*A/D)/50)+2) * STAB * Effectiveness

    The constant is: (floor(2*Level/5)+2) / 50
      Level=50 → 22/50 = 0.44
      Level=100 → 42/50 = 0.84

    Accuracy is applied as: BP * (accuracy / 100)
    Random factor (85-100) is omitted for normalization (affects all equally).
    """
    # Apply accuracy penalty to base power
    effective_power = base_power
    if accuracy is not None:
        effective_power = base_power * accuracy / 100

    # Gen V+ base damage formula
    level_factor = (2 * level // 5 + 2) / 50
    base_damage = level_factor * effective_power * stat / avg_def + 2

    # Apply STAB and effectiveness
    return base_damage * stab * effectiveness


def _get_species_stats(
    conn: psycopg2.extensions.connection, species_id: int
) -> tuple[int, int] | None:
    """Get base_atk and base_spatk for a species."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT base_atk, base_spatk FROM dim_pokemon_species "
            "WHERE species_id = %s",
            (species_id,),
        )
        stats = cur.fetchone()
        if not stats:
            return None
        return int(stats["base_atk"]), int(stats["base_spatk"])


def _load_moves_with_accuracy(
    conn: psycopg2.extensions.connection, species_id: int
) -> list[dict[str, Any]]:
    """Load species moves with accuracy data."""
    moves = get_species_moves(conn, species_id)
    if not moves:
        return moves

    with conn.cursor() as cur:
        move_ids = [m["move_id"] for m in moves]
        cur.execute(
            "SELECT move_id, accuracy FROM dim_move WHERE move_id = ANY(%s)",
            (move_ids,),
        )
        accuracy_map = {
            int(row["move_id"]): int(row["accuracy"]) if row["accuracy"] else None
            for row in cur.fetchall()
        }
        for move in moves:
            move["accuracy"] = accuracy_map.get(move["move_id"])
    return moves


def _load_effectiveness_matrix(
    conn: psycopg2.extensions.connection,
) -> dict[tuple[int, int], float]:
    """Load type effectiveness matrix from DB."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT attacking_type_id, defending_type_id, multiplier "
            "FROM dim_type_effectiveness"
        )
        return {
            (int(row["attacking_type_id"]), int(row["defending_type_id"])): float(
                row["multiplier"]
            )
            for row in cur.fetchall()
        }


def _compute_global_max_damage(
    conn: psycopg2.extensions.connection,
    format_id: int,
    eff_matrix: dict[tuple[int, int], float],
    avg_def_phys: float,
    avg_def_spec: float,
) -> float:
    """Find max possible damage across all legal species in format."""
    # For each move type, find max effectiveness it can achieve
    max_eff_per_type: dict[int, float] = {}
    for atk_type in range(1, 19):
        max_eff = max(eff_matrix.get((atk_type, d), 1.0) for d in range(1, 19))
        max_eff_per_type[atk_type] = max_eff

    all_species_max = 0.0
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT s.species_id "
            "FROM dim_pokemon_species s "
            "WHERE s.species_id NOT IN ("
            "  SELECT species_id FROM dim_format_banned_species "
            "  WHERE format_id = %s"
            ")",
            (format_id,),
        )
        legal_ids = [int(row["species_id"]) for row in cur.fetchall()]

    for sid in legal_ids:
        sid_types = get_species_types(conn, sid)
        sid_moves = get_species_moves(conn, sid)
        if not sid_moves:
            continue

        stats = _get_species_stats(conn, sid)
        if not stats:
            continue
        sid_atk, sid_spatk = stats

        for move in sid_moves:
            is_phys = move["category"] == "physical"
            stat = sid_atk if is_phys else sid_spatk
            avg_def = avg_def_phys if is_phys else avg_def_spec
            stab = get_stab_bonus(sid_types, move["type_id"])
            max_eff = max_eff_per_type.get(move["type_id"], 1.0)
            damage = calculate_damage(
                base_power=move["base_power"],
                stat=stat,
                avg_def=avg_def,
                effectiveness=max_eff,
                stab=stab,
            )
            all_species_max = max(all_species_max, damage)

    return all_species_max


def _best_damage_for_combo(  # noqa: PLR0917
    moves: list[dict[str, Any]],
    defender_combo: tuple[int, ...],
    eff_matrix: dict[tuple[int, int], float],
    species_types: list[int],
    base_atk: int,
    base_spatk: int,
    avg_def_phys: float,
    avg_def_spec: float,
    top_n: int = 1,
) -> tuple[float, list[dict[str, Any]]]:
    """Find best SE damage against a specific defender type combo.

    Args:
        top_n: Number of top moves to average (1 = best only, 3 = top 3 average)

    Returns:
        Tuple of (damage, list of moves used for calculation)
    """
    se_moves: list[tuple[float, dict[str, Any]]] = []

    for move in moves:
        eff = get_effectiveness_multiplier(move["type_id"], defender_combo, eff_matrix)
        if eff > 1.0:
            is_phys = move["category"] == "physical"
            stat = base_atk if is_phys else base_spatk
            avg_def = avg_def_phys if is_phys else avg_def_spec
            stab = get_stab_bonus(species_types, move["type_id"])
            damage = calculate_damage(
                base_power=move["base_power"],
                stat=stat,
                avg_def=avg_def,
                effectiveness=eff,
                stab=stab,
                accuracy=move.get("accuracy"),
            )
            se_moves.append((damage, move))

    if not se_moves:
        return 0.0, []

    # Sort by damage descending
    se_moves.sort(key=lambda x: x[0], reverse=True)

    # Take top N
    top_moves = se_moves[:top_n]

    # Average damage of top N
    avg_damage = sum(d for d, _ in top_moves) / len(top_moves)
    return avg_damage, [m for _, m in top_moves]


def compute_type_offensive_v2(
    species_id: int,
    conn: psycopg2.extensions.connection,
    format_id: int,
    top_n: int = 1,
    verbose: bool = False,
) -> float:
    """Compute type_offensive score (0-1) using full damage formula.

    For each defender type combo in the meta:
    - Calculate expected damage using Gen V+ formula
    - Apply STAB, effectiveness, accuracy
    - Weight by combo frequency
    - Normalize by global max damage in format

    Args:
        top_n: Number of top SE moves to average per combo (1 = best only)
        verbose: If True, log detailed breakdown
    """
    TYPE_NAMES = {
        1: "Normal",
        2: "Fire",
        3: "Water",
        4: "Electric",
        5: "Grass",
        6: "Ice",
        7: "Fighting",
        8: "Poison",
        9: "Ground",
        10: "Flying",
        11: "Psychic",
        12: "Bug",
        13: "Rock",
        14: "Ghost",
        15: "Dragon",
        16: "Dark",
        17: "Steel",
        18: "Fairy",
    }

    stats = _get_species_stats(conn, species_id)
    if not stats:
        return 0.0
    base_atk, base_spatk = stats

    species_types = get_species_types(conn, species_id)
    moves = _load_moves_with_accuracy(conn, species_id)
    if not moves:
        return 0.0

    eff_matrix = _load_effectiveness_matrix(conn)
    avg_def_phys = get_average_defense(conn, format_id, physical=True)
    avg_def_spec = get_average_defense(conn, format_id, physical=False)
    meta_combos = get_meta_type_combos(conn, format_id)

    # Get species name for logging
    species_name = "Unknown"
    with conn.cursor() as cur:
        cur.execute(
            "SELECT name FROM dim_pokemon_species WHERE species_id = %s",
            (species_id,),
        )
        row = cur.fetchone()
        if row:
            species_name = row["name"]

    if verbose:
        type_labels = "/".join(TYPE_NAMES.get(t, str(t)) for t in species_types)
        logger.info(
            "type_offensive_v2_breakdown species=%s types=%s atk=%d spatk=%d "
            "avg_def_phys=%.1f avg_def_spec=%.1f moves=%d top_n=%d",
            species_name,
            type_labels,
            base_atk,
            base_spatk,
            avg_def_phys,
            avg_def_spec,
            len(moves),
            top_n,
        )

    # Calculate damage for each combo
    combo_scores: dict[tuple[int, ...], float] = {}
    combo_details: dict[tuple[int, ...], list[dict[str, Any]]] = {}
    for defender_combo in meta_combos:
        damage, used_moves = _best_damage_for_combo(
            moves,
            defender_combo,
            eff_matrix,
            species_types,
            base_atk,
            base_spatk,
            avg_def_phys,
            avg_def_spec,
            top_n,
        )
        combo_scores[defender_combo] = damage
        combo_details[defender_combo] = used_moves

        if verbose and damage > 0:
            def_labels = "/".join(TYPE_NAMES.get(t, str(t)) for t in defender_combo)
            move_names = [m["name"] for m in used_moves]
            logger.info(
                "  defensive-types=%-12s freq=%.3f damage=%.2f moves=%s",
                def_labels,
                meta_combos[defender_combo],
                damage,
                move_names,
            )

    # Find global max damage for normalization
    all_species_max = _compute_global_max_damage(
        conn,
        format_id,
        eff_matrix,
        avg_def_phys,
        avg_def_spec,
    )

    if all_species_max == 0:
        return 0.0

    # Calculate final score: weighted average / global max
    weighted_sum = sum(
        meta_combos.get(combo, 0) * damage for combo, damage in combo_scores.items()
    )
    score = weighted_sum / all_species_max

    if verbose:
        logger.info(
            "type_offensive_v2_result species=%s weighted_sum=%.2f "
            "global_max=%.2f score=%.4f",
            species_name,
            weighted_sum,
            all_species_max,
            score,
        )

    return round(score, 4)

    if all_species_max == 0:
        return 0.0

    # Calculate final score: weighted average / global max
    score = (
        sum(
            meta_combos.get(combo, 0) * damage for combo, damage in combo_scores.items()
        )
        / all_species_max
    )

    return round(score, 4)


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
