"""Shared test fixtures for pipeline tests."""

import pytest


@pytest.fixture
def sample_pokemon_data() -> dict[str, object]:
    """Sample PokeAPI response for Pikachu."""
    return {
        "id": 25,
        "name": "pikachu",
        "stats": [
            {"stat": {"name": "hp"}, "base_stat": 35},
            {"stat": {"name": "attack"}, "base_stat": 55},
            {"stat": {"name": "defense"}, "base_stat": 40},
            {"stat": {"name": "special-attack"}, "base_stat": 50},
            {"stat": {"name": "special-defense"}, "base_stat": 50},
            {"stat": {"name": "speed"}, "base_stat": 90},
        ],
        "types": [
            {"slot": 1, "type": {"name": "electric"}},
        ],
        "abilities": [
            {"ability": {"name": "static"}, "is_hidden": False},
            {"ability": {"name": "lightning-rod"}, "is_hidden": True},
        ],
        "moves": [
            {"move": {"name": "thunder-shock"}},
            {"move": {"name": "quick-attack"}},
        ],
    }
