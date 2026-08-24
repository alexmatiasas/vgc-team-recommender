"""Unit tests for sprite URL utilities."""

from vgc_recommender.pipeline.utils.sprites import (
    name_to_slug,
    sprite_html,
    sprite_markdown,
    sprite_url,
)


class TestNameToSlug:
    """Test species name to pokemondb slug conversion."""

    def test_simple_name(self) -> None:
        assert name_to_slug("Garchomp") == "garchomp"

    def test_hyphenated_name(self) -> None:
        assert name_to_slug("Kommo-o") == "kommo-o"

    def test_period_in_name(self) -> None:
        assert name_to_slug("Mr. Rime") == "mr-rime"

    def test_female_symbol(self) -> None:
        assert name_to_slug("Nidoran♀") == "nidoran-f"

    def test_male_symbol(self) -> None:
        assert name_to_slug("Nidoran♂") == "nidoran-m"

    def test_mega_form(self) -> None:
        assert name_to_slug("Mega Charizard X") == "charizard-mega-x"

    def test_rotom_form(self) -> None:
        assert name_to_slug("Rotom-Wash") == "rotom-wash"

    def test_all_lowercase(self) -> None:
        assert name_to_slug("VENUSAUR") == "venusaur"

    def test_apostrophe(self) -> None:
        assert name_to_slug("Farfetch'd") == "farfetchd"


class TestSpriteUrl:
    """Test sprite URL construction."""

    def test_default_fallbacks_to_home(self) -> None:
        url = sprite_url("Garchomp")
        assert url == "https://img.pokemondb.net/sprites/home/normal/garchomp.png"

    def test_custom_game_no_fallback(self) -> None:
        url = sprite_url("Garchomp", game="sword-shield", fallback=False)
        assert (
            url == "https://img.pokemondb.net/sprites/sword-shield/normal/garchomp.png"
        )

    def test_custom_game_with_fallback(self) -> None:
        url = sprite_url("Garchomp", game="sword-shield")
        assert url == "https://img.pokemondb.net/sprites/home/normal/garchomp.png"

    def test_fallback_disabled_returns_game(self) -> None:
        url = sprite_url("Mega Charizard X", fallback=False)
        assert "scarlet-violet" in url

    def test_rotom_form(self) -> None:
        url = sprite_url("Rotom-Wash")
        assert url == "https://img.pokemondb.net/sprites/home/normal/rotom-wash.png"


class TestSpriteHtml:
    """Test HTML output."""

    def test_contains_img_tag(self) -> None:
        html = sprite_html("Garchomp")
        assert "<img" in html
        assert "garchomp.png" in html

    def test_contains_link(self) -> None:
        html = sprite_html("Garchomp")
        assert "pokemondb.net/pokedex/garchomp" in html

    def test_custom_size(self) -> None:
        html = sprite_html("Garchomp", size=64)
        assert 'width="64"' in html
        assert 'height="64"' in html


class TestSpriteMarkdown:
    """Test Markdown output."""

    def test_markdown_format(self) -> None:
        md = sprite_markdown("Garchomp")
        assert (
            md
            == "![Garchomp](https://img.pokemondb.net/sprites/home/normal/garchomp.png)"
        )
