"""Pydantic models mirroring PostgreSQL dimension tables.

These models define the data contract at the pipeline boundary.
They validate data before it enters the database.

Usage:
    pokemon = DimPokemonSpecies(
        species_id=25,
        name="Pikachu",
        base_hp=35,
        base_atk=55,
        base_def=40,
        base_spatk=50,
        base_spdef=50,
        base_spe=90,
    )
"""

from pydantic import BaseModel, Field


class DimType(BaseModel):
    """dim_type — Pokemon type (Fire, Water, etc.)."""

    type_id: int = Field(..., ge=1, le=20, description="1-20, maps to PokeAPI type ID")
    name: str = Field(
        ..., min_length=1, max_length=20, description="Type name in lowercase"
    )


class DimPokemonSpecies(BaseModel):
    """dim_pokemon_species — One row per Pokemon species/form."""

    species_id: int = Field(..., ge=1, description="Pokedex number")
    name: str = Field(
        ..., min_length=1, description="Species name (e.g., 'Pikachu', 'Rotom-Wash')"
    )
    base_species_id: int | None = Field(
        default=None,
        ge=1,
        description="Base species ID (NULL if this IS the base form)",
    )
    base_hp: int = Field(..., ge=1, le=255)
    base_atk: int = Field(..., ge=1, le=255)
    base_def: int = Field(..., ge=1, le=255)
    base_spatk: int = Field(..., ge=1, le=255)
    base_spdef: int = Field(..., ge=1, le=255)
    base_spe: int = Field(..., ge=1, le=255)


class SpeciesType(BaseModel):
    """species_type — Junction table linking species to types."""

    species_id: int = Field(..., ge=1)
    type_id: int = Field(..., ge=1, le=20)
    slot: int = Field(..., ge=1, le=2, description="1 = primary, 2 = secondary")


class SpeciesAbility(BaseModel):
    """species_ability — Junction table linking species to abilities."""

    species_id: int = Field(..., ge=1)
    ability_id: int = Field(..., ge=1)
    slot: str = Field(..., pattern=r"^(slot_1|slot_2|hidden)$")


class SpeciesMove(BaseModel):
    """species_move — Junction table linking species to moves."""

    species_id: int = Field(..., ge=1)
    move_id: int = Field(..., ge=1)
