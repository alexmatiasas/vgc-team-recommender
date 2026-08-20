"""PokeAPI scraper — fetch Pokemon data and populate dimension tables.

Fetches the full Pokedex from PokeAPI (https://pokeapi.co):
- dim_pokemon_species (~1000+ species)
- dim_type (20 types)
- dim_ability (300+ abilities)
- dim_move (900+ moves)
- species_type, species_ability, species_move (junction tables)

Usage:
    from pipeline.scrapers.pokeapi import PokeAPIScraper
    scraper = PokeAPIScraper()
    scraper.scrape_all()
"""

import re

from vgc_recommender.pipeline.config.logging import get_logger
from vgc_recommender.pipeline.config.settings import settings
from vgc_recommender.pipeline.models.dimensions import DimPokemonSpecies
from vgc_recommender.pipeline.scrapers.base import RateLimiter, fetch_json, retry
from vgc_recommender.pipeline.utils.db import get_connection

logger = get_logger(__name__)

# Type map: PokeAPI type name -> numeric ID
TYPE_MAP: dict[str, int] = {
    "normal": 1,
    "fire": 2,
    "water": 3,
    "electric": 4,
    "grass": 5,
    "ice": 6,
    "fighting": 7,
    "poison": 8,
    "ground": 9,
    "flying": 10,
    "psychic": 11,
    "bug": 12,
    "rock": 13,
    "ghost": 14,
    "dragon": 15,
    "dark": 16,
    "steel": 17,
    "fairy": 18,
    "stellar": 19,
    "unknown": 20,
}

# SQL constants
SQL_INSERT_TYPE = (
    "INSERT INTO dim_type (type_id, name) "
    "VALUES (%s, %s) ON CONFLICT (type_id) DO NOTHING"
)
SQL_INSERT_SPECIES = (
    "INSERT INTO dim_pokemon_species "
    "(species_id, name, base_species_id, base_hp, base_atk, base_def, "
    "base_spatk, base_spdef, base_spe) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (species_id) DO NOTHING"
)
SQL_INSERT_SPECIES_TYPE = (
    "INSERT INTO species_type (species_id, type_id, slot) "
    "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING"
)
SQL_SELECT_ABILITY = "SELECT ability_id FROM dim_ability WHERE name = %s"
SQL_SELECT_MAX_ABILITY = (
    "SELECT COALESCE(MAX(ability_id), 0) + 1 AS next_id FROM dim_ability"
)
SQL_INSERT_ABILITY = (
    "INSERT INTO dim_ability (ability_id, name) "
    "VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING ability_id"
)
SQL_INSERT_SPECIES_ABILITY = (
    "INSERT INTO species_ability (species_id, ability_id, slot) "
    "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING"
)
SQL_SELECT_MOVE = "SELECT move_id FROM dim_move WHERE name = %s"
SQL_SELECT_MAX_MOVE = "SELECT COALESCE(MAX(move_id), 0) + 1 AS next_id FROM dim_move"
SQL_INSERT_MOVE = (
    "INSERT INTO dim_move (move_id, name, category) "
    "VALUES (%s, %s, 'status') ON CONFLICT DO NOTHING RETURNING move_id"
)
SQL_INSERT_SPECIES_MOVE = (
    "INSERT INTO species_move (species_id, move_id) "
    "VALUES (%s, %s) ON CONFLICT DO NOTHING"
)


class PokeAPIScraper:
    """Scrapes the PokeAPI and writes to PostgreSQL."""

    def __init__(self) -> None:
        self.base_url = settings.pokeapi_base_url
        self.rate_limiter = RateLimiter(settings.pokeapi_rate_limit_delay)
        self.timeout = settings.pokeapi_request_timeout
        logger.info("pokeapi_scraper_initialized base_url=%s", self.base_url)

    # ── Fetchers ───────────────────────────────────────────────────────

    @retry(max_attempts=3)
    def _fetch_pokemon_list(self) -> list[dict[str, str]]:
        """Fetch the full list of Pokemon (name + URL)."""
        url = f"{self.base_url}/pokemon?limit=10000"
        data = fetch_json(url, timeout=self.timeout)
        return data["results"]

    @retry(max_attempts=3)
    def _fetch_pokemon_details(self, url: str) -> dict[str, object]:
        """Fetch detailed info for one Pokemon."""
        return fetch_json(url, timeout=self.timeout)

    @retry(max_attempts=3)
    def _fetch_type_list(self) -> list[dict[str, str]]:
        """Fetch all types."""
        url = f"{self.base_url}/type"
        data = fetch_json(url, timeout=self.timeout)
        return data["results"]

    @retry(max_attempts=3)
    def _fetch_ability_details(self, url: str) -> dict[str, object]:
        """Fetch ability details."""
        return fetch_json(url, timeout=self.timeout)

    # ── Extractors ─────────────────────────────────────────────────────

    def _extract_pokemon(self, details: dict[str, object]) -> DimPokemonSpecies:
        """Extract Pokemon species from API response."""
        stats_raw = details["stats"]  # type: ignore[index]
        stats: dict[str, int] = {}
        for s in stats_raw:  # type: ignore[union-attr]
            stat_name: str = s["stat"]["name"]  # type: ignore[index]
            stat_value: int = s["base_stat"]  # type: ignore[index]
            stats[stat_name] = stat_value

        name: str = details["name"]  # type: ignore[union-attr]
        pokemon_id: int = details["id"]  # type: ignore[union-attr]

        # Extract base_species_id from species.url
        # e.g. /pokemon-species/479/ -> 479 (base Rotom)
        base_species_id: int | None = None
        species_url: str = details["species"]["url"]  # type: ignore[index, union-attr]
        match = re.search(r"/pokemon-species/(\d+)/", species_url)  # type: ignore
        if match:
            candidate = int(match.group(1))
            if candidate != pokemon_id:
                base_species_id = candidate

        return DimPokemonSpecies(
            species_id=pokemon_id,
            name=name.replace("-", " ").title(),
            base_species_id=base_species_id,
            base_hp=stats["hp"],
            base_atk=stats["attack"],
            base_def=stats["defense"],
            base_spatk=stats["special-attack"],
            base_spdef=stats["special-defense"],
            base_spe=stats["speed"],
        )

    def _extract_types(self, details: dict[str, object]) -> list[tuple[int, int, int]]:
        """Extract (species_id, type_id, slot) tuples from API response."""
        types_raw = details["types"]  # type: ignore[index]
        result: list[tuple[int, int, int]] = []
        pokemon_id: int = details["id"]  # type: ignore[union-attr]
        for t in types_raw:  # type: ignore[union-attr]
            type_name: str = t["type"]["name"]  # type: ignore[index]
            slot: int = t["slot"]  # type: ignore[index]
            type_id = TYPE_MAP.get(type_name, 0)  # type: ignore
            if type_id:
                result.append((pokemon_id, type_id, slot))  # type: ignore
        return result

    def _extract_abilities(self, details: dict[str, object]) -> list[tuple[str, bool]]:
        """Extract (ability_name, is_hidden) tuples from API response."""
        abilities_raw = details["abilities"]  # type: ignore[index]
        result: list[tuple[str, bool]] = []
        for a in abilities_raw:  # type: ignore[union-attr]
            ability_name: str = a["ability"]["name"]  # type: ignore[index]
            is_hidden: bool = a["is_hidden"]  # type: ignore[index]
            result.append((ability_name, is_hidden))  # type: ignore
        return result

    def _extract_moves(self, details: dict[str, object]) -> list[str]:
        """Extract move names from API response."""
        moves_raw = details["moves"]  # type: ignore[index]
        return [m["move"]["name"] for m in moves_raw]  # type: ignore[union-attr]

    # ── DB Inserters ───────────────────────────────────────────────────

    def _insert_type(self, conn: object, type_id: int, name: str) -> None:
        """Insert a type if it doesn't exist."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(SQL_INSERT_TYPE, (type_id, name))  # type: ignore

    def _insert_species(self, conn: object, pokemon: DimPokemonSpecies) -> None:
        """Insert a Pokemon species."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(  # type: ignore
                SQL_INSERT_SPECIES,
                (
                    pokemon.species_id,
                    pokemon.name,
                    pokemon.base_species_id,
                    pokemon.base_hp,
                    pokemon.base_atk,
                    pokemon.base_def,
                    pokemon.base_spatk,
                    pokemon.base_spdef,
                    pokemon.base_spe,
                ),
            )

    def _insert_species_types(
        self,
        conn: object,
        _species_id: int,
        type_tuples: list[tuple[int, int, int]],
    ) -> None:
        """Insert species-type relationships."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            for sid, tid, slot in type_tuples:
                cur.execute(SQL_INSERT_SPECIES_TYPE, (sid, tid, slot))  # type: ignore

    def _insert_ability(self, conn: object, name: str) -> int:
        """Insert an ability and return its ID (or existing ID)."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(SQL_SELECT_ABILITY, (name,))  # type: ignore
            row = cur.fetchone()  # type: ignore
            if row:
                return row["ability_id"]  # type: ignore[return-value]

            cur.execute(SQL_SELECT_MAX_ABILITY)  # type: ignore
            new_id: int = cur.fetchone()["next_id"]  # type: ignore[union-attr]
            cur.execute(SQL_INSERT_ABILITY, (new_id, name))  # type: ignore
            result = cur.fetchone()  # type: ignore
            return result["ability_id"] if result else new_id  # type: ignore[return-value]

    def _insert_species_abilities(
        self,
        conn: object,
        species_id: int,
        abilities: list[tuple[str, bool]],
    ) -> None:
        """Insert species-ability relationships."""
        for name, is_hidden in abilities:
            ability_id = self._insert_ability(conn, name)
            slot = "hidden" if is_hidden else "slot_1"
            with conn.cursor() as cur:  # type: ignore[union-attr]
                cur.execute(  # type: ignore
                    SQL_INSERT_SPECIES_ABILITY,
                    (species_id, ability_id, slot),
                )

    def _insert_move(self, conn: object, name: str) -> int:
        """Insert a move and return its ID (or existing ID)."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(SQL_SELECT_MOVE, (name,))  # type: ignore
            row = cur.fetchone()  # type: ignore
            if row:
                return row["move_id"]  # type: ignore[return-value]

            cur.execute(SQL_SELECT_MAX_MOVE)  # type: ignore
            new_id: int = cur.fetchone()["next_id"]  # type: ignore[union-attr]
            cur.execute(SQL_INSERT_MOVE, (new_id, name))  # type: ignore
            result = cur.fetchone()  # type: ignore
            return result["move_id"] if result else new_id  # type: ignore[return-value]

    def _insert_species_moves(
        self, conn: object, species_id: int, moves: list[str]
    ) -> None:
        """Insert species-move relationships (limited to 20 per species)."""
        for name in moves[:20]:
            move_id = self._insert_move(conn, name)
            with conn.cursor() as cur:  # type: ignore[union-attr]
                cur.execute(SQL_INSERT_SPECIES_MOVE, (species_id, move_id))  # type: ignore

    # ── Main Scraper ───────────────────────────────────────────────────

    def scrape_types(self, conn: object) -> None:
        """Scrape all Pokemon types from PokeAPI."""
        logger.info("scraping_types")
        types = self._fetch_type_list()
        for i, t in enumerate(types, 1):
            name: str = t["name"]
            self._insert_type(conn, i, name)
            logger.info("type_inserted type_id=%d name=%s", i, name)
            self.rate_limiter.wait()
        logger.info("types_scraped count=%d", len(types))

    def scrape_pokemon(self, conn: object) -> None:
        """Scrape all Pokemon species from PokeAPI."""
        pokemon_list = self._fetch_pokemon_list()
        total = len(pokemon_list)
        logger.info("pokemon_list_fetched count=%d", total)

        for i, p in enumerate(pokemon_list, 1):
            try:
                name: str = p["name"]
                url: str = p["url"]
                logger.info(
                    "fetching_pokemon index=%d total=%d name=%s",
                    i,
                    total,
                    name,
                )

                details = self._fetch_pokemon_details(url)
                pokemon = self._extract_pokemon(details)
                types = self._extract_types(details)
                abilities = self._extract_abilities(details)
                moves = self._extract_moves(details)

                self._insert_species(conn, pokemon)
                self._insert_species_types(conn, pokemon.species_id, types)
                self._insert_species_abilities(conn, pokemon.species_id, abilities)
                self._insert_species_moves(conn, pokemon.species_id, moves)

                logger.info(
                    "pokemon_saved species_id=%d name=%s",
                    pokemon.species_id,
                    pokemon.name,
                )
                self.rate_limiter.wait()

            except Exception as e:
                logger.error(
                    "pokemon_error name=%s error=%s",
                    p.get("name", "?"),
                    str(e),
                )
                conn.rollback()  # type: ignore[union-attr]
                continue

    def scrape_all(self) -> None:
        """Run the full PokeAPI scrape."""
        logger.info("pokeapi_scrape_started")
        with get_connection() as conn:
            self.scrape_types(conn)
            self.scrape_pokemon(conn)
        logger.info("pokeapi_scrape_completed")
