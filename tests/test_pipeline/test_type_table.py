"""Unit tests for type interaction table functions."""

from __future__ import annotations

from vgc_recommender.pipeline.utils.type_table import (
    TYPE_USAGE_WEIGHTS,
    compute_defensive_score,
    compute_offensive_score,
    compute_type_table,
)


def _simple_eff() -> dict[tuple[int, int], float]:
    """Simple but complete effectiveness matrix for testing."""
    e: dict[tuple[int, int], float] = {}
    for a in range(1, 19):
        for d in range(1, 19):
            e[(a, d)] = 1.0
    e[7, 1] = 2.0
    # Steel(17): weak to Fire(2), Ground(9); immune to Poison(8)
    e[2, 17] = 2.0
    e[9, 17] = 2.0
    e[8, 17] = 0.0
    # Steel resists many
    for a in [1, 3, 4, 5, 6, 10, 11, 12, 15, 16]:
        e[a, 17] = 0.5
    # Fairy(18): weak to Poison(8), Steel(17); immune to Dragon(15)
    e[8, 18] = 2.0
    e[17, 18] = 2.0
    e[15, 18] = 0.0
    # Fairy resists Bug(12), Dark(16), Fighting(7)
    for a in [7, 12, 16]:
        e[a, 18] = 0.5
    return e


EFF = _simple_eff()


class TestComputeTypeTable:
    def test_single_type_normal_weak_to_fighting(self):
        tt = compute_type_table([1], EFF)
        assert 7 in tt["defensive"][2.0]

    def test_steel_fairy_defensive(self):
        tt = compute_type_table([17, 18], EFF)
        assert 8 in tt["defensive"][0.0]
        assert 15 in tt["defensive"][0.0]
        assert 2 in tt["defensive"][2.0]
        assert 9 in tt["defensive"][2.0]

    def test_steel_fairy_offensive(self):
        tt = compute_type_table([17, 18], EFF)
        assert 18 in tt["offensive"][2.0]

    def test_all_18_types_defensive(self):
        tt = compute_type_table([17, 18], EFF)
        total = sum(len(v) for v in tt["defensive"].values())
        assert total == 18

    def test_all_18_types_offensive(self):
        tt = compute_type_table([17, 18], EFF)
        total = sum(len(v) for v in tt["offensive"].values())
        assert total == 18

    def test_single_type_no_4x(self):
        tt = compute_type_table([17], EFF)
        assert len(tt["defensive"].get(4.0, [])) == 0


class TestDefensiveScore:
    def test_steel_fairy_higher_than_normal(self):
        sf = compute_defensive_score(compute_type_table([17, 18], EFF))
        n = compute_defensive_score(compute_type_table([1], EFF))
        assert sf > n

    def test_score_in_range(self):
        for t in range(1, 19):
            tt = compute_type_table([t], EFF)
            score = compute_defensive_score(tt)
            assert 0 <= score <= 1, f"Type {t} score {score} out of range"


class TestOffensiveScore:
    def test_score_in_range(self):
        for t in range(1, 19):
            tt = compute_type_table([t], EFF)
            score = compute_offensive_score(tt)
            assert 0 <= score <= 1, f"Type {t} score {score} out of range"


class TestTypeUsageWeights:
    def test_weights_sum_to_one(self):
        total = sum(TYPE_USAGE_WEIGHTS.values())
        assert abs(total - 1.0) < 0.1

    def test_all_18_types_covered(self):
        for t in range(1, 19):
            assert t in TYPE_USAGE_WEIGHTS


class TestDamageFormula:
    """Tests for the Gen V+ damage formula implementation."""

    def test_stab_bonus_same_type(self):
        from vgc_recommender.pipeline.utils.type_table import get_stab_bonus

        assert get_stab_bonus([2], 2) == 1.5  # Fire move on Fire species

    def test_stab_bonus_different_type(self):
        from vgc_recommender.pipeline.utils.type_table import get_stab_bonus

        assert get_stab_bonus([2], 3) == 1.0  # Water move on Fire species

    def test_stab_bonus_dual_type(self):
        from vgc_recommender.pipeline.utils.type_table import get_stab_bonus

        assert get_stab_bonus([2, 10], 10) == 1.5  # Flying move on Charizard

    def test_damage_formula_basic(self):
        from vgc_recommender.pipeline.utils.type_table import calculate_damage

        # 90 BP move, 100 Atk, 100 Def, neutral, no STAB
        damage = calculate_damage(
            base_power=90,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
        )
        assert 40 < damage < 43

    def test_damage_formula_with_stab(self):
        from vgc_recommender.pipeline.utils.type_table import calculate_damage

        damage_stab = calculate_damage(
            base_power=90,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.5,
            accuracy=100,
        )
        damage_no_stab = calculate_damage(
            base_power=90,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
        )
        assert damage_stab == damage_no_stab * 1.5

    def test_damage_formula_with_effectiveness(self):
        from vgc_recommender.pipeline.utils.type_table import calculate_damage

        damage_se = calculate_damage(
            base_power=90,
            stat=100,
            avg_def=100,
            effectiveness=2.0,
            stab=1.0,
            accuracy=100,
        )
        damage_neutral = calculate_damage(
            base_power=90,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
        )
        assert damage_se == damage_neutral * 2.0

    def test_damage_formula_with_accuracy(self):
        from vgc_recommender.pipeline.utils.type_table import calculate_damage

        damage_full = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
        )
        damage_90 = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=90,
        )
        # Accuracy applies to base_power: 100 * 0.9 = 90 effective BP
        # So damage_90 should be less than damage_full
        assert damage_90 < damage_full
        # The ratio should reflect the accuracy penalty
        assert abs(damage_90 / damage_full - 0.9) < 0.01

    def test_damage_formula_no_accuracy(self):
        from vgc_recommender.pipeline.utils.type_table import calculate_damage

        damage_no_acc = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=None,
        )
        damage_with_acc = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
        )
        assert damage_no_acc == damage_with_acc

    def test_damage_formula_4x_effectiveness(self):
        from vgc_recommender.pipeline.utils.type_table import calculate_damage

        damage_4x = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=4.0,
            stab=1.5,
            accuracy=100,
        )
        damage_neutral = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
        )
        # 4x * 1.5 STAB = 6x multiplier on base damage
        assert damage_4x > damage_neutral * 5

    def test_damage_formula_level100(self):
        from vgc_recommender.pipeline.utils.type_table import calculate_damage

        damage_50 = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
            level=50,
        )
        damage_100 = calculate_damage(
            base_power=100,
            stat=100,
            avg_def=100,
            effectiveness=1.0,
            stab=1.0,
            accuracy=100,
            level=100,
        )
        # Level100 factor=0.84, Level50 factor=0.44 → ~1.91x more damage
        assert damage_100 > damage_50 * 1.8
