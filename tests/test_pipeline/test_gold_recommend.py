"""Tests for the recommendation engine."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from vgc_recommender.pipeline.gold.recommend import (
    TeamGapReport,
    _compute_coverage_improvement,  # pyright: ignore[reportPrivateUsage]
    _compute_role_gap_score,  # pyright: ignore[reportPrivateUsage]
    analyze_team_gaps,
    evaluate_team,
    score_candidate,
)


class TestAnalyzeTeamGaps:
    """Tests for team gap analysis."""

    @patch("vgc_recommender.pipeline.gold.recommend.get_species_types")
    @patch("vgc_recommender.pipeline.gold.recommend.get_weaknesses")
    def test_empty_team_returns_all_zeros(
        self,
        mock_weaknesses: MagicMock,
        mock_species_types: MagicMock,
    ) -> None:
        mock_species_types.return_value = {}
        mock_weaknesses.return_value = {}

        mock_conn = MagicMock()
        result = analyze_team_gaps(mock_conn, [])
        assert result["types_hit_se"] == 0
        assert result["types_resisted"] == 18

    @patch("vgc_recommender.pipeline.gold.recommend.get_species_types")
    @patch("vgc_recommender.pipeline.gold.recommend.get_weaknesses")
    def test_team_with_species_has_types(
        self,
        mock_weaknesses: MagicMock,
        mock_species_types: MagicMock,
    ) -> None:
        mock_species_types.return_value = {1: [10]}
        mock_weaknesses.return_value = {}

        mock_conn = MagicMock()
        result = analyze_team_gaps(mock_conn, [1])
        assert result["types_hit_se"] >= 0

    @patch("vgc_recommender.pipeline.gold.recommend.get_species_types")
    @patch("vgc_recommender.pipeline.gold.recommend.get_weaknesses")
    def test_fire_type_covers_grass(
        self,
        mock_weaknesses: MagicMock,
        mock_species_types: MagicMock,
    ) -> None:
        # Species 1 is Fire type (type_id=10)
        mock_species_types.return_value = {1: [10]}
        # Grass type (12) is weak to Fire (10)
        mock_weaknesses.return_value = {12: {10}}

        mock_conn = MagicMock()
        result = analyze_team_gaps(mock_conn, [1])
        assert result["types_hit_se"] >= 1

    @patch("vgc_recommender.pipeline.gold.recommend.get_species_types")
    @patch("vgc_recommender.pipeline.gold.recommend.get_weaknesses")
    def test_two_pokemon_combine_coverage(
        self,
        mock_weaknesses: MagicMock,
        mock_species_types: MagicMock,
    ) -> None:
        # Species 1 is Fire, Species 2 is Water
        mock_species_types.return_value = {1: [10], 2: [11]}
        # Fire covers Grass (12), Water covers Fire (10), Rock (6), Ground (5)
        mock_weaknesses.return_value = {
            12: {10},  # Grass weak to Fire
            10: {11},  # Fire weak to Water
            6: {11},  # Rock weak to Water
            5: {11},  # Ground weak to Water
        }

        mock_conn = MagicMock()
        result_single = analyze_team_gaps(mock_conn, [1])
        result_pair = analyze_team_gaps(mock_conn, [1, 2])
        assert result_pair["types_hit_se"] >= result_single["types_hit_se"]


class TestCoverageImprovement:
    """Tests for coverage improvement calculation."""

    @patch("vgc_recommender.pipeline.gold.recommend.analyze_team_gaps")
    def test_empty_team_improvement_is_zero(self, mock_gaps: MagicMock) -> None:
        # Both before and after return same gaps (empty team)
        mock_gaps.return_value = TeamGapReport(
            offensive_coverage=0.0,
            defensive_coverage=1.0,
            offensive_missing=[],
            defensive_weak=[],
            types_hit_se=0,
            types_resisted=18,
        )

        mock_conn = MagicMock()
        result = _compute_coverage_improvement(mock_conn, 100, [])
        assert result == 0.0


class TestRoleGapScore:
    """Tests for role gap scoring."""

    def test_empty_team_returns_zero(self) -> None:
        mock_conn = MagicMock()
        # When team is empty, team_roles is empty, all candidate roles are gap fills
        with patch.object(mock_conn, "cursor") as mock_cursor_ctx:
            mock_cursor = MagicMock()
            mock_cursor_ctx.return_value.__enter__ = MagicMock(return_value=mock_cursor)
            mock_cursor_ctx.return_value.__exit__ = MagicMock(return_value=False)
            # First call: team roles (empty), second call: candidate roles
            mock_cursor.fetchall.side_effect = [
                [],  # team roles
                [{"role_template": "attacker", "score": 80.0}],  # candidate
            ]
            result = _compute_role_gap_score(mock_conn, 100, [])
            assert result >= 0.0

    def test_role_gap_score_bounded(self) -> None:
        mock_conn = MagicMock()
        with patch.object(mock_conn, "cursor") as mock_cursor_ctx:
            mock_cursor = MagicMock()
            mock_cursor_ctx.return_value.__enter__ = MagicMock(return_value=mock_cursor)
            mock_cursor_ctx.return_value.__exit__ = MagicMock(return_value=False)
            # Team already covers all roles well
            mock_cursor.fetchall.side_effect = [
                [
                    {"role_template": "attacker", "team_max": 90.0},
                    {"role_template": "wall", "team_max": 85.0},
                ],
                [
                    {"role_template": "attacker", "score": 80.0},
                    {"role_template": "wall", "score": 75.0},
                ],
            ]
            result = _compute_role_gap_score(mock_conn, 100, [1, 2])
            assert 0.0 <= result <= 1.0


class TestScoreCandidate:
    """Tests for candidate scoring."""

    @patch("vgc_recommender.pipeline.gold.recommend._compute_role_gap_score")
    @patch("vgc_recommender.pipeline.gold.recommend._compute_coverage_improvement")
    @patch("vgc_recommender.pipeline.gold.recommend._compute_synergy_with_team")
    def test_score_candidate_returns_dict(
        self,
        mock_synergy: MagicMock,
        mock_coverage: MagicMock,
        mock_role: MagicMock,
    ) -> None:
        mock_synergy.return_value = 0.5
        mock_coverage.return_value = 0.3
        mock_role.return_value = 0.2

        mock_conn = MagicMock()
        with patch.object(mock_conn, "cursor") as mock_cursor_ctx:
            mock_cursor = MagicMock()
            mock_cursor_ctx.return_value.__enter__ = MagicMock(return_value=mock_cursor)
            mock_cursor_ctx.return_value.__exit__ = MagicMock(return_value=False)
            # Power query + name query
            mock_cursor.fetchone.side_effect = [
                {"composite_score": 0.8},  # power
                {"name": "Garchomp"},  # name
            ]
            result = score_candidate(mock_conn, 100, [1, 2, 3])
            assert "final_score" in result
            assert "composite_score" in result
            assert "synergy_score" in result

    @patch("vgc_recommender.pipeline.gold.recommend._compute_role_gap_score")
    @patch("vgc_recommender.pipeline.gold.recommend._compute_coverage_improvement")
    @patch("vgc_recommender.pipeline.gold.recommend._compute_synergy_with_team")
    def test_custom_weights_affect_final_score(
        self,
        mock_synergy: MagicMock,
        mock_coverage: MagicMock,
        mock_role: MagicMock,
    ) -> None:
        mock_synergy.return_value = 1.0
        mock_coverage.return_value = 1.0
        mock_role.return_value = 1.0

        mock_conn = MagicMock()
        with patch.object(mock_conn, "cursor") as mock_cursor_ctx:
            mock_cursor = MagicMock()
            mock_cursor_ctx.return_value.__enter__ = MagicMock(return_value=mock_cursor)
            mock_cursor_ctx.return_value.__exit__ = MagicMock(return_value=False)
            mock_cursor.fetchone.side_effect = [
                {"composite_score": 1.0},
                {"name": "Test"},
            ]
            weights = {
                "power": 0.5,
                "synergy": 0.5,
                "coverage": 0.0,
                "role_fit": 0.0,
            }
            result = score_candidate(mock_conn, 100, [1, 2], weights=weights)
            # Final = 0.5*1.0 + 0.5*1.0 + 0.0*1.0 + 0.0*1.0 = 1.0
            assert result["final_score"] == 1.0


class TestEvaluateTeam:
    """Tests for full team evaluation."""

    @patch("vgc_recommender.pipeline.gold.recommend.analyze_team_gaps")
    def test_evaluate_team_returns_report(self, mock_gaps: MagicMock) -> None:
        mock_gaps.return_value = TeamGapReport(
            offensive_coverage=0.8,
            defensive_coverage=0.6,
            offensive_missing=[1, 2],
            defensive_weak=[3, 4],
            types_hit_se=14,
            types_resisted=12,
        )

        mock_conn = MagicMock()
        with patch.object(mock_conn, "cursor") as mock_cursor_ctx:
            mock_cursor = MagicMock()
            mock_cursor_ctx.return_value.__enter__ = MagicMock(return_value=mock_cursor)
            mock_cursor_ctx.return_value.__exit__ = MagicMock(return_value=False)
            # Role query + power query
            mock_cursor.fetchall.return_value = [
                {"role_template": "attacker", "team_max": 85.0},
            ]
            mock_cursor.fetchone.return_value = {"avg_power": 0.75}

            result = evaluate_team(mock_conn, [1, 2, 3, 4, 5, 6])
            assert result["team_size"] == 6
            assert "type_coverage" in result
            assert "role_count" in result
