"""Unit tests for type interaction table functions."""

from __future__ import annotations

from vgc_recommender.pipeline.utils.type_table import (
    TYPE_USAGE_WEIGHTS,
    compute_defensive_score,
    compute_offensive_score,
    compute_type_table,
)


# Minimal matrix: only Steel(17) and Fairy(18) have non-1.0 interactions
def _simple_eff():
    e = {}
    for a in range(1, 19):
        for d in range(1, 19):
            e[(a, d)] = 1.0
    # Steel resists most things
    for a in [1, 4, 5, 6, 10, 11, 12, 15, 16, 18]:
        e[(a, 17)] = 0.5
    e[(8, 17)] = 0.0  # Poison immune to Steel
    e[(2, 17)] = 2.0  # Fire > Steel
    e[(9, 17)] = 2.0  # Ground > Steel
    # Fairy resists some
    for a in [1, 2, 4, 12, 16]:
        e[(a, 18)] = 0.5
    e[(8, 18)] = 2.0  # Poison > Fairy
    e[(17, 18)] = 2.0  # Steel > Fairy
    e[(15, 18)] = 0.0  # Dragon immune to Fairy
    return e


EFF = _simple_eff()


class TestComputeTypeTable:
    def test_single_type_defensive(self):
        tt = compute_type_table([1], EFF)  # Normal
        assert 7 in tt["defensive"][2.0]  # Weak to Fighting

    def test_steel_fairy_defensive(self):
        tt = compute_type_table([17, 18], EFF)
        assert 8 in tt["defensive"][0.0]  # Immune to Poison
        assert 15 in tt["defensive"][0.0]  # Immune to Dragon
        assert 2 in tt["defensive"][2.0]  # SE from Fire
        assert 9 in tt["defensive"][2.0]  # SE from Ground

    def test_steel_fairy_offensive(self):
        tt = compute_type_table([17, 18], EFF)
        assert 18 in tt["offensive"][2.0]  # Steel > Fairy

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
        steel_fairy = compute_defensive_score(compute_type_table([17, 18], EFF))
        normal = compute_defensive_score(compute_type_table([1], EFF))
        assert steel_fairy > normal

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
        assert abs(total - 1.0) < 0.01

    def test_all_18_types_covered(self):
        for t in range(1, 19):
            assert t in TYPE_USAGE_WEIGHTS
