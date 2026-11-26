# 002 — Streamlit demo

**Status:** planned
**Depends on:** 001

## Objective

A recorded 2–4 minute demo for a mixed/recruiter audience: an explainable
team-builder that shows *why* each candidate is ranked where it is, backed by
real Pikalytics data and evaluated against real top-cut teams. Not a live
service — the demo runs locally and is recorded.

The story a viewer should remember: **"this is a recommender I can explain and
I measured it against real teams"**, not "here is a pretty dashboard".

## Tabs

1. **Speed tiers** — effective speed distribution for the regulation. Histogram,
   p05/p25/p50/p75/p95, top 10 fastest, top 10 slowest (Trick Room builds).
   Uses only PokeAPI base stats. No Pikalytics needed.
2. **Team builder** — pick 0–5 species, adjust the 4 weight sliders, see ranked
   candidates with a radar chart and the numeric breakdown per dimension.
3. **Team report** — 6 species → net weaknesses, covered/missing roles,
   offensive coverage.
4. **Evaluation** — hide one member of a real team, recommend from the other 5,
   report Recall@K and MRR, plus the random baseline for the same K.

## Data

| Source | What | How |
| --- | --- | --- |
| PokeAPI | species, types, base stats, moves, abilities, items | already built (`scrapers/pokeapi.py`) |
| Pikalytics | top 50 by usage (rank, win rate, record) + 30–60 real teams (6 species, record, event) | one-off snapshot, committed |

Format: **`battledataregmbs3`** (Pokemon Champions VGC 2026 Reg M-B S3).

Snapshot lives at `data/pikalytics_snapshot.json`, with a `meta` block carrying
source URLs, format code, data date, and fetch date. Raw responses cached under
`data/raw/pikalytics/` so re-runs never hit the network.

Known gaps in the source, to be handled explicitly, not papered over:
`usage_pct` comes back `N/A` (use rank as the usage proxy, label it);
`Common Teammates` percentages come back `undefined` (use co-occurrence across
the captured teams instead).

## Acceptance criteria

- [ ] `just demo` opens the app with no network access.
- [ ] All four tabs render with real data.
- [ ] Every number on screen traces to a source shown in the UI footer.
- [ ] Evaluation reports Recall@K, MRR, n, and the random baseline.
- [ ] No metric is invented. Anything derived from base stats says so.
- [ ] `just check` still passes.

## In scope

- `scripts/fetch_pikalytics_snapshot.py` — one-off, polite (1 req/s), caches raw.
- `scripts/load_pikalytics_snapshot.py` — JSON → `fact_species_usage`,
  `dim_team`, `fact_team_member`.
- `src/vgc_recommender/pipeline/gold/compute.py` — composite uses rank + shrunk
  win rate; synergy uses co-occurrence with type-coverage fallback.
- `demo/app.py` — the Streamlit app.
- `pyproject.toml` — `demo` dependency group (`streamlit`, `plotly`).
- `justfile` — `demo`, `demo-data`.
- `docs/architecture.md`, `docs/roadmap.md`.

## Out of scope

- Portable `demo.duckdb` / parquet export — demo reads Postgres directly. Add
  only if the demo has to run without Docker.
- API, SvelteKit/Astro frontend — after the demo.
- LightGBM ranker — needs more data than 30–60 teams.
- Live Pikalytics scraping at runtime.

## Steps

1. **Snapshot fetcher.** Fetch the format index, then the top ~10 species pages
   for featured teams. Dedupe teams by event+author+roster. Write
   `data/pikalytics_snapshot.json`. Assert: ≥50 species, ≥30 teams, every team
   has exactly 6 members, every member name matches a species in the DB.
2. **Loader.** Idempotent upsert into the three tables. Report unmatched names.
3. **Composite score.** Replace the Phase-1 base-stat approximation with
   `rank_percentile * w1 + shrunk_winrate * w2`, where shrunk win rate is
   `(wins + k*0.5) / (wins + losses + k)` with `k = 100`. Keep the old path as
   fallback when no usage row exists.
4. **Synergy.** Co-occurrence lift across captured teams; fall back to type
   coverage when a pair has < 3 samples.
5. **Speed tiers module.** Pure function: base speed → max/neutral/min tier,
   plus the percentile query. One test with a known species (Dragapult 142 →
   213/194/132).
6. **App.** Four tabs + provenance footer. Cache queries with
   `@st.cache_data`; cache the connection with `@st.cache_resource`.
7. **Evaluation.** Hold out one member per team, run the recommender, compute
   Recall@K / MRR, print n and the `K / n_candidates` baseline.
8. **Docs.** Update architecture and roadmap. Record the demo.

## Verification

```sh
uv run python scripts/fetch_pikalytics_snapshot.py   # writes JSON, no network on rerun
uv run python scripts/load_pikalytics_snapshot.py    # loads, reports 0 unmatched
uv run vgc-gold compute --format 1
just check
just demo                                            # 4 tabs, no errors
```

Expected: evaluation prints a Recall@10 clearly above the 20% baseline on 50
candidates, with `n` and a caveat that the sample is small.

## Risks

- `n` is 30–60 teams. Recall@K is illustrative, not scientific. Say so on screen.
- Name matching between Pikalytics (`Charizard-Mega-Y`) and the PokeAPI seed
  (`charizard-mega-y`) is the most likely failure. The loader must report
  unmatched names instead of silently dropping them.
- Mega forms may be missing from the PokeAPI seed; if so, the demo loses the
  mega-heavy half of the meta. Check counts after step 1.
