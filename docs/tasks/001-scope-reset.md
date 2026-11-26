# 001 — Scope reset

**Status:** planned
**Depends on:** none

## Objective

Cut the repo down to the product that actually exists — PokeAPI seed → gold
compute → team recommendation — and make it runnable end to end on a fresh
database. Silver validation, the Go API, and the unused tournament/saved-team
scaffolding are deleted and recorded in `docs/roadmap.md`. Three small tables
survive because task 002 needs them: `fact_species_usage`, `dim_team`,
`fact_team_member`. No rewrite: deletion plus one squashed migration.

## Acceptance criteria

- [ ] `uv sync` then `uv run pytest` runs on the project Python (3.14), no
      `ModuleNotFoundError`.
- [ ] `just check` exists and passes: ruff lint + format, pyright, pytest.
- [ ] Fresh `docker compose up -d postgres` + `just migrate-up` gives a schema
      with a single migration and a seeded `dim_format` row 1.
- [ ] `uv run python scripts/seed_pokeapi.py` populates dimensions.
- [ ] `uv run python scripts/seed_format.py` applies legal bans.
- [ ] `uv run vgc-gold compute --format 1` writes the three `gold_*` tables.
- [ ] `uv run vgc-gold recommend --format 1 --team ...` returns candidates.
- [ ] No code references `dim_region`, `dim_tournament`, `fact_ladder_usage`,
      `fact_teammate_pairwise`, `fact_species_attribute_usage`,
      `fact_tournament_entry`, `quarantine_raw`, `gold_type_combo*`, `pandera`,
      or `api/`.
- [ ] `AGENTS.md` under 100 lines, English, links to `docs/`.

## In scope

- `pyproject.toml` — dev deps to `[dependency-groups]`, drop `pandera`, drop
  `vgc-recommender` script.
- `justfile` — add `check`, drop Go/pipeline recipes, `typecheck` → `pyright`.
- `.github/workflows/ci.yml` — drop the Go job, fix dependency install.
- `lefthook.yml` — drop `golangci-lint`.
- `src/vgc_recommender/main.py`, `__main__.py` — delete.
- `src/vgc_recommender/pipeline/schemas/` — delete (Pandera + validate).
- `src/vgc_recommender/pipeline/gold/cli.py` — drop `validate` subcommand.
- `src/vgc_recommender/pipeline/utils/type_table.py` — delete
  `compute_defensive_score_v2`, `save_type_combo`, `load_type_combo`,
  `get_meta_type_combos`, `get_effectiveness_multiplier`, unreachable block in
  `compute_type_offensive_v2`; drop the `fact_ladder_usage` branch in
  `get_average_defense`.
- `src/vgc_recommender/pipeline/gold/compute.py` — drop `region_id` writes.
- `db/migrations/` — squash `00001`–`00007` into `00001_init`.
- `scripts/generate_banned_species.py` — apply bans instead of printing SQL.
- `scripts/seed_format.py` — new: insert `dim_format` row 1.
- `docs/architecture.md`, `docs/roadmap.md`, `AGENTS.md`.

## Out of scope

- Streamlit demo (`demo/app.py`) — task 002.
- Parquet snapshot export — task 002.
- Go API, SvelteKit frontend, Dagster, Pikalytics/RK9 scrapers — roadmap.
- LightGBM ranker — roadmap (needs RK9 data).

## Steps

1. **Env + gate.** `[project.optional-dependencies].dev` →
   `[dependency-groups].dev`. Remove `pandera`. Remove
   `vgc-recommender` from `[project.scripts]`. Add `just check`
   (`lint-python` + `typecheck` + `test-python`). `typecheck` → `uv run pyright`.
   Remove `lint-go`, `test-go`, `fmt-go`, `run-api`, `run-pipeline`. Verify
   `uv sync && uv run pytest` works.
2. **CI + hooks.** Delete the `go` job from `ci.yml`; change install step to
   `uv sync`. Delete the `golangci-lint` hook from `lefthook.yml`.
3. **Dead code.** Delete `main.py`, `__main__.py`, `pipeline/schemas/`, the
   `validate` subcommand, and the unused `type_table.py` functions. Re-run
   `just check`.
4. **Migration squash.** Write `db/migrations/00001_init.{up,down}.sql` with the
   final schema: dimension tables, junctions, `dim_format`,
   `dim_format_banned_species`, `gold_composite_score`, `gold_synergy_matrix`,
   `gold_role_vector`, plus `fact_species_usage` (rank, win rate, record),
   `dim_team` (event, author, record) and `fact_team_member`. Delete
   `00001`–`00007` old files. Seed `dim_format` row 1 (Regulation M-B,
   `{mega}`) in the up migration.
5. **Gold compute.** Remove `region_id` from `compute.py` and its SQL. Adjust
   `test_gold_unit.py` / `test_gold_integration.py`.
6. **Format seed + bans.** Add `scripts/seed_format.py` (idempotent insert of
   row 1). Change `scripts/generate_banned_species.py` to insert the bans
   directly instead of printing SQL.
7. **Docs.** Reconcile `docs/architecture.md` with what was built. Write
   `docs/roadmap.md` with every pruned table and deferred feature. Rewrite
   `AGENTS.md` under 100 lines.

## Verification

```sh
uv sync
just check                                    # ruff + pyright + pytest green
docker compose up -d postgres                 # wait for healthy
just migrate-up                               # one migration applied
uv run python scripts/seed_pokeapi.py         # slow, ~1351 species
uv run python scripts/seed_format.py
uv run vgc-gold compute --format 1
uv run vgc-gold recommend --format 1 --team 25,149,...
```

Expected: gold tables non-empty; recommend returns a ranked list. Synergy
inserts should be ~C(224,2) ≈ 25k rows, not ~912k.

## Risks

- Migration squash requires `docker compose down -v` if a DB from the old
  schema exists.
- PokeAPI scrape duration and Mega-form coverage unverified; check
  `SELECT count(*) FROM dim_pokemon_species` and the banned count after seed.
