#!/usr/bin/env python3
"""Seed the database with PokeAPI data.

Usage:
    uv run python scripts/seed_pokeapi.py
"""

from vgc_recommender.pipeline.config.logging import get_logger
from vgc_recommender.pipeline.scrapers.pokeapi import PokeAPIScraper

logger = get_logger(__name__)


def main() -> None:
    logger.info("seed_started")
    scraper = PokeAPIScraper()
    scraper.scrape_all()
    logger.info("seed_completed")


if __name__ == "__main__":
    main()
