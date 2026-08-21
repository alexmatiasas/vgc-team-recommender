"""Silver layer Pandera schemas for dimension table validation.

These schemas enforce data quality constraints that go beyond the DB's
CHECK constraints. Rows that fail validation are sent to quarantine_raw
instead of blocking the pipeline.
"""

from __future__ import annotations

import pandera.pandas as pa  # type: ignore[reportMissingImports]
from pandera import Check, Column  # type: ignore[reportMissingImports]

# ═══════════════════════════════════════════════════════════════════════
# dim_type
# ═══════════════════════════════════════════════════════════════════════

DimTypeSchema = pa.DataFrameSchema(  # type: ignore[misc]
    columns={
        "type_id": Column(
            int,
            nullable=False,
            unique=True,
            checks=Check.in_range(1, 20),  # type: ignore
        ),
        "name": Column(str, nullable=False, unique=True),
    },
    strict=True,
)

# ═══════════════════════════════════════════════════════════════════════
# dim_type_effectiveness
# ═══════════════════════════════════════════════════════════════════════

DimTypeEffectivenessSchema = pa.DataFrameSchema(  # type: ignore[misc]
    columns={
        "attacking_type_id": Column(int, nullable=False, checks=Check.in_range(1, 18)),  # type: ignore
        "defending_type_id": Column(int, nullable=False, checks=Check.in_range(1, 18)),  # type: ignore
        "multiplier": Column(
            float,
            nullable=False,
            checks=Check.isin([0.0, 0.5, 1.0, 2.0]),  # type: ignore
        ),
    },
    strict=True,
)

# ═══════════════════════════════════════════════════════════════════════
# dim_move
# ═══════════════════════════════════════════════════════════════════════

DimMoveSchema = pa.DataFrameSchema(  # type: ignore[misc]
    columns={
        "move_id": Column(int, nullable=False, unique=True),
        "name": Column(str, nullable=False),
        "type_id": Column(
            int,
            nullable=True,  # nullable for shadow/unknown
            checks=Check.in_range(1, 20),  # type: ignore
        ),
        "category": Column(
            str,
            nullable=False,
            checks=Check.isin(["physical", "special", "status"]),  # type: ignore
        ),
        "base_power": Column(float, nullable=True),
        "accuracy": Column(float, nullable=True),
        "priority": Column(
            int,
            nullable=False,
            checks=Check.in_range(-7, 7),  # type: ignore
        ),
        "pp": Column(int, nullable=True),
    },
    strict=True,
)

# ═══════════════════════════════════════════════════════════════════════
# dim_ability
# ═══════════════════════════════════════════════════════════════════════

DimAbilitySchema = pa.DataFrameSchema(  # type: ignore[misc]
    columns={
        "ability_id": Column(int, nullable=False, unique=True),
        "name": Column(str, nullable=False),
        "effect_text": Column(str, nullable=True),  # NULL for placeholder abilities
    },
    strict=True,
)

# ═══════════════════════════════════════════════════════════════════════
# dim_item
# ═══════════════════════════════════════════════════════════════════════

DimItemSchema = pa.DataFrameSchema(  # type: ignore[misc]
    columns={
        "item_id": Column(int, nullable=False, unique=True),
        "name": Column(str, nullable=False),
        "category": Column(
            str,
            nullable=True,
            checks=Check.isin(["choice", "berry", "mega_stone", "other"]),  # type: ignore
        ),
    },
    strict=True,
)

# ═══════════════════════════════════════════════════════════════════════
# dim_pokemon_species
# ═══════════════════════════════════════════════════════════════════════

DimPokemonSpeciesSchema = pa.DataFrameSchema(  # type: ignore[misc]
    columns={
        "species_id": Column(int, nullable=False, unique=True),
        "name": Column(str, nullable=False),
        "base_species_id": Column(float, nullable=True),  # NULL for base forms
        "base_hp": Column(int, nullable=False, checks=Check.in_range(1, 255)),  # type: ignore
        "base_atk": Column(int, nullable=False, checks=Check.in_range(1, 255)),  # type: ignore
        "base_def": Column(int, nullable=False, checks=Check.in_range(1, 255)),  # type: ignore
        "base_spatk": Column(int, nullable=False, checks=Check.in_range(1, 255)),  # type: ignore
        "base_spdef": Column(int, nullable=False, checks=Check.in_range(1, 255)),  # type: ignore
        "base_spe": Column(int, nullable=False, checks=Check.in_range(1, 255)),  # type: ignore
    },
    strict=False,  # allow extra columns like updated_at (managed by DB)
)

# ═══════════════════════════════════════════════════════════════════════
# Schema registry for iteration
# ═══════════════════════════════════════════════════════════════════════

DIMENSION_SCHEMAS: dict[str, pa.DataFrameSchema] = {  # type: ignore[misc]
    "dim_type": DimTypeSchema,
    "dim_type_effectiveness": DimTypeEffectivenessSchema,
    "dim_move": DimMoveSchema,
    "dim_ability": DimAbilitySchema,
    "dim_item": DimItemSchema,
    "dim_pokemon_species": DimPokemonSpeciesSchema,
}
