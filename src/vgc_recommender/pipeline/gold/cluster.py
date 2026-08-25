"""Role clustering using K-means/DBSCAN with MLflow tracking.

Discovers natural role groupings from normalized stat distributions.
Experiments are tracked in MLflow for reproducibility.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict, cast

import mlflow
import psycopg2
from sklearn.cluster import (  # type: ignore[reportUnknownMemberType]
    DBSCAN,
    AgglomerativeClustering,
    KMeans,
)
from sklearn.metrics import (  # type: ignore[reportUnknownMemberType]
    calinski_harabasz_score,  # type: ignore
    silhouette_score,  # type: ignore
)
from sklearn.preprocessing import (  # type: ignore[reportMissingTypeStubs]
    StandardScaler,  # type: ignore[reportUnknownMemberType]
)

from vgc_recommender.pipeline.config.logging import get_logger
from vgc_recommender.pipeline.gold.compute import get_legal_species_ids

logger = get_logger(__name__)


# ═══════════════════════════════════════════════════════════════════════
# Configuration
# ═══════════════════════════════════════════════════════════════════════


@dataclass
class ClusteringParams:
    """Parameters for clustering experiments."""

    format_id: int
    k_values: list[int] = field(default_factory=lambda: [6, 8])
    dbscan_eps: list[float] = field(default_factory=lambda: [0.5, 0.8, 1.0])
    dbscan_min_samples: int = 3
    random_state: int = 42
    experiment_name: str = "role_clustering"


# ═══════════════════════════════════════════════════════════════════════
# Row types
# ═══════════════════════════════════════════════════════════════════════


class _StatRow(TypedDict):
    species_id: int
    base_hp: int
    base_atk: int
    base_def: int
    base_spatk: int
    base_spdef: int
    base_spe: int


# ═══════════════════════════════════════════════════════════════════════
# Feature engineering
# ═══════════════════════════════════════════════════════════════════════


def _build_feature_matrix(
    conn: psycopg2.extensions.connection,
    format_id: int,
) -> tuple[list[int], list[list[float]]]:
    """Build normalized stat distribution matrix for legal species.

    Returns: (species_ids, feature_matrix)
    Each row is [hp%, atk%, def%, spatk%, spdef%, spe%] of BST.
    """
    legal_ids = get_legal_species_ids(conn, format_id)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT species_id, base_hp, base_atk, base_def, "
            "base_spatk, base_spdef, base_spe "
            "FROM dim_pokemon_species "
            "WHERE species_id = ANY(%s)",
            (list(legal_ids),),
        )
        raw_rows = cur.fetchall()

    rows = cast(list[_StatRow], raw_rows)
    species_ids: list[int] = []
    features: list[list[float]] = []

    for r in rows:
        bst = (
            r["base_hp"]
            + r["base_atk"]
            + r["base_def"]
            + r["base_spatk"]
            + r["base_spdef"]
            + r["base_spe"]
        )
        if bst == 0:
            continue
        species_ids.append(r["species_id"])
        features.append(
            [
                r["base_hp"] / bst,
                r["base_atk"] / bst,
                r["base_def"] / bst,
                r["base_spatk"] / bst,
                r["base_spdef"] / bst,
                r["base_spe"] / bst,
            ]
        )

    return species_ids, features


# ═══════════════════════════════════════════════════════════════════════
# Clustering algorithms
# ═══════════════════════════════════════════════════════════════════════


def _run_kmeans(
    X: Any, k: int, run_name: str, random_state: int
) -> tuple[Any, dict[str, float]]:
    """Run K-means and log to MLflow."""
    with mlflow.start_run(run_name=run_name, nested=True):
        model = KMeans(n_clusters=k, random_state=random_state, n_init=10)  # type: ignore[reportArgumentType]
        labels = model.fit_predict(X)  # type: ignore[reportUnknownVariableType]

        metrics: dict[str, float] = {}
        if len(set(labels)) > 1:  # type: ignore[reportUnknownArgumentType]
            metrics["silhouette"] = float(silhouette_score(X, labels))  # type: ignore[reportUnknownArgumentType]
            metrics["calinski_harabasz"] = float(calinski_harabasz_score(X, labels))  # type: ignore[reportUnknownArgumentType]
        else:
            metrics["silhouette"] = 0.0
            metrics["calinski_harabasz"] = 0.0

        mlflow.log_param("algorithm", "kmeans")
        mlflow.log_param("k", k)
        mlflow.log_param("n_features", X.shape[1])
        mlflow.log_param("n_samples", X.shape[0])
        for name, val in metrics.items():
            mlflow.log_metric(name, val)  # type: ignore[reportUnknownArgumentType]

        logger.info(
            "kmeans_k=%d silhouette=%.3f calinski=%.1f",
            k,
            metrics["silhouette"],
            metrics["calinski_harabasz"],
        )
        return cast(Any, labels), metrics
    raise RuntimeError("MLflow run failed")


def _run_dbscan(
    X: Any, eps: float, min_samples: int, run_name: str
) -> tuple[Any, dict[str, float]]:
    """Run DBSCAN and log to MLflow."""
    with mlflow.start_run(run_name=run_name, nested=True):
        model = DBSCAN(eps=eps, min_samples=min_samples)
        labels = model.fit_predict(X)  # type: ignore[reportUnknownVariableType]

        n_clusters = len(set(labels)) - (1 if -1 in labels else 0)  # type: ignore[reportUnknownArgumentType]
        metrics: dict[str, float] = {"n_clusters": float(n_clusters)}

        if n_clusters > 1:
            non_noise = labels != -1
            if non_noise.sum() > 1:
                metrics["silhouette"] = float(
                    silhouette_score(X[non_noise], labels[non_noise])  # type: ignore[reportUnknownArgumentType]
                )
                metrics["calinski_harabasz"] = float(
                    calinski_harabasz_score(X[non_noise], labels[non_noise])  # type: ignore[reportUnknownArgumentType]
                )
        else:
            metrics["silhouette"] = 0.0
            metrics["calinski_harabasz"] = 0.0

        mlflow.log_param("algorithm", "dbscan")
        mlflow.log_param("eps", eps)
        mlflow.log_param("min_samples", min_samples)
        mlflow.log_param("n_clusters", n_clusters)
        for name, val in metrics.items():
            mlflow.log_metric(name, val)  # type: ignore[reportUnknownArgumentType]

        logger.info(
            "dbscan eps=%.2f min_samples=%d clusters=%d silhouette=%.3f",
            eps,
            min_samples,
            n_clusters,
            metrics["silhouette"],
        )
        return labels, metrics
    raise RuntimeError("MLflow run failed")


def _run_agglomerative(
    X: Any, n_clusters: int, run_name: str
) -> tuple[Any, dict[str, float]]:
    """Run Agglomerative Clustering and log to MLflow."""
    with mlflow.start_run(run_name=run_name, nested=True):
        model = AgglomerativeClustering(n_clusters=n_clusters)
        labels = model.fit_predict(X)  # type: ignore[reportUnknownVariableType]

        metrics: dict[str, float] = {}
        if len(set(labels)) > 1:  # type: ignore[reportUnknownArgumentType]
            metrics["silhouette"] = float(silhouette_score(X, labels))  # type: ignore[reportUnknownArgumentType]
            metrics["calinski_harabasz"] = float(calinski_harabasz_score(X, labels))  # type: ignore[reportUnknownArgumentType]
        else:
            metrics["silhouette"] = 0.0
            metrics["calinski_harabasz"] = 0.0

        mlflow.log_param("algorithm", "agglomerative")
        mlflow.log_param("n_clusters", n_clusters)
        for name, val in metrics.items():
            mlflow.log_metric(name, val)  # type: ignore[reportUnknownArgumentType]

        logger.info(
            "agglomerative k=%d silhouette=%.3f calinski=%.1f",
            n_clusters,
            metrics["silhouette"],
            metrics["calinski_harabasz"],
        )
        return cast(Any, labels), metrics
    raise RuntimeError("MLflow run failed")


# ═══════════════════════════════════════════════════════════════════════
# Main experiment runner
# ═══════════════════════════════════════════════════════════════════════


def run_clustering_experiments(
    conn: psycopg2.extensions.connection,
    params: ClusteringParams,
) -> dict[str, Any]:
    """Run all clustering experiments and return results.

    Compares K-means, DBSCAN, and Agglomerative with given parameters.
    Logs everything to MLflow.
    """
    logger.info("clustering_experiments_started format_id=%d", params.format_id)

    species_ids, features = _build_feature_matrix(conn, params.format_id)
    if not features:
        logger.warning("clustering_no_features")
        return {}

    import numpy as np

    X = np.array(features)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)  # type: ignore[reportUnknownVariableType]

    mlflow.set_experiment(params.experiment_name)  # type: ignore[reportUnknownMemberType]
    results: dict[str, Any] = {}

    with mlflow.start_run(run_name="all_experiments", nested=True):
        mlflow.log_param("n_species", len(species_ids))
        mlflow.log_param("n_features", X.shape[1])

        # K-means experiments
        for k in params.k_values:
            labels, metrics = _run_kmeans(
                X_scaled, k, f"kmeans_k{k}", params.random_state
            )
            results[f"kmeans_k{k}"] = {"labels": labels, "metrics": metrics}

        # DBSCAN experiments
        for eps in params.dbscan_eps:
            labels, metrics = _run_dbscan(
                X_scaled, eps, params.dbscan_min_samples, f"dbscan_eps{eps}"
            )
            results[f"dbscan_eps{eps}"] = {"labels": labels, "metrics": metrics}

        # Agglomerative experiments
        for k in params.k_values:
            labels, metrics = _run_agglomerative(X_scaled, k, f"agglo_k{k}")
            results[f"agglo_k{k}"] = {"labels": labels, "metrics": metrics}

        # Find best experiment by silhouette
        best_name = max(
            results.keys(),
            key=lambda name: results[name]["metrics"].get("silhouette", 0),
        )
        mlflow.log_param("best_experiment", best_name)
        logger.info("best_experiment=%s", best_name)

    logger.info("clustering_experiments_completed")
    return results
