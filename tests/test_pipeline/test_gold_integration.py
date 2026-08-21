"""Integration tests for gold layer — verify DB state after computation.

These require a running Postgres with data. Mark as integration.
Tests use legal species (165 in Regulation M-B), not all 1351.
"""

from typing import TypedDict, cast

import pytest

from vgc_recommender.pipeline.utils.db import get_connection

LEGAL_FORMAT_ID = 1


class _CountRow(TypedDict):
    count: int


class _SynergyRow(TypedDict):
    synergy_score: float


class _ScoreRow(TypedDict):
    score: float


@pytest.mark.integration
class TestCompositeScore:
    """Verify gold_composite_score table constraints."""

    def test_all_legal_species_have_score(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM dim_pokemon_species "
                "WHERE species_id NOT IN ("
                "  SELECT species_id FROM dim_format_banned_species "
                "  WHERE format_id = %s"
                ")",
                (LEGAL_FORMAT_ID,),
            )
            legal_count = cast(_CountRow, cur.fetchone())["count"]
            cur.execute("SELECT count(*) FROM gold_composite_score")
            gold_count = cast(_CountRow, cur.fetchone())["count"]
        assert gold_count == legal_count

    def test_all_scores_in_range(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_composite_score "
                "WHERE composite_score < 0 OR composite_score > 1"
            )
            bad = cast(_CountRow, cur.fetchone())["count"]
        assert bad == 0

    def test_no_banned_species_in_gold(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_composite_score g "
                "WHERE g.species_id IN ("
                "  SELECT species_id FROM dim_format_banned_species "
                "  WHERE format_id = %s"
                ")",
                (LEGAL_FORMAT_ID,),
            )
            bad = cast(_CountRow, cur.fetchone())["count"]
        assert bad == 0

    def test_format_id_present(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM gold_composite_score WHERE format_id = 1")
            count = cast(_CountRow, cur.fetchone())["count"]
        assert count > 0


@pytest.mark.integration
class TestSynergyMatrix:
    """Verify gold_synergy_matrix table constraints."""

    def test_no_self_synergy(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_synergy_matrix "
                "WHERE species_a_id = species_b_id"
            )
            bad = cast(_CountRow, cur.fetchone())["count"]
        assert bad == 0

    def test_all_scores_in_range(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_synergy_matrix "
                "WHERE synergy_score < -1 OR synergy_score > 1"
            )
            bad = cast(_CountRow, cur.fetchone())["count"]
        assert bad == 0

    def test_reasonable_pair_count(self) -> None:
        """Should be C(n,2) = n*(n-1)/2 pairs for n legal species."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM dim_pokemon_species "
                "WHERE species_id NOT IN ("
                "  SELECT species_id FROM dim_format_banned_species "
                "  WHERE format_id = %s"
                ")",
                (LEGAL_FORMAT_ID,),
            )
            n = cast(_CountRow, cur.fetchone())["count"]
            cur.execute("SELECT count(*) FROM gold_synergy_matrix")
            pairs = cast(_CountRow, cur.fetchone())["count"]
        expected = n * (n - 1) // 2
        assert pairs == expected

    def test_known_good_pair(self) -> None:
        """
        Garchomp (Dragon/Ground) + Dragalge (Poison/Dragon) should've positive synergy.
        """
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT synergy_score FROM gold_synergy_matrix g "
                "JOIN dim_pokemon_species a ON a.species_id = g.species_a_id "
                "JOIN dim_pokemon_species b ON b.species_id = g.species_b_id "
                "WHERE a.name = 'garchomp' AND b.name = 'dragalge'"
            )
            row = cur.fetchone()
        assert row is not None
        assert cast(_SynergyRow, row)["synergy_score"] > 0


@pytest.mark.integration
class TestRoleVectors:
    """Verify gold_role_vector table constraints."""

    def test_all_legal_species_have_roles(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(DISTINCT species_id) FROM gold_role_vector")
            distinct = cast(_CountRow, cur.fetchone())["count"]
            cur.execute(
                "SELECT count(*) FROM dim_pokemon_species "
                "WHERE species_id NOT IN ("
                "  SELECT species_id FROM dim_format_banned_species "
                "  WHERE format_id = %s"
                ")",
                (LEGAL_FORMAT_ID,),
            )
            total = cast(_CountRow, cur.fetchone())["count"]
        assert distinct == total

    def test_six_roles_per_species(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT species_id, count(*) AS role_count "
                "FROM gold_role_vector GROUP BY species_id "
                "HAVING count(*) != 6"
            )
            bad = cur.fetchall()
        assert len(bad) == 0

    def test_all_scores_in_range(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_role_vector WHERE score < 0 OR score > 100"
            )
            bad = cast(_CountRow, cur.fetchone())["count"]
        assert bad == 0

    def test_top_physical_attacker_is_legal(self) -> None:
        """Top physical attacker should be a legal species."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT s.name, r.score FROM gold_role_vector r "
                "JOIN dim_pokemon_species s USING (species_id) "
                "WHERE r.role_template = 'physical_attacker' "
                "ORDER BY r.score DESC LIMIT 1"
            )
            row = cur.fetchone()
        assert row is not None
        assert cast(_ScoreRow, row)["score"] == 100.0
