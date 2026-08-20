"""Tests for Pydantic dimension models."""

import pytest
from pydantic import ValidationError

from vgc_recommender.pipeline.models.dimensions import (
    DimAbility,
    DimItem,
    DimMove,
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


class TestDimMove:
    """Tests for DimMove model."""

    def test_valid_move(self) -> None:
        m = DimMove(
            move_id=1,
            name="Pound",
            type_id=1,
            category="physical",
            base_power=40,
            accuracy=100,
            priority=0,
            pp=35,
        )
        assert m.move_id == 1
        assert m.name == "Pound"
        assert m.category == "physical"

    def test_status_move_no_power(self) -> None:
        m = DimMove(move_id=66, name="Swords Dance", type_id=1, category="status")
        assert m.base_power is None
        assert m.accuracy is None
        assert m.priority == 0
        assert m.pp is None

    def test_invalid_category(self) -> None:
        with pytest.raises(ValidationError):
            DimMove(move_id=1, name="Pound", type_id=1, category="invalid")

    def test_invalid_priority(self) -> None:
        with pytest.raises(ValidationError):
            DimMove(
                move_id=1,
                name="Quick Attack",
                type_id=1,
                category="physical",
                base_power=40,
                accuracy=100,
                priority=10,
            )


class TestDimAbility:
    """Tests for DimAbility model."""

    def test_valid_ability(self) -> None:
        a = DimAbility(ability_id=1, name="Stench", effect_text="May cause flinching.")
        assert a.ability_id == 1
        assert a.effect_text == "May cause flinching."

    def test_ability_no_effect(self) -> None:
        a = DimAbility(ability_id=1, name="Stench")
        assert a.effect_text is None


class TestDimItem:
    """Tests for DimItem model."""

    def test_valid_item(self) -> None:
        i = DimItem(item_id=1, name="Leftovers", category="other")
        assert i.item_id == 1
        assert i.category == "other"

    def test_item_no_category(self) -> None:
        i = DimItem(item_id=1, name="Leftovers")
        assert i.category is None

    def test_invalid_category(self) -> None:
        with pytest.raises(ValidationError):
            DimItem(item_id=1, name="Leftovers", category="invalid")
