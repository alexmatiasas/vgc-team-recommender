"""Generate the banned species migration for Regulation M-B.

Reads legal Pokemon from MetaVGC list, queries DB for matching species_id,
and generates SQL to ban everything NOT in the legal list.
"""

from __future__ import annotations

from typing import TypedDict, cast

from vgc_recommender.pipeline.utils.db import get_connection


class _SpeciesNameRow(TypedDict):
    species_id: int
    name: str


# Legal Pokemon names from MetaVGC Regulation M-B list (June 2026)
# Base forms (lowercase as stored in DB) + specific Mega forms
LEGAL_BASE_FORMS = [
    "abomasnow",
    "absol",
    "aegislash",
    "aerodactyl",
    "aggron",
    "alakazam",
    "alcremie",
    "altaria",
    "ampharos",
    "annihilape",
    "appletun",
    "araquanid",
    "arbok",
    "arcanine",
    "archaludon",
    "ariados",
    "armarouge",
    "aromatisse",
    "audino",
    "aurorus",
    "avalugg",
    "azumarill",
    "banette",
    "barbaracle",
    "basculegion",
    "bastiodon",
    "beartic",
    "beedrill",
    "bellibolt",
    "blastoise",
    "blaziken",
    "camerupt",
    "castform",
    "ceruledge",
    "chandelure",
    "charizard",
    "chesnaught",
    "chimecho",
    "clawitzer",
    "clefable",
    "cofagrigus",
    "conkeldurr",
    "corviknight",
    "crabominable",
    "decidueye",
    "dedenne",
    "delphox",
    "diggersby",
    "ditto",
    "dragalge",
    "dragapult",
    "dragonite",
    "drampa",
    "eelektross",
    "emboar",
    "emolga",
    "empoleon",
    "espathra",
    "espeon",
    "excadrill",
    "falinks",
    "farigiraf",
    "feraligatr",
    "flapple",
    "flareon",
    "floette",
    "florges",
    "forretress",
    "froslass",
    "furfrou",
    "gallade",
    "garbodor",
    "garchomp",
    "gardevoir",
    "garganacl",
    "gengar",
    "gholdengo",
    "glaceon",
    "glalie",
    "glimmora",
    "gliscor",
    "golurk",
    "goodra",
    "gourgeist",
    "greninja",
    "grimmsnarl",
    "gyarados",
    "hatterene",
    "hawlucha",
    "heliolisk",
    "heracross",
    "hippowdon",
    "houndoom",
    "houndstone",
    "hydrapple",
    "hydreigon",
    "incineroar",
    "infernape",
    "jolteon",
    "kangaskhan",
    "kingambit",
    "kleavor",
    "klefki",
    "kommo-o",
    "krookodile",
    "leafeon",
    "liepard",
    "lopunny",
    "lucario",
    "luxray",
    "lycanroc",
    "machamp",
    "malamar",
    "mamoswine",
    "manectric",
    "maushold",
    "mawile",
    "medicham",
    "meganium",
    "meowscarada",
    "meowstic",
    "metagross",
    "milotic",
    "mimikyu",
    "morpeko",
    "mr rime",
    "mudsdale",
    "musharna",
    "ninetales",
    "noivern",
    "oranguru",
    "orthworm",
    "overqwil",
    "palafin",
    "pangoro",
    "passimian",
    "patrat",
    "pelipper",
    "pidgeot",
    "pikachu",
    "pinsir",
    "politoed",
    "polteageist",
    "primarina",
    "pyroar",
    "quaquaval",
    "qwilfish",
    "raichu",
    "rampardos",
    "reuniclus",
    "rhyperior",
    "roserade",
    "rotom",
    "runerigus",
    "sableye",
    "salazzle",
    "samurott",
    "sandaconda",
    "sceptile",
    "scizor",
    "scolipede",
    "scovillain",
    "scrafty",
    "serperior",
    "sharpedo",
    "simipour",
    "simisage",
    "simisear",
    "sinistcha",
    "skarmory",
    "skeledirge",
    "slowbro",
    "slowking",
    "slurpuff",
    "sneasler",
    "snorlax",
    "spiritomb",
    "staraptor",
    "starmie",
    "steelix",
    "stunfisk",
    "swampert",
    "sylveon",
    "talonflame",
    "tauros",
    "tinkaton",
    "torkoal",
    "torterra",
    "toucannon",
    "toxapex",
    "toxicroak",
    "trevenant",
    "tsareena",
    "typhlosion",
    "tyranitar",
    "tyrantrum",
    "umbreon",
    "vanilluxe",
    "vaporeon",
    "venusaur",
    "victreebel",
    "vileplume",
    "vivillon",
    "volcarona",
    "weavile",
    "whimsicott",
    "wyrdeer",
    "zoroark",
]

# Legal Mega forms (as they appear in DB)
LEGAL_MEGA_FORMS = [
    "Mega Barbaracle",
    "Mega Blaziken",
    "Mega Dragalge",
    "Mega Eelektross",
    "Mega Falinks",
    "Mega Malamar",
    "Mega Mawile",
    "Mega Metagross",
    "Mega Pyroar",
    "Mega Raichu X",
    "Mega Raichu Y",
    "Mega Sceptile",
    "Mega Scolipede",
    "Mega Scrafty",
    "Mega Staraptor",
    "Mega Swampert",
]


def main() -> None:
    with get_connection() as conn, conn.cursor() as cur:
        # Get all species_ids for legal base forms
        cur.execute(
            "SELECT species_id, name FROM dim_pokemon_species WHERE name = ANY(%s)",
            (LEGAL_BASE_FORMS,),
        )
        legal_base = {
            row["name"]: row["species_id"]
            for row in cast(list[_SpeciesNameRow], cur.fetchall())
        }

        # Get all species_ids for legal mega forms
        cur.execute(
            "SELECT species_id, name FROM dim_pokemon_species WHERE name = ANY(%s)",
            (LEGAL_MEGA_FORMS,),
        )
        legal_mega = {
            row["name"]: row["species_id"]
            for row in cast(list[_SpeciesNameRow], cur.fetchall())
        }

        # Combine all legal species_ids
        legal_ids = set(legal_base.values()) | set(legal_mega.values())

        print(f"Found {len(legal_base)} base forms in DB")
        print(f"Found {len(legal_mega)} mega forms in DB")
        print(f"Total legal: {len(legal_ids)}")

        # Check which legal forms are missing from DB
        missing_base = set(LEGAL_BASE_FORMS) - set(legal_base.keys())
        missing_mega = set(LEGAL_MEGA_FORMS) - set(legal_mega.keys())
        if missing_base:
            print(f"\nMissing base forms: {sorted(missing_base)}")
        if missing_mega:
            print(f"\nMissing mega forms: {sorted(missing_mega)}")

        # Generate SQL
        legal_ids_sql = ", ".join(str(i) for i in sorted(legal_ids))
        print(f"\n-- Legal species IDs ({len(legal_ids)} total):")
        print(f"-- {legal_ids_sql}")
        print()
        print("-- To ban all non-legal species, run:")
        print("INSERT INTO dim_format_banned_species (format_id, species_id)")
        print("SELECT 1, species_id FROM dim_pokemon_species")
        print(f"WHERE species_id NOT IN ({legal_ids_sql});")


if __name__ == "__main__":
    main()
