"""Tests for Pydantic Settings configuration."""


class TestSettings:
    """Tests for root Settings."""

    def test_default_values(self) -> None:
        from vgc_recommender.pipeline.config.settings import Settings

        s = Settings()
        assert s.postgres_user == "vgc"
        assert s.postgres_host == "localhost"
        assert s.postgres_port == 5432

    def test_database_url_property(self) -> None:
        from vgc_recommender.pipeline.config.settings import Settings

        s = Settings()
        expected = "postgresql://vgc:vgc_dev_password@localhost:5432/vgc"
        assert s.database_url == expected

    def test_pokeapi_defaults(self) -> None:
        from vgc_recommender.pipeline.config.settings import Settings

        s = Settings()
        assert s.pokeapi_base_url == "https://pokeapi.co/api/v2"
        assert s.pokeapi_rate_limit_delay == 0.5
        assert s.pokeapi_request_timeout == 30

    def test_settings_singleton(self) -> None:
        from vgc_recommender.pipeline.config.settings import settings

        assert settings.postgres_user is not None
        assert settings.database_url is not None
