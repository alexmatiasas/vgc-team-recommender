"""CLI entry points for gold layer operations.

Usage:
    vgc-gold compute --format 1
    vgc-gold cluster --format 1 --k 6,8 --eps 0.5,0.8
    vgc-gold validate
    vgc-gold recommend --team garchomp,charizard,clefable
"""

from __future__ import annotations

import argparse
import sys
from typing import TypedDict, cast

from vgc_recommender.pipeline.config.logging import get_logger
from vgc_recommender.pipeline.config.settings import settings

logger = get_logger(__name__)


class _SpeciesIdRow(TypedDict):
    species_id: int


def _add_format_arg(parser: argparse.ArgumentParser) -> None:
    """Add --format argument to a parser."""
    parser.add_argument(
        "--format",
        type=int,
        default=settings.gold_default_format_id,
        dest="format_id",
        help=f"Format/regulation ID (default: {settings.gold_default_format_id})",
    )


def cmd_compute(args: argparse.Namespace) -> None:
    """Compute gold tables (composite score, synergy, roles)."""
    from vgc_recommender.pipeline.gold.compute import (
        compute_all_gold,
    )
    from vgc_recommender.pipeline.utils.db import get_connection

    weights = None
    if args.stat_weight is not None:
        weights = {
            "stat_power": args.stat_weight,
            "type_quality": args.type_weight,
            "movepool_quality": args.movepool_weight,
        }

    with get_connection() as conn:
        compute_all_gold(conn, args.format_id, weights)


def cmd_cluster(args: argparse.Namespace) -> None:
    """Run clustering experiments with MLflow tracking."""
    from vgc_recommender.pipeline.gold.cluster import (
        ClusteringParams,
        run_clustering_experiments,
    )
    from vgc_recommender.pipeline.utils.db import get_connection

    # Initialize DagsHub/MLflow if available
    try:
        import dagshub  # type: ignore[reportMissingImports]

        dagshub.init(  # type: ignore[reportUnknownMemberType]
            repo_owner=settings.dagshub_repo_owner,
            repo_name=settings.dagshub_repo_name,
            mlflow=True,
        )
    except ImportError:
        logger.warning("dagshub_not_installed_tracking_disabled")
    except Exception:
        logger.warning("dagshub_init_failed_tracking_disabled")

    params = ClusteringParams(
        format_id=args.format_id,
        k_values=args.k_values,
        dbscan_eps=args.eps_values,
        dbscan_min_samples=args.min_samples,
        random_state=args.random_state,
        experiment_name=args.experiment,
    )

    with get_connection() as conn:
        results = run_clustering_experiments(conn, params)

    if not results:
        print("No results (no features found)")
        return

    print("\n=== Clustering Results ===")
    for name, data in results.items():
        m = data["metrics"]
        print(
            f"{name}: silhouette={m.get('silhouette', 0):.3f} "
            f"calinski={m.get('calinski_harabasz', 0):.1f}"
        )


def cmd_validate(args: argparse.Namespace) -> None:
    """Validate gold tables against Pandera schemas."""
    from vgc_recommender.pipeline.schemas.validate import validate_dimensions
    from vgc_recommender.pipeline.utils.db import get_connection

    with get_connection() as conn:
        report = validate_dimensions(conn)

    print("\n=== Validation Report ===")
    for table, result in report.items():
        status = "PASS" if result["failed"] == 0 else "FAIL"
        print(
            f"  {table}: {status} (passed={result['passed']}, failed={result['failed']})"
        )


def cmd_recommend(args: argparse.Namespace) -> None:
    """Get team recommendations."""
    from vgc_recommender.pipeline.gold.recommend import (
        analyze_team_gaps,
        recommend_candidates,
    )
    from vgc_recommender.pipeline.utils.db import get_connection

    with get_connection() as conn:
        # Resolve team names to species_ids
        team_ids: list[int] = []
        with conn.cursor() as cur:
            for name in args.team:
                cur.execute(
                    "SELECT species_id FROM dim_pokemon_species WHERE name = %s",
                    (name,),
                )
                row = cur.fetchone()
                if row:
                    typed_row = cast(_SpeciesIdRow, row)
                    team_ids.append(typed_row["species_id"])
                    print(f"  {name} -> id={typed_row['species_id']}")
                else:
                    print(f"  WARNING: {name} not found in DB")
                    sys.exit(1)

        print(f"\nTeam: {team_ids}")

        # Analyze gaps
        gaps = analyze_team_gaps(conn, team_ids, args.format_id)
        print(
            f"\nOffensive coverage: {gaps['offensive_coverage']:.1%} ({gaps['types_hit_se']}/18)"
        )
        print(
            f"Defensive coverage: {gaps['defensive_coverage']:.1%} ({gaps['types_resisted']}/18)"
        )

        # Get recommendations
        recs = recommend_candidates(
            conn, team_ids, args.top_k, format_id=args.format_id
        )
        print(f"\nTop {args.top_k} Recommendations:")
        print("-" * 60)
        for i, rec in enumerate(recs, 1):
            print(
                f"{i:2d}. {rec['name']:<20s} "
                f"final={rec['final_score']:.3f} "
                f"(power={rec['composite_score']:.3f}, "
                f"synergy={rec['synergy_score']:.3f}, "
                f"coverage={rec['coverage_improvement']:.3f}, "
                f"role={rec['role_gap_score']:.3f})"
            )


def main() -> None:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="vgc-gold",
        description="VGC Team Recommender — Gold Layer Operations",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # compute
    p_compute = subparsers.add_parser("compute", help="Compute gold tables")
    _add_format_arg(p_compute)
    p_compute.add_argument(
        "--stat-weight",
        type=float,
        default=None,
        help=f"Stat power weight (default from settings: {settings.gold_composite_stat_weight})",
    )
    p_compute.add_argument(
        "--type-weight",
        type=float,
        default=None,
        help=f"Type quality weight (default from settings: {settings.gold_composite_type_weight})",
    )
    p_compute.add_argument(
        "--movepool-weight",
        type=float,
        default=None,
        help=f"Movepool quality weight (default from settings: {settings.gold_composite_movepool_weight})",
    )
    p_compute.set_defaults(func=cmd_compute)

    # cluster
    p_cluster = subparsers.add_parser("cluster", help="Run clustering experiments")
    _add_format_arg(p_cluster)
    p_cluster.add_argument(
        "--k",
        type=str,
        default=settings.clustering_k_values,
        help=f"K values for K-means/Agglomerative (default: {settings.clustering_k_values})",
    )
    p_cluster.add_argument(
        "--eps",
        type=str,
        default=settings.clustering_dbscan_eps,
        help=f"EPS values for DBSCAN (default: {settings.clustering_dbscan_eps})",
    )
    p_cluster.add_argument(
        "--min-samples",
        type=int,
        default=settings.clustering_dbscan_min_samples,
        help=f"Min samples for DBSCAN (default: {settings.clustering_dbscan_min_samples})",
    )
    p_cluster.add_argument(
        "--random-state",
        type=int,
        default=settings.clustering_random_state,
        help=f"Random state (default: {settings.clustering_random_state})",
    )
    p_cluster.add_argument(
        "--experiment",
        type=str,
        default=settings.mlflow_experiment_name,
        help=f"MLflow experiment name (default: {settings.mlflow_experiment_name})",
    )
    p_cluster.set_defaults(func=cmd_cluster)

    # validate
    p_validate = subparsers.add_parser("validate", help="Validate gold tables")
    p_validate.set_defaults(func=cmd_validate)

    # recommend
    p_recommend = subparsers.add_parser("recommend", help="Get team recommendations")
    _add_format_arg(p_recommend)
    p_recommend.add_argument(
        "--team",
        type=str,
        nargs="+",
        required=True,
        help="Pokemon names (e.g., --team garchomp charizard clefable)",
    )
    p_recommend.add_argument(
        "--top-k",
        type=int,
        default=10,
        help="Number of recommendations (default: 10)",
    )
    p_recommend.set_defaults(func=cmd_recommend)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    # Parse list arguments for cluster
    if args.command == "cluster":
        args.k_values = [int(x.strip()) for x in args.k.split(",")]
        args.eps_values = [float(x.strip()) for x in args.eps.split(",")]

    args.func(args)


if __name__ == "__main__":
    main()
