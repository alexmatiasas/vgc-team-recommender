# Architecture

Design reference for the VGC Data Pipeline & Team Recommender. This is the full
blueprint; for the current state of the code see the status section, and for
agent-facing rules see [`AGENTS.md`](../AGENTS.md).

## Project context

Extension of the **VGC Analyzer** monorepo. Scrapes competitive Pokémon VGC
metagame data, processes it in an orchestrated pipeline, and exposes a composite
score, archetype exploration, and a team-building recommendation engine via API
plus a web dashboard.

Dual goal: (1) a portfolio piece demonstrating data orchestration, MLOps, and a
recommender system; (2) a tool the author actually uses to build teams.

## Status: built vs planned

**Built today** (in `src/vgc_recommender/`):

- PokeAPI seed scraper (`scrapers/pokeapi.py`) — types, moves, abilities, items,
  species, and the `species_type` / `species_ability` / `species_move` junctions.
- Gold layer (`pipeline/gold/`) — composite score, synergy matrix, role vectors,
  gap analysis, candidate scoring, clustering experiments.
- Pandera validation (`pipeline/schemas/`).
- Postgres schema versioned via `db/migrations/` (golang-migrate).
- CLI `vgc-gold` (`pipeline/gold/cli.py`).
- Exploration notebooks in `notebooks/` (marimo).

**Planned, not in the repo yet** — do not assume these exist:

- `api/` — Go + Huma read API.
- `frontend/` — SvelteKit dashboard.
- Dagster orchestration (`pipeline/dagster_project/`, schedules, sensors). Dagster
  is not a dependency in `pyproject.toml` yet.
- Pikalytics and RK9/Limitless scrapers (`scrapers/pikalytics.py`,
  `scrapers/rk9.py`). Only PokeAPI is implemented.

`justfile` and `.github/workflows/ci.yml` already reference `api/` (lint-go,
test-go). Those steps fail until the Go service exists.

## Three services (not full microservices)

Three independent services in one monorepo, each with the language that fits it.
Deliberately not full microservices — over-engineering at this size:

1. **`pipeline/`** (Python + Dagster) — ingestion, processing, features,
   training. A single deployable (Dagster requires the whole asset graph to live
   together).
2. **`api/`** (Go + Huma) — read/write layer over Postgres. Only reads what the
   pipeline computed; no heavy compute.
3. **`frontend/`** (SvelteKit) — consumes the Go API.

Database: **PostgreSQL** shared by `pipeline` (writes) and `api` (reads) — a
deliberate choice: a single writer plus a simple read pattern does not justify
splitting storage per service.

## Why Postgres (not Mongo, not DuckDB-only)

- The data is relational (dimensions/facts with FKs, constant joins).
- Needs consistent concurrent read/write (shareable saved teams) — real ACID.
- DuckDB is used **inside** the pipeline as an embedded analytical engine (gold
  layer), NOT as a multi-user persistent backend. It does not replace Postgres.
- Optional future improvement: the TimescaleDB extension over the fact tables
  (weekly snapshots fit hypertables). Not blocking v1.

## Pipeline layers (medallion architecture)

1. **Bronze** — raw scrape (JSON/HTML), immutable, tagged by source + date +
   structure hash (to detect source schema changes).
2. **Silver** — Pandera validation, type downcasting, name normalization against
   `dim_pokemon_species`. Rows that fail validation go to `quarantine_raw` and do
   not block the rest of the pipeline.
3. **Gold** — features via DuckDB/Polars: composite score, synergy matrix, role
   vectors. Written to the `gold_*` Postgres tables.
4. **ML** — archetype clustering + recommender engine, tracked in MLflow (DagsHub).
5. **Serving** — the Go API reads `gold_*` and serves.

## Orchestration — Dagster OSS (self-hosted, free)

Planned; not wired yet.

- Dagster **Core/OSS is open source and free**, self-hosted on a VPS. Dagster+
  (managed) is paid and unnecessary for a single-user project.
- **Asset** model (not loose tasks): each table/artifact is an asset with declared
  dependencies → lineage graph visible in the UI.
- **Schedule** for the Pikalytics scrape asset (predictable weekly cadence, ladder).
- **Sensor** for RK9 (event: new tournament published) — no fixed schedule, since
  tournaments do not occur on a regular cadence.
- **Asset checks** wired to Pandera — failures quarantine, they do not break the
  pipeline.
- **Partitions** by source+date (or by tournament for RK9) — enables backfills
  without re-scraping everything when a new source is added later.

## Deployment

- Pipeline + API: VPS with Docker Compose (Dagster self-hosted, free — avoid paid
  managed Dagster for a portfolio project).
- Frontend: same destination as the rest of the author's portfolio.
- Postgres: same VPS or a cheap managed service (e.g. Neon/Railway), **not
  Supabase** (avoid abstracting infrastructure the author already manages directly).

## Design principles to keep

1. Store data at the most atomic grain possible; aggregate via queries, never the
   other way around.
2. No calculation should depend on a fixed list of categories when it can be
   derived (clustering, not hand-written taxonomy).
3. Each data source has its own versioned parser; one source failing must not take
   down the whole pipeline.
4. Choose every tool deliberately and be able to justify the "why not X" (already
   applied to Dagster vs. Airflow, Postgres vs. alternatives, 3 services vs.
   microservices). This reasoning is as much a deliverable as the code.

## Observability

- **Structured logs**: `structlog` in the pipeline (Python), `slog` in the API
  (Go) — JSON, not plain text.
- **Minimum metrics**: scrape success rate, rows sent to `quarantine_raw` per run,
  API latency/error rate. Per-asset duration comes free in the Dagster UI.
- **Alerts**: a simple Discord/Slack webhook when a Dagster asset fails or a scrape
  returns 0 rows — enough at this size; a full Prometheus/Grafana setup is not
  justified for a single user.
- **Model drift**: reuse Evidently to monitor drift in the ranker's predictions.

## Local development (docker-compose)

Current `docker-compose.yml` only runs Postgres (with a named volume for real
persistence):

```yaml
services:
  postgres:
    image: postgres:16
    container_name: vgc_postgres
    environment:
      POSTGRES_USER: ${POSTGRES_USER:-vgc}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-vgc_dev_password}
      POSTGRES_DB: ${POSTGRES_DB:-vgc}
    ports:
      - "5432:5432"
    volumes:
      - vgc_pgdata:/var/lib/postgresql/data   # persists across `down` (not `down -v`)
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER:-vgc}"]
      interval: 5s
      timeout: 5s
      retries: 10

volumes:
  vgc_pgdata:
```

When the Go API and Dagster services land, they get their own compose services
(`api`, `dagster-webserver`, `dagster-daemon`) with a `DATABASE_URL` pointing at
the `postgres` service. The `vgc_pgdata` named volume is what gives real
persistence: `docker compose down` (without `-v`) keeps your tables; only
`docker compose down -v` deletes them.

## Related docs

- [`docs/data-sources.md`](data-sources.md) — sources, rate limiting, legal.
- [`docs/schema.md`](schema.md) — database schema and DDL.
- [`docs/team-builder.md`](team-builder.md) — recommendation engine, ML, API, frontend.
- [`docs/roadmap.md`](roadmap.md) — deferred / phase-2 work.
- `notes/pokevgc-data-architecture.md` — the data-modeling rationale (intrinsic vs.
  competitive vs. format data).
- ADRs (`docs/adr/`) are referenced across the design (Dagster vs. Airflow,
  Postgres vs. Supabase, 3 services vs. microservices, precomputed matrix vs.
  real-time inference, LightGBM vs. deep learning) but have not been written yet.
