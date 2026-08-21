"""Sprite URL utilities for Pokémon species.

Fetches sprite images on-the-fly from pokemondb.net.
No DB changes needed — URLs are constructed from species names.
"""

from __future__ import annotations

_BASE_URL = "https://img.pokemondb.net/sprites"
_FALLBACK_GAME = "home"


def name_to_slug(name: str) -> str:
    """Convert a Pokémon species name to a pokemondb sprite filename slug.

    Rules:
    - Lowercase everything
    - Remove periods (Mr. Rime → mr-rime)
    - Replace ♀ with -f, ♂ with -m
    - Replace spaces with hyphens
    - Remove apostrophes
    - Keep existing hyphens (Kommo-o → kommo-o)
    - Mega forms: reorder "Mega Charizard X" → "charizard-mega-x"

    Examples:
        >>> name_to_slug("Garchomp")
        'garchomp'
        >>> name_to_slug("Mr. Rime")
        'mr-rime'
        >>> name_to_slug("Kommo-o")
        'kommo-o'
        >>> name_to_slug("Nidoran♀")
        'nidoran-f'
        >>> name_to_slug("Mega Charizard X")
        'charizard-mega-x'
    """
    slug = name.lower()
    slug = slug.replace(".", "")
    slug = slug.replace("♀", "-f")
    slug = slug.replace("♂", "-m")
    slug = slug.replace("'", "")
    slug = slug.replace(" ", "-")

    # Mega forms: "Mega Charizard X" → "charizard-mega-x"
    # pokemondb pattern: {base}-mega-{suffix}
    if slug.startswith("mega-"):
        parts = slug.split("-")  # ["mega", "charizard", "x"]
        if len(parts) >= 2:
            base = parts[1]
            suffix = "-".join(parts[2:])  # "x" or "" for standard mega
            slug = f"{base}-mega-{suffix}".rstrip("-")

    return slug


def sprite_url(
    name: str,
    game: str = "scarlet-violet",
    *,
    fallback: bool = True,
) -> str:
    """Return the sprite URL for a Pokémon species.

    Args:
        name: Species name (e.g. "Garchomp", "Mr. Rime", "Mega Charizard X")
        game: Game directory slug (default: "scarlet-violet")
        fallback: If True, fall back to "home" when primary game has no sprite

    Returns:
        Full URL to the sprite PNG

    Examples:
        >>> sprite_url("Garchomp")
        'https://img.pokemondb.net/sprites/scarlet-violet/normal/garchomp.png'
        >>> sprite_url("Mr. Rime")
        'https://img.pokemondb.net/sprites/home/normal/mr-rime.png'
    """
    slug = name_to_slug(name)
    url = f"{_BASE_URL}/{game}/normal/{slug}.png"

    if fallback and game != _FALLBACK_GAME:
        # Check if primary URL would 404 (heuristic: Mega/Gmax forms not in SV)
        _SV_MISSING = ("mega", "gigantamax", "mr-rime", "nidoran-f", "nidoran-m")
        if any(m in slug for m in _SV_MISSING):
            url = f"{_BASE_URL}/{_FALLBACK_GAME}/normal/{slug}.png"

    return url


def sprite_html(name: str, *, size: int = 48) -> str:
    """Return an HTML img tag for the species sprite.

    Args:
        name: Species name
        size: Image width/height in pixels

    Returns:
        HTML string with <img> tag
    """
    url = sprite_url(name)
    slug = name_to_slug(name)
    return (
        f'<a href="https://pokemondb.net/pokedex/{slug}">'
        f'<img src="{url}" alt="{name}" width="{size}" height="{size}">'
        f"</a>"
    )


def sprite_markdown(name: str) -> str:
    """Return a Markdown image link for the species sprite.

    Args:
        name: Species name

    Returns:
        Markdown string: ![name](url)
    """
    url = sprite_url(name)
    return f"![{name}]({url})"
