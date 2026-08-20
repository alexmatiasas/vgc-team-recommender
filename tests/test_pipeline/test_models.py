"""Tests for Pydantic dimension models."""

import pytest
from pydantic import ValidationError

from vgc_recommender.pipeline.models.dimensions import (
    DimPokemonSpecies,
    DimType,
    SpeciesType,
)


class TestDimType:
    """Tests for DimType model."""

    def test_valid_type(self) -> None:
        t = DimType(type_id=1, name="fire")
        assert t.type_id == 1
        assert t.name == "fire"

    def test_invalid_type_id_too_low(self) -> None:
        with pytest.raises(ValidationError):
            DimType(type_id=0, name="fire")

    def test_invalid_type_id_too_high(self) -> None:
        with pytest.raises(ValidationError):
            DimType(type_id=21, name="fire")

    def test_empty_name(self) -> None:
        with pytest.raises(ValidationError):
            DimType(type_id=1, name="")


class TestDimPokemonSpecies:
    """Tests for DimPokemonSpecies model."""

    def test_valid_pokemon(self) -> None:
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
        assert pokemon.species_id == 25
        assert pokemon.name == "Pikachu"

    def test_invalid_hp_too_high(self) -> None:
        with pytest.raises(ValidationError):
            DimPokemonSpecies(
                species_id=25,
                name="Pikachu",
                base_hp=300,
                base_atk=55,
                base_def=40,
                base_spatk=50,
                base_spdef=50,
                base_spe=90,
            )

    def test_invalid_hp_too_low(self) -> None:
        with pytest.raises(ValidationError):
            DimPokemonSpecies(
                species_id=25,
                name="Pikachu",
                base_hp=0,
                base_atk=55,
                base_def=40,
                base_spatk=50,
                base_spdef=50,
                base_spe=90,
            )

    def test_empty_name(self) -> None:
        with pytest.raises(ValidationError):
            DimPokemonSpecies(
                species_id=25,
                name="",
                base_hp=35,
                base_atk=55,
                base_def=40,
                base_spatk=50,
                base_spdef=50,
                base_spe=90,
            )

    def test_invalid_species_id(self) -> None:
        with pytest.raises(ValidationError):
            DimPokemonSpecies(
                species_id=0,
                name="Pikachu",
                base_hp=35,
                base_atk=55,
                base_def=40,
                base_spatk=50,
                base_spdef=50,
                base_spe=90,
            )


class TestSpeciesType:
    """Tests for SpeciesType model."""

    def test_valid_species_type(self) -> None:
        st = SpeciesType(species_id=25, type_id=4, slot=1)
        assert st.species_id == 25
        assert st.type_id == 4
        assert st.slot == 1

    def test_invalid_slot(self) -> None:
        with pytest.raises(ValidationError):
            SpeciesType(species_id=25, type_id=4, slot=3)
