"""PokeAPI scraper — fetch Pokemon data and populate dimension tables.

Fetches the full Pokedex from PokeAPI (https://pokeapi.co):
- dim_type (20 types) + dim_type_effectiveness (20x20 chart)
- dim_move (900+ moves, with type/category/power/accuracy/pp)
- dim_ability (300+ abilities, with effect_text)
- dim_item (competitive subset, ~100 items)
- dim_pokemon_species (~1000+ species)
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
from vgc_recommender.pipeline.scrapers.competitive_items import COMPETITIVE_ITEMS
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

# PokeAPI uses its own internal IDs (different from TYPE_MAP).
# This mapping is used ONLY for fetching damage_relations from /type/{id}.
# Source: https://pokeapi.co/api/v2/type (fetched once, stable).
POKEAPI_TYPE_IDS: dict[str, int] = {
    "normal": 1,
    "fighting": 2,
    "flying": 3,
    "poison": 4,
    "ground": 5,
    "rock": 6,
    "bug": 7,
    "ghost": 8,
    "steel": 9,
    "fire": 10,
    "water": 11,
    "grass": 12,
    "electric": 13,
    "psychic": 14,
    "ice": 15,
    "dragon": 16,
    "dark": 17,
    "fairy": 18,
    "stellar": 19,
}

# Damage class map: PokeAPI damage_class.name -> our category enum
DAMAGE_CLASS_MAP: dict[str, str] = {
    "physical": "physical",
    "special": "special",
    "status": "status",
}

# ═══════════════════════════════════════════════════════════════════════
# SQL constants
# ═══════════════════════════════════════════════════════════════════════

# ── Type ───────────────────────────────────────────────────────────────
SQL_INSERT_TYPE = (
    "INSERT INTO dim_type (type_id, name) "
    "VALUES (%s, %s) ON CONFLICT (type_id) DO NOTHING"
)

# ── Type effectiveness ─────────────────────────────────────────────────
SQL_INSERT_TYPE_EFFECTIVENESS = (
    "INSERT INTO dim_type_effectiveness "
    "(attacking_type_id, defending_type_id, multiplier) "
    "VALUES (%s, %s, %s) ON CONFLICT (attacking_type_id, defending_type_id) "
    "DO UPDATE SET multiplier = EXCLUDED.multiplier"
)

# ── Move ───────────────────────────────────────────────────────────────
SQL_SELECT_MOVE = "SELECT move_id FROM dim_move WHERE name = %s"
SQL_SELECT_MAX_MOVE = "SELECT COALESCE(MAX(move_id), 0) + 1 AS next_id FROM dim_move"
SQL_INSERT_MOVE = (
    "INSERT INTO dim_move "
    "(move_id, name, type_id, category, base_power, accuracy, priority, pp) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (move_id) DO UPDATE SET "
    "name = EXCLUDED.name, type_id = EXCLUDED.type_id, "
    "category = EXCLUDED.category, base_power = EXCLUDED.base_power, "
    "accuracy = EXCLUDED.accuracy, priority = EXCLUDED.priority, "
    "pp = EXCLUDED.pp"
)

# ── Ability ────────────────────────────────────────────────────────────
SQL_SELECT_ABILITY = "SELECT ability_id FROM dim_ability WHERE name = %s"
SQL_SELECT_MAX_ABILITY = (
    "SELECT COALESCE(MAX(ability_id), 0) + 1 AS next_id FROM dim_ability"
)
SQL_INSERT_ABILITY = (
    "INSERT INTO dim_ability (ability_id, name, effect_text) "
    "VALUES (%s, %s, %s) ON CONFLICT (ability_id) DO UPDATE SET "
    "name = EXCLUDED.name, effect_text = EXCLUDED.effect_text"
    " RETURNING ability_id"
)

# ── Item ───────────────────────────────────────────────────────────────
SQL_SELECT_ITEM = "SELECT item_id FROM dim_item WHERE name = %s"
SQL_SELECT_MAX_ITEM = "SELECT COALESCE(MAX(item_id), 0) + 1 AS next_id FROM dim_item"
SQL_INSERT_ITEM = (
    "INSERT INTO dim_item (item_id, name, category) "
    "VALUES (%s, %s, %s) ON CONFLICT (item_id) DO UPDATE SET "
    "name = EXCLUDED.name, category = EXCLUDED.category"
)

# ── Pokemon species ────────────────────────────────────────────────────
SQL_INSERT_SPECIES = (
    "INSERT INTO dim_pokemon_species "
    "(species_id, name, base_species_id, base_hp, base_atk, base_def, "
    "base_spatk, base_spdef, base_spe) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (species_id) DO NOTHING"
)

# ── Junction tables ────────────────────────────────────────────────────
SQL_INSERT_SPECIES_TYPE = (
    "INSERT INTO species_type (species_id, type_id, slot) "
    "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING"
)
SQL_INSERT_SPECIES_ABILITY = (
    "INSERT INTO species_ability (species_id, ability_id, slot) "
    "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING"
)
SQL_SELECT_MOVE_BY_NAME = "SELECT move_id FROM dim_move WHERE name = %s"
SQL_INSERT_SPECIES_MOVE = (
    "INSERT INTO species_move (species_id, move_id) "
    "VALUES (%s, %s) ON CONFLICT DO NOTHING"
)
SQL_DELETE_ALL_SPECIES_MOVE = "DELETE FROM species_move"

# ── Move name cache ────────────────────────────────────────────────────
SQL_SELECT_ALL_MOVES = "SELECT move_id, name FROM dim_move"


class PokeAPIScraper:
    """Scrapes the PokeAPI and writes to PostgreSQL."""

    def __init__(self) -> None:
        self.base_url = settings.pokeapi_base_url
        self.rate_limiter = RateLimiter(settings.pokeapi_rate_limit_delay)
        self.timeout = settings.pokeapi_request_timeout
        # Move name -> ID cache, populated by scrape_moves()
        self._move_name_to_id: dict[str, int] = {}
        logger.info("pokeapi_scraper_initialized base_url=%s", self.base_url)

    # ═══════════════════════════════════════════════════════════════════
    # Fetchers
    # ═══════════════════════════════════════════════════════════════════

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
    def _fetch_type_details(self, url: str) -> dict[str, object]:
        """Fetch type details including damage_relations."""
        return fetch_json(url, timeout=self.timeout)

    @retry(max_attempts=3)
    def _fetch_move_list(self) -> list[dict[str, str]]:
        """Fetch the full list of moves (name + URL)."""
        url = f"{self.base_url}/move?limit=10000"
        data = fetch_json(url, timeout=self.timeout)
        return data["results"]

    @retry(max_attempts=3)
    def _fetch_move_details(self, url: str) -> dict[str, object]:
        """Fetch detailed info for one move."""
        return fetch_json(url, timeout=self.timeout)

    @retry(max_attempts=3)
    def _fetch_ability_list(self) -> list[dict[str, str]]:
        """Fetch the full list of abilities (name + URL)."""
        url = f"{self.base_url}/ability?limit=10000"
        data = fetch_json(url, timeout=self.timeout)
        return data["results"]

    @retry(max_attempts=3)
    def _fetch_ability_details(self, url: str) -> dict[str, object]:
        """Fetch detailed info for one ability."""
        return fetch_json(url, timeout=self.timeout)

    @retry(max_attempts=3)
    def _fetch_item_details(self, url: str) -> dict[str, object]:
        """Fetch detailed info for one item."""
        return fetch_json(url, timeout=self.timeout)

    # ═══════════════════════════════════════════════════════════════════
    # Extractors
    # ═══════════════════════════════════════════════════════════════════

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

    def _extract_move_names(self, details: dict[str, object]) -> list[str]:
        """Extract move names from Pokemon API response."""
        moves_raw = details["moves"]  # type: ignore[index]
        return [m["move"]["name"] for m in moves_raw]  # type: ignore[union-attr]

    def _extract_move_details(
        self, details: dict[str, object]
    ) -> tuple[str, str, str, int | None, int | None, int, int | None]:
        """Extract move data from /move/{id} response.

        Returns:
            (name, type_name, category, base_power, accuracy, priority, pp)
        """
        name: str = details["name"]  # type: ignore[union-attr]
        type_name: str = details["type"]["name"]  # type: ignore[index, union-attr]
        damage_class_name: str = details["damage_class"]["name"]  # type: ignore[index, union-attr]
        category = DAMAGE_CLASS_MAP.get(damage_class_name, "status")  # type: ignore

        # Power is None for status moves
        power_raw = details["power"]  # type: ignore[index]
        base_power: int | None = int(power_raw) if power_raw else None  # type: ignore

        # Accuracy is None for moves that always hit
        acc_raw = details["accuracy"]  # type: ignore[index]
        accuracy: int | None = int(acc_raw) if acc_raw else None  # type: ignore

        priority: int = int(details["priority"])  # type: ignore[index]
        pp: int | None = int(details["pp"]) if details.get("pp") else None  # type: ignore[index]

        return name, type_name, category, base_power, accuracy, priority, pp  # type: ignore

    def _extract_ability_effect(self, details: dict[str, object]) -> str | None:
        """Extract English effect text from ability API response."""
        effect_entries = details.get("effect_entries", [])  # type: ignore[union-attr]
        for entry in effect_entries:  # type: ignore[union-attr]
            lang = entry.get("language", {}).get("name")  # type: ignore[union-attr]
            if lang == "en":
                return entry.get("effect", None)  # type: ignore[union-attr]
        return None

    # ═══════════════════════════════════════════════════════════════════
    # DB Inserters
    # ═══════════════════════════════════════════════════════════════════

    def _insert_type(self, conn: object, type_id: int, name: str) -> None:
        """Insert a type (upsert)."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(SQL_INSERT_TYPE, (type_id, name))  # type: ignore

    def _insert_type_effectiveness(
        self, conn: object, attacking_id: int, defending_id: int, multiplier: float
    ) -> None:
        """Insert a type effectiveness entry (upsert)."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(  # type: ignore
                SQL_INSERT_TYPE_EFFECTIVENESS,
                (attacking_id, defending_id, multiplier),
            )

    def _insert_move(  # noqa: PLR0917
        self,
        conn: object,
        move_id: int,
        name: str,
        type_id: int,
        category: str,
        base_power: int | None,
        accuracy: int | None,
        priority: int,
        pp: int | None,
    ) -> None:
        """Insert a move with all attributes (upsert)."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(  # type: ignore
                SQL_INSERT_MOVE,
                (move_id, name, type_id, category, base_power, accuracy, priority, pp),
            )

    def _insert_ability(
        self, conn: object, name: str, effect_text: str | None, api_id: int = 0
    ) -> int:
        """Insert an ability (upsert) and return its ID.

        If api_id is provided (>0), use it as the ability_id for new inserts.
        Otherwise, auto-generate from MAX(ability_id) + 1.
        """
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(SQL_SELECT_ABILITY, (name,))  # type: ignore
            row = cur.fetchone()  # type: ignore
            if row:
                existing_id: int = row["ability_id"]  # type: ignore[return-value]
                # Update effect_text even if ability exists
                cur.execute(  # type: ignore
                    "UPDATE dim_ability SET effect_text = %s "
                    "WHERE ability_id = %s AND effect_text IS NULL",
                    (effect_text, existing_id),
                )
                return existing_id  # type: ignore

            if api_id > 0:
                new_id = api_id
            else:
                cur.execute(SQL_SELECT_MAX_ABILITY)  # type: ignore
                new_id = cur.fetchone()["next_id"]  # type: ignore[union-attr]
            cur.execute(SQL_INSERT_ABILITY, (new_id, name, effect_text))  # type: ignore
            result = cur.fetchone()  # type: ignore
            return result["ability_id"] if result else new_id  # type: ignore[return-value]

    def _insert_item(
        self, conn: object, item_id: int, name: str, category: str | None
    ) -> None:
        """Insert an item (upsert)."""
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(SQL_INSERT_ITEM, (item_id, name, category))  # type: ignore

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

    def _insert_species_abilities(
        self,
        conn: object,
        species_id: int,
        abilities: list[tuple[str, bool]],
    ) -> None:
        """Insert species-ability relationships."""
        for name, is_hidden in abilities:
            # Ensure ability exists in dim_ability (with minimal data)
            self._insert_ability(conn, name, None)
            # Now look up the actual ID
            with conn.cursor() as cur:  # type: ignore[union-attr]
                cur.execute(SQL_SELECT_ABILITY, (name,))  # type: ignore
                row = cur.fetchone()  # type: ignore
                if not row:
                    continue
                ability_id: int = row["ability_id"]  # type: ignore[return-value]
            slot = "hidden" if is_hidden else "slot_1"
            with conn.cursor() as cur:  # type: ignore[union-attr]
                cur.execute(  # type: ignore
                    SQL_INSERT_SPECIES_ABILITY,
                    (species_id, ability_id, slot),
                )

    def _insert_species_moves_from_names(
        self, conn: object, species_id: int, move_names: list[str]
    ) -> None:
        """Insert species-move relationships by looking up move IDs from names."""
        for name in move_names:
            # Look up move_id from the cache (populated by scrape_moves)
            move_id = self._move_name_to_id.get(name)
            if move_id is None:
                # Fallback: query the database directly
                with conn.cursor() as cur:  # type: ignore[union-attr]
                    cur.execute(SQL_SELECT_MOVE_BY_NAME, (name,))  # type: ignore
                    row = cur.fetchone()  # type: ignore
                    if row:
                        move_id = row["move_id"]  # type: ignore[return-value]
                    else:
                        continue  # Move not found, skip
            with conn.cursor() as cur:  # type: ignore[union-attr]
                cur.execute(SQL_INSERT_SPECIES_MOVE, (species_id, move_id))  # type: ignore

    # ═══════════════════════════════════════════════════════════════════
    # Scrapers — each populates one dimension table
    # ═══════════════════════════════════════════════════════════════════

    def scrape_types(self, conn: object) -> None:
        """Scrape all Pokemon types from PokeAPI.

        Uses TYPE_MAP to assign correct IDs regardless of API response order.
        """
        logger.info("scraping_types")
        types = self._fetch_type_list()
        inserted = 0
        for t in types:
            name: str = t["name"].title()
            type_id = TYPE_MAP.get(name.lower(), 0)
            if not type_id:
                logger.warning("unknown_type name=%s", name)
                continue
            self._insert_type(conn, type_id, name)
            logger.info("type_inserted type_id=%d name=%s", type_id, name)
            inserted += 1
            self.rate_limiter.wait()
        logger.info("types_scraped count=%d", inserted)

    def scrape_type_effectiveness(self, conn: object) -> None:
        """Scrape type effectiveness from PokeAPI.

        PokeAPI uses its own internal type IDs (POKEAPI_TYPE_IDS) that differ
        from our DB IDs (TYPE_MAP). We fetch damage_relations using PokeAPI IDs,
        then map the type names back to our IDs for DB insertion.
        """
        logger.info("scraping_type_effectiveness")
        type_names = list(TYPE_MAP.keys())[:18]  # our 18 competitive types
        total_inserted = 0

        for type_name in type_names:
            pokeapi_id = POKEAPI_TYPE_IDS[type_name]
            url = f"{self.base_url}/type/{pokeapi_id}"
            try:
                details = self._fetch_type_details(url)
                relations = details["damage_relations"]  # type: ignore[index]

                # Build sets of OUR type IDs for each multiplier
                double_to = {
                    TYPE_MAP.get(d["name"].lower(), 0)  # type: ignore[index]
                    for d in relations["double_damage_to"]  # type: ignore[index]
                }
                half_to = {
                    TYPE_MAP.get(d["name"].lower(), 0)  # type: ignore[index]
                    for d in relations["half_damage_to"]  # type: ignore[index]
                }
                no_to = {
                    TYPE_MAP.get(d["name"].lower(), 0)  # type: ignore[index]
                    for d in relations["no_damage_to"]  # type: ignore[index]
                }

                attacker_id = TYPE_MAP[type_name]
                for defender_id in range(1, 19):
                    if defender_id in no_to:
                        multiplier = 0.0
                    elif defender_id in double_to:
                        multiplier = 2.0
                    elif defender_id in half_to:
                        multiplier = 0.5
                    else:
                        multiplier = 1.0
                    self._insert_type_effectiveness(
                        conn, attacker_id, defender_id, multiplier
                    )
                    total_inserted += 1

                logger.info(
                    "type_effectiveness_scraped type=%s double_to=%d "
                    "half_to=%d no_to=%d",
                    type_name,
                    len(double_to),
                    len(half_to),
                    len(no_to),
                )
                self.rate_limiter.wait()

            except Exception as e:
                logger.error(
                    "type_effectiveness_error type=%s error=%s",
                    type_name,
                    str(e),
                )
                continue

        logger.info("type_effectiveness_scraped total_entries=%d", total_inserted)

    def scrape_moves(self, conn: object) -> None:  # noqa: PLR0915
        """Scrape all moves from /move/{id} and populate dim_move.

        This replaces the broken insert that previously hardcoded category='status'.
        Also builds an internal name->ID cache for junction table inserts.

        Uses savepoints so a single failed move insert doesn't roll back
        the entire batch. On re-runs, skips moves already in DB with
        complete data (type_id IS NOT NULL).
        """
        # Build cache of already-complete moves
        existing_moves: set[int] = set()
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute("SELECT move_id FROM dim_move WHERE type_id IS NOT NULL")  # type: ignore
            existing_moves = {row["move_id"] for row in cur}  # type: ignore[union-attr]
        logger.info("scrape_moves_started existing_moves=%d", len(existing_moves))

        move_list = self._fetch_move_list()
        total = len(move_list)
        skipped = 0
        inserted = 0
        errors = 0

        for i, m in enumerate(move_list, 1):
            name: str = m["name"]
            url: str = m["url"]

            # Skip moves already in DB with complete data
            match = re.search(r"/move/(\d+)/", url)  # type: ignore
            if match:
                move_id = int(match.group(1))
                if move_id in existing_moves:
                    skipped += 1
                    continue

            try:
                details = self._fetch_move_details(url)
                (
                    move_name,
                    type_name,
                    category,
                    base_power,
                    accuracy,
                    priority,
                    pp,
                ) = self._extract_move_details(details)

                type_id = TYPE_MAP.get(type_name, 0)
                if not type_id:
                    logger.warning(
                        "move_unknown_type move=%s type=%s", move_name, type_name
                    )
                    errors += 1
                    continue

                if not match:
                    logger.warning("move_no_id move=%s url=%s", move_name, url)
                    errors += 1
                    continue
                move_id = int(match.group(1))

                with conn.cursor() as cur:  # type: ignore[union-attr]
                    cur.execute("SAVEPOINT sp_move")  # type: ignore
                try:
                    self._insert_move(
                        conn,
                        move_id,
                        move_name,
                        type_id,
                        category,
                        base_power,
                        accuracy,
                        priority,
                        pp,
                    )
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("RELEASE SAVEPOINT sp_move")  # type: ignore
                except Exception:
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("ROLLBACK TO SAVEPOINT sp_move")  # type: ignore
                    raise

                # Cache for junction table lookups later
                self._move_name_to_id[move_name] = move_id
                inserted += 1

                if i % 100 == 0:
                    logger.info("moves_progress %d/%d", i, total)

                self.rate_limiter.wait()

            except Exception as e:
                logger.error("move_error name=%s error=%s", name, str(e))
                errors += 1
                continue

        logger.info(
            "scrape_moves_completed skipped=%d inserted=%d errors=%d total=%d",
            skipped,
            inserted,
            errors,
            total,
        )

    def scrape_abilities(self, conn: object) -> None:
        """Scrape all abilities from /ability/{id} and populate dim_ability.

        On re-runs, skips abilities already in DB with effect_text populated.
        """
        # Build cache of abilities with complete data
        existing_abilities: set[int] = set()
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute(  # type: ignore
                "SELECT ability_id FROM dim_ability WHERE effect_text IS NOT NULL"
            )
            existing_abilities = {row["ability_id"] for row in cur}  # type: ignore[union-attr]
        logger.info(  # type: ignore
            "scrape_abilities_started existing_abilities=%d",
            len(existing_abilities),
        )

        ability_list = self._fetch_ability_list()
        total = len(ability_list)
        skipped = 0
        inserted = 0
        errors = 0

        for i, a in enumerate(ability_list, 1):
            name: str = a["name"]
            url: str = a["url"]

            # Skip abilities already in DB with complete data
            match = re.search(r"/ability/(\d+)/", url)  # type: ignore
            if match:
                ability_id = int(match.group(1))
                if ability_id in existing_abilities:
                    skipped += 1
                    continue

            try:
                details = self._fetch_ability_details(url)
                effect_text = self._extract_ability_effect(details)

                if not match:
                    logger.warning("ability_no_id name=%s url=%s", name, url)
                    errors += 1
                    continue
                ability_id = int(match.group(1))

                with conn.cursor() as cur:  # type: ignore[union-attr]
                    cur.execute("SAVEPOINT sp_ability")  # type: ignore
                try:
                    self._insert_ability(conn, name, effect_text, api_id=ability_id)
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("RELEASE SAVEPOINT sp_ability")  # type: ignore
                except Exception:
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("ROLLBACK TO SAVEPOINT sp_ability")  # type: ignore
                    raise

                inserted += 1

                if i % 50 == 0:
                    logger.info("abilities_progress %d/%d", i, total)

                self.rate_limiter.wait()

            except Exception as e:
                logger.error("ability_error name=%s error=%s", name, str(e))
                errors += 1
                continue

        logger.info(
            "scrape_abilities_completed skipped=%d inserted=%d errors=%d total=%d",
            skipped,
            inserted,
            errors,
            total,
        )

    def scrape_items(self, conn: object) -> None:
        """Scrape competitively relevant items from /item/{id}.

        On re-runs, skips items already in DB.
        """
        # Build cache of existing items
        existing_items: set[int] = set()
        with conn.cursor() as cur:  # type: ignore[union-attr]
            cur.execute("SELECT item_id FROM dim_item")  # type: ignore
            existing_items = {row["item_id"] for row in cur}  # type: ignore[union-attr]
        logger.info("scrape_items_started existing_items=%d", len(existing_items))

        inserted = 0
        skipped = 0
        errors = 0

        for pokeapi_name, category in COMPETITIVE_ITEMS:
            try:
                # PokeAPI item names use lowercase with hyphens
                url = f"{self.base_url}/item/{pokeapi_name}"
                details = self._fetch_item_details(url)

                item_name: str = details["name"]  # type: ignore[union-attr]
                item_id: int = details["id"]  # type: ignore[union-attr]

                # Skip if already in DB
                if item_id in existing_items:
                    skipped += 1
                    continue

                with conn.cursor() as cur:  # type: ignore[union-attr]
                    cur.execute("SAVEPOINT sp_item")  # type: ignore
                try:
                    self._insert_item(conn, item_id, item_name, category)
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("RELEASE SAVEPOINT sp_item")  # type: ignore
                except Exception:
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("ROLLBACK TO SAVEPOINT sp_item")  # type: ignore
                    raise

                inserted += 1
                self.rate_limiter.wait()

            except Exception as e:
                logger.error("item_error name=%s error=%s", pokeapi_name, str(e))
                errors += 1
                continue

        logger.info(
            "scrape_items_completed skipped=%d inserted=%d errors=%d",
            skipped,
            inserted,
            errors,
        )

    def scrape_pokemon(self, conn: object) -> None:
        """Scrape all Pokemon species from PokeAPI.

        Populates dim_pokemon_species, species_type, species_ability,
        and species_move (junction tables only — dim_move must be
        populated first by scrape_moves()).
        """
        # Load move name->ID cache from DB if not already populated
        if not self._move_name_to_id:
            logger.info("loading_move_cache_from_db")
            with conn.cursor() as cur:  # type: ignore[union-attr]
                cur.execute(SQL_SELECT_ALL_MOVES)  # type: ignore
                for row in cur:  # type: ignore[union-attr]
                    self._move_name_to_id[row["name"]] = row["move_id"]  # type: ignore[index]
            logger.info("move_cache_loaded count=%d", len(self._move_name_to_id))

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
                move_names = self._extract_move_names(details)

                with conn.cursor() as cur:  # type: ignore[union-attr]
                    cur.execute("SAVEPOINT sp_pokemon")  # type: ignore
                try:
                    self._insert_species(conn, pokemon)
                    self._insert_species_types(conn, pokemon.species_id, types)
                    self._insert_species_abilities(conn, pokemon.species_id, abilities)
                    self._insert_species_moves_from_names(
                        conn, pokemon.species_id, move_names
                    )
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("RELEASE SAVEPOINT sp_pokemon")  # type: ignore
                except Exception:
                    with conn.cursor() as cur:  # type: ignore[union-attr]
                        cur.execute("ROLLBACK TO SAVEPOINT sp_pokemon")  # type: ignore
                    raise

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
                continue

    def scrape_all(self) -> None:
        """Run the full PokeAPI scrape.

        Orchestration order:
        1. Types (dim_type)
        2. Type effectiveness (dim_type_effectiveness)
        3. Moves (dim_move) — must precede pokemon, which populates species_move
        4. Abilities (dim_ability)
        5. Items (dim_item)
        6. Pokemon species + junction tables (dim_pokemon_species, species_type,
           species_ability, species_move)

        Each phase commits independently so a failure in a later phase
        doesn't roll back earlier phases.
        """
        logger.info("pokeapi_scrape_started")
        with get_connection() as conn:
            self.scrape_types(conn)
            conn.commit()  # type: ignore[union-attr]

            self.scrape_type_effectiveness(conn)
            conn.commit()  # type: ignore[union-attr]

            self.scrape_moves(conn)
            conn.commit()  # type: ignore[union-attr]

            self.scrape_abilities(conn)
            conn.commit()  # type: ignore[union-attr]

            self.scrape_items(conn)
            conn.commit()  # type: ignore[union-attr]

            # Clear junction tables before repopulating
            logger.info("clearing_junction_tables")
            with conn.cursor() as cur:  # type: ignore[union-attr]
                cur.execute(SQL_DELETE_ALL_SPECIES_MOVE)  # type: ignore
            conn.commit()  # type: ignore[union-attr]

            self.scrape_pokemon(conn)
            conn.commit()  # type: ignore[union-attr]
        logger.info("pokeapi_scrape_completed")
