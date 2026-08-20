"""Run gold layer computations — populates gold_* tables."""

from __future__ import annotations

from vgc_recommender.pipeline.gold.compute import compute_all_gold
from vgc_recommender.pipeline.utils.db import get_connection


def main() -> None:
    with get_connection() as conn:
        compute_all_gold(conn)


if __name__ == "__main__":
    main()
