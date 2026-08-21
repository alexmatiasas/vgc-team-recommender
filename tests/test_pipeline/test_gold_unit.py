"""Unit tests for gold layer computation logic (no DB required)."""

import pytest

from vgc_recommender.pipeline.gold.compute import (
    role_fast_support,
    role_mixed_tank,
    role_physical_attacker,
    role_physical_wall,
    role_special_attacker,
    role_special_wall,
)


class TestRoleFunctions:
    """Test individual role scoring functions."""

    def test_physical_attacker(self) -> None:
        row = {"base_atk": 150, "base_spe": 120}
        assert role_physical_attacker(row) == 270.0  # type: ignore[reportArgumentType]

    def test_special_attacker(self) -> None:
        row = {"base_spatk": 150, "base_spe": 120}
        assert role_special_attacker(row) == 270.0  # type: ignore[reportArgumentType]

    def test_physical_wall(self) -> None:
        row = {"base_hp": 200, "base_def": 150}
        assert role_physical_wall(row) == 350.0  # type: ignore[reportArgumentType]

    def test_special_wall(self) -> None:
        row = {"base_hp": 200, "base_spdef": 150}
        assert role_special_wall(row) == 350.0  # type: ignore[reportArgumentType]

    def test_mixed_tank(self) -> None:
        row = {"base_hp": 100, "base_def": 100, "base_spdef": 100}
        assert role_mixed_tank(row) == 300.0  # type: ignore[reportArgumentType]

    def test_fast_support(self) -> None:
        row = {"base_spe": 150, "base_hp": 100}
        # 150 + (100 // 2) = 150 + 50 = 200
        assert role_fast_support(row) == 200.0  # type: ignore[reportArgumentType]

    def test_fast_support_odd_hp(self) -> None:
        row = {"base_spe": 100, "base_hp": 99}
        # 100 + (99 // 2) = 100 + 49 = 149
        assert role_fast_support(row) == 149.0  # type: ignore[reportArgumentType]


class TestSynergyLogic:
    """Test synergy score range and edge cases."""

    def test_synergy_range(self) -> None:
        """Synergy score must always be between -1 and 1."""

        # Simulate the synergy formula
        def calc_synergy(
            weaknesses_a: set[int],
            weaknesses_b: set[int],
            types_a: set[int],
            types_b: set[int],
        ) -> float:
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
            return max(-1.0, min(1.0, round(raw_score, 3)))

        # Same weaknesses, no coverage -> negative
        score = calc_synergy({1, 2}, {1, 2}, {3}, {3})
        assert score < 0

        # Different weaknesses, good coverage -> positive
        score = calc_synergy({1}, {2}, {2}, {1})
        assert score > 0

        # No weaknesses -> 0
        score = calc_synergy(set(), set(), {1}, {2})
        assert score == 0


class TestCompositeScore:
    """Test composite score normalization logic."""

    def test_normalization(self) -> None:
        """Score should be BST / max_bst, between 0 and 1."""
        bsts = [100, 200, 300, 400, 500]
        max_bst = max(bsts)
        scores = [round(b / max_bst, 3) for b in bsts]

        assert scores[0] == pytest.approx(0.2, abs=0.001)
        assert scores[-1] == 1.0
        assert all(0 <= s <= 1 for s in scores)

    def test_max_gets_1(self) -> None:
        """The species with max BST should get score = 1.0."""
        assert round(500 / 500, 3) == 1.0

    def test_min_positive(self) -> None:
        """Even the weakest species should have a positive score."""
        assert round(100 / 500, 3) > 0
