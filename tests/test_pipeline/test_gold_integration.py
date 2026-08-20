"""Integration tests for gold layer — verify DB state after computation.

These require a running Postgres with data. Mark as integration.
"""

import pytest

from vgc_recommender.pipeline.utils.db import get_connection


@pytest.mark.integration
class TestCompositeScore:
    """Verify gold_composite_score table constraints."""

    def test_all_species_have_score(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM dim_pokemon_species")
            species_count = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM gold_composite_score")
            gold_count = cur.fetchone()["count"]
        assert gold_count == species_count

    def test_all_scores_in_range(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_composite_score "
                "WHERE composite_score < 0 OR composite_score > 1"
            )
            bad = cur.fetchone()["count"]
        assert bad == 0

    def test_one_score_is_exactly_one(self) -> None:
        """The species with max BST should have score = 1.0."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_composite_score WHERE composite_score = 1.0"
            )
            count = cur.fetchone()["count"]
        assert count >= 1

    def test_format_id_present(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM gold_composite_score WHERE format_id = 1")
            count = cur.fetchone()["count"]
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
            bad = cur.fetchone()["count"]
        assert bad == 0

    def test_all_scores_in_range(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM gold_synergy_matrix "
                "WHERE synergy_score < -1 OR synergy_score > 1"
            )
            bad = cur.fetchone()["count"]
        assert bad == 0

    def test_reasonable_pair_count(self) -> None:
        """Should be C(n,2) = n*(n-1)/2 pairs for n species."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM dim_pokemon_species")
            n = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM gold_synergy_matrix")
            pairs = cur.fetchone()["count"]
        expected = n * (n - 1) // 2
        assert pairs == expected

    def test_known_good_pair(self) -> None:
        """Mr. Mime (Psychic/Fairy) + Grimer-Alola (Poison) should be positive."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT synergy_score FROM gold_synergy_matrix g "
                "JOIN dim_pokemon_species a ON a.species_id = g.species_a_id "
                "JOIN dim_pokemon_species b ON b.species_id = g.species_b_id "
                "WHERE a.name = 'mr-mime' AND b.name = 'Grimer Alola'"
            )
            row = cur.fetchone()
        assert row is not None
        assert row["synergy_score"] > 0


@pytest.mark.integration
class TestRoleVectors:
    """Verify gold_role_vector table constraints."""

    def test_all_species_have_roles(self) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(DISTINCT species_id) FROM gold_role_vector")
            distinct = cur.fetchone()["count"]
            cur.execute("SELECT count(*) FROM dim_pokemon_species")
            total = cur.fetchone()["count"]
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
            bad = cur.fetchone()["count"]
        assert bad == 0

    def test_deoxys_attack_is_top_physical(self) -> None:
        """Deoxys Attack has max Atk + Spe, should be top physical attacker."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT r.score FROM gold_role_vector r "
                "JOIN dim_pokemon_species s USING (species_id) "
                "WHERE s.name = 'Deoxys Attack' "
                "AND r.role_template = 'physical_attacker'"
            )
            row = cur.fetchone()
        if row:
            assert row["score"] == 100.0
