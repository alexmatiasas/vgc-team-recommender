# /// script
# requires-python = ">=3.14"
# dependencies = [
#     "marimo>=0.15.0",
#     "pandas>=2.2.0",
#     "numpy>=2.2.0",
#     "plotly>=6.0.0",
#     "scikit-learn>=1.6.0",
#     "psycopg2-binary>=2.9.9",
#     "pydantic-settings>=2.7.0",
# ]
# ///
"""VGC Gold Layer Explorer — interactive notebook for exploring composite scores,
synergy matrices, role vectors, clustering, and team building."""

import marimo

__generated_with = "0.24.0"
app = marimo.App(width="full")


@app.cell
def _():
    import marimo as mo
    import numpy as np
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
    from sklearn.decomposition import PCA
    from sklearn.metrics import silhouette_score
    from sklearn.preprocessing import MinMaxScaler

    return (
        AgglomerativeClustering,
        DBSCAN,
        KMeans,
        MinMaxScaler,
        PCA,
        go,
        mo,
        pd,
        px,
        silhouette_score,
    )


@app.cell
def _():
    from vgc_recommender.pipeline.gold.compute import (
        get_legal_species_ids,
        get_species_types,
        get_weaknesses,
    )
    from vgc_recommender.pipeline.gold.recommend import (
        analyze_team_gaps,
        recommend_candidates,
        score_candidate,
    )
    from vgc_recommender.pipeline.utils.db import get_connection
    from vgc_recommender.pipeline.utils.sprites import sprite_html, sprite_url

    return analyze_team_gaps, get_connection, recommend_candidates, sprite_html


@app.cell
def _(get_connection):
    # Load type names and species types for the type table display
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT type_id, name FROM dim_type WHERE type_id <= 18")
        type_names = {row[0]: row[1] for row in cur.fetchall()}

        cur.execute(
            "SELECT species_id, type_id FROM species_type ORDER BY species_id, slot"
        )
        species_types_map: dict[int, list[int]] = {}
        for sid, tid in cur.fetchall():
            species_types_map.setdefault(sid, []).append(tid)

    return species_types_map, type_names


@app.cell
def _(get_connection, pd):
    FORMAT_ID = 1

    def query_df(sql: str, params: tuple | None = None) -> pd.DataFrame:
        """Execute *sql* and return a DataFrame."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params or ())
            cols = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
        return pd.DataFrame(rows, columns=cols)

    return FORMAT_ID, query_df


@app.cell
def _(FORMAT_ID, mo, query_df):
    composite_df = query_df(
        """
        SELECT g.species_id, s.name, g.composite_score
        FROM gold_composite_score g
        JOIN dim_pokemon_species s USING (species_id)
        WHERE g.format_id = %s
        ORDER BY g.composite_score DESC
        """,
        (FORMAT_ID,),
    )

    n_top = mo.ui.slider(start=10, stop=50, step=5, value=30, label="Top N")
    n_top
    return composite_df, n_top


@app.cell
def _(composite_df, mo, n_top, px):
    top_n = composite_df.head(n_top.value)

    fig1 = px.bar(
        top_n,
        x="composite_score",
        y="name",
        orientation="h",
        labels={"composite_score": "Composite Score", "name": ""},
        title=f"Top {n_top.value} Pokémon by Composite Score",
    )
    fig1.update_layout(
        yaxis={"categoryorder": "total ascending"},
        height=max(400, n_top.value * 22),
        template="plotly_white",
    )

    return mo.ui.plotly(fig1)


@app.cell
def _(composite_df, mo, px):
    mo.md("#### Score Breakdown — Why does this Pokémon rank here?")
    species_names = sorted(composite_df["name"].tolist())
    return mo.ui.dropdown(
        options=species_names, label="Select Pokémon", value=species_names[0]
    )


@app.cell
def _(composite_df, mo, px, species_select):
    sel = species_select.value
    row = composite_df[composite_df["name"] == sel].iloc[0]

    score = float(row["composite_score"])
    stat = float(row["stat_power"])
    off = float(row["type_offensive"])
    defn = float(row["type_defensive"])
    pool = float(row["movepool_quality"])

    # Radar chart with 4 dimensions
    categories = ["Stat Power", "Type Offense", "Type Defense", "Movepool"]
    values = [stat, off, defn, pool]
    values_closed = values + [values[0]]
    cats_closed = categories + [categories[0]]

    fig = px.line_polar(
        r=values_closed, theta=cats_closed, fill="toself", range_r=[0, 1]
    )
    fig.update_layout(height=350, margin=dict(l=60, r=60, t=40, b=40))

    # Text breakdown
    weights_info = (
        f"**{sel}** — Composite: **{score:.3f}**\n\n"
        f"| Component | Value | Weight | Contribution |\n"
        f"|---|---|---|---|\n"
        f"| Stat Power (BST) | {stat:.3f} | 40% | {0.40 * stat:.3f} |\n"
        f"| Type Offense | {off:.3f} | 30% × 0.5 | {0.30 * 0.5 * off:.3f} |\n"
        f"| Type Defense | {defn:.3f} | 30% × 0.5 | {0.30 * 0.5 * defn:.3f} |\n"
        f"| Movepool | {pool:.3f} | 30% | {0.30 * pool:.3f} |"
    )

    return mo.vstack(
        [
            mo.ui.plotly(fig),
            mo.md(weights_info),
        ]
    )


@app.cell
def _(composite_df, get_connection, mo, species_select, species_types_map, type_names):
    sel = species_select.value
    row = composite_df[composite_df["name"] == sel].iloc[0]
    sid = int(row["species_id"])
    types = species_types_map.get(sid, [])
    type_labels = [type_names.get(t, f"Type {t}") for t in types]
    type_label_str = "/".join(type_labels)

    from vgc_recommender.pipeline.utils.type_table import (
        compute_defensive_score,
        compute_offensive_score,
        compute_type_table,
        load_effectiveness,
    )

    with get_connection() as conn:
        eff = load_effectiveness(conn)
    tt = compute_type_table(types, eff)
    def_score = compute_defensive_score(tt)
    off_score = compute_offensive_score(tt)

    MULTIPLIER_LABELS = {
        0.0: "Immune (0x)",
        0.25: "Very Low (0.25x)",
        0.5: "Not Very Effective (0.5x)",
        1.0: "Neutral (1x)",
        2.0: "Super Effective (2x)",
        4.0: "4x Weak",
    }

    def build_table(title: str, data: dict, score: float) -> mo.Html:
        rows_html = ""
        for mult in [0.0, 0.25, 0.5, 1.0, 2.0, 4.0]:
            tids = data.get(mult, [])
            if not tids:
                continue
            names = [type_names.get(t, f"Type {t}") for t in tids]
            label = MULTIPLIER_LABELS.get(mult, f"{mult}x")
            badge_color = {
                0.0: "#22c55e",
                0.25: "#86efac",
                0.5: "#bbf7d0",
                1.0: "#e5e7eb",
                2.0: "#fca5a5",
                4.0: "#ef4444",
            }.get(mult, "#e5e7eb")
            names_html = ", ".join(
                f'<span style="background:#1e293b;color:#e2e8f0;padding:1px 6px;border-radius:4px;margin:1px;font-size:0.85em">{n}</span>'
                for n in names
            )
            rows_html += (
                f'<tr><td style="padding:4px 8px;white-space:nowrap">'
                f'<span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:{badge_color};margin-right:6px;vertical-align:middle"></span>'
                f"{label}</td>"
                f'<td style="padding:4px 8px">{names_html}</td></tr>'
            )

        return mo.Html(
            f'<div style="margin-bottom:12px">'
            f'<h4 style="margin:0 0 4px 0">{title} — {type_label_str} (score: {score:.3f})</h4>'
            f'<table style="border-collapse:collapse;font-size:0.9em">{rows_html}</table>'
            f"</div>"
        )

    defensive_html = build_table("Defensive", tt["defensive"], def_score)
    offensive_html = build_table("Offensive", tt["offensive"], off_score)
    return mo.vstack([defensive_html, offensive_html])


@app.cell
def _(composite_df, mo):
    count = len(composite_df)
    mean_score = composite_df["composite_score"].mean()
    top_name = composite_df.iloc[0]["name"] if count else "N/A"
    top_score = composite_df.iloc[0]["composite_score"] if count else 0
    bot_name = composite_df.iloc[-1]["name"] if count else "N/A"
    bot_score = composite_df.iloc[-1]["composite_score"] if count else 0

    mo.md(
        f"""### Composite Score Summary

    | Metric | Value |
    |--------|-------|
    | Species count | **{count}** |
    | Mean score | **{mean_score:.3f}** |
    | Top | **{top_name}** ({top_score:.3f}) |
    | Bottom | **{bot_name}** ({bot_score:.3f}) |
    """
    )
    return


@app.cell
def _(FORMAT_ID, mo, n_top, query_df):
    n_top  # ensure dependency

    table_df = query_df(
        """
        SELECT g.species_id, s.name, g.composite_score
        FROM gold_composite_score g
        JOIN dim_pokemon_species s USING (species_id)
        WHERE g.format_id = %s
        ORDER BY g.composite_score DESC
        """,
        (FORMAT_ID,),
    )

    return mo.ui.table(table_df.head(n_top.value))


@app.cell
def _(FORMAT_ID, mo, query_df):
    synergy_df = query_df(
        """
        SELECT
            a.name AS species_a,
            b.name AS species_b,
            sy.synergy_score,
            sy.sample_size
        FROM gold_synergy_matrix sy
        JOIN dim_pokemon_species a ON a.species_id = sy.species_a_id
        JOIN dim_pokemon_species b ON b.species_id = sy.species_b_id
        WHERE sy.format_id = %s
        ORDER BY sy.synergy_score DESC
        """,
        (FORMAT_ID,),
    )

    species_names = sorted(
        set(synergy_df["species_a"].tolist() + synergy_df["species_b"].tolist())
    )

    dropdown_a = mo.ui.dropdown(options=species_names, label="Species A", value=None)
    dropdown_b = mo.ui.dropdown(options=species_names, label="Species B", value=None)

    return dropdown_a, dropdown_b, synergy_df


@app.cell
def _(dropdown_a, dropdown_b):
    dropdown_a
    dropdown_b
    return


@app.cell
def _(synergy_df):
    top20 = synergy_df.head(20).copy()
    top20.index = range(1, len(top20) + 1)

    bottom20 = synergy_df.tail(20).sort_values("synergy_score").copy()
    bottom20.index = range(1, len(bottom20) + 1)
    return bottom20, top20


@app.cell
def _(mo, top20):
    return mo.vstack(
        [
            mo.md("#### Top 20 Synergistic Pairs"),
            mo.ui.table(top20),
        ]
    )


@app.cell
def _(bottom20, mo):
    return mo.vstack(
        [
            mo.md("#### Bottom 20 (Worst) Pairs"),
            mo.ui.table(bottom20),
        ]
    )


@app.cell
def _(dropdown_a, dropdown_b, mo):
    return mo.vstack(
        [
            mo.md("#### Pair Lookup"),
            mo.ui.hstack([dropdown_a, dropdown_b], gap=2),
        ]
    )


@app.cell
def _(dropdown_a, dropdown_b, mo, synergy_df):
    lookup_result = ""
    if dropdown_a.value and dropdown_b.value:
        a, b = dropdown_a.value, dropdown_b.value
        row = synergy_df[
            ((synergy_df["species_a"] == a) & (synergy_df["species_b"] == b))
            | ((synergy_df["species_a"] == b) & (synergy_df["species_b"] == a))
        ]
        if not row.empty:
            r = row.iloc[0]
            lookup_result = (
                f"**{r['species_a']}** + **{r['species_b']}**: "
                f"synergy = **{r['synergy_score']:.3f}** "
                f"(sample_size = {int(r['sample_size'])})"
            )
        else:
            lookup_result = "No synergy data found for this pair."
    else:
        lookup_result = "Select two species to look up their synergy score."

    mo.md(lookup_result)
    return


@app.cell
def _(FORMAT_ID, pd, query_df):
    known_pairs = [
        ("Garchomp", "Dragalge"),
        ("Charizard", "Clefable"),
        ("Garchomp", "Clefable"),
        ("Tyranitar", "Excadrill"),
        ("Incineroar", "Rillaboom"),
        ("Metagross", "Garchomp"),
        ("Volcarona", "Garchomp"),
        ("Greninja", "Garchomp"),
        ("Corviknight", "Garchomp"),
        ("Garchomp", "Amoonguss"),
    ]

    def _get_synergy_for_pair(synergy_df, a, b):
        row = synergy_df[
            ((synergy_df["species_a"] == a) & (synergy_df["species_b"] == b))
            | ((synergy_df["species_a"] == b) & (synergy_df["species_b"] == a))
        ]
        if not row.empty:
            return row.iloc[0]["synergy_score"]
        return None

    synergy_full = query_df(
        """
        SELECT
            a.name AS species_a,
            b.name AS species_b,
            sy.synergy_score
        FROM gold_synergy_matrix sy
        JOIN dim_pokemon_species a ON a.species_id = sy.species_a_id
        JOIN dim_pokemon_species b ON b.species_id = sy.species_b_id
        WHERE sy.format_id = %s
        """,
        (FORMAT_ID,),
    )

    known_rows = []
    for pa, pb in known_pairs:
        s = _get_synergy_for_pair(synergy_full, pa, pb)
        known_rows.append(
            {"Pair": f"{pa} + {pb}", "Synergy Score": s if s is not None else "N/A"}
        )
    known_df = pd.DataFrame(known_rows)
    known_df.index = range(1, len(known_df) + 1)
    return (known_df,)


@app.cell
def _(known_df, mo):
    return mo.vstack(
        [
            mo.md("#### Known VGC Meta Pairs"),
            mo.ui.table(known_df),
        ]
    )


@app.cell
def _(mo, query_df):
    roles_df = query_df(
        """
        SELECT r.species_id, s.name, r.role_template, r.score
        FROM gold_role_vector r
        JOIN dim_pokemon_species s USING (species_id)
        WHERE r.role_template IN (
            'physical_attacker','special_attacker','physical_wall',
            'special_wall','mixed_tank','fast_support'
        )
        ORDER BY r.score DESC
        """,
    )

    role_names = [
        "physical_attacker",
        "special_attacker",
        "physical_wall",
        "special_wall",
        "mixed_tank",
        "fast_support",
    ]

    role_species = sorted(roles_df["name"].unique().tolist())
    species_dropdown = mo.ui.dropdown(options=role_species, label="Select Species")
    role_filter = mo.ui.dropdown(
        options=["all"] + role_names, value="all", label="Filter by Role"
    )
    return role_filter, role_names, roles_df, species_dropdown


@app.cell
def _(go, role_names, roles_df, species_dropdown):
    selected_species = species_dropdown.value
    radar_fig = None

    if selected_species:
        sp_roles = roles_df[roles_df["name"] == selected_species]
        role_scores = {r: 0.0 for r in role_names}
        for _, row in sp_roles.iterrows():
            if row["role_template"] in role_scores:
                role_scores[row["role_template"]] = float(row["score"])

        fig_roles = list(role_scores.keys()) + [list(role_scores.keys())[0]]
        fig_values = list(role_scores.values()) + [list(role_scores.values())[0]]

        radar_fig = go.Figure(
            go.Scatterpolar(
                r=fig_values,
                theta=fig_roles,
                fill="toself",
                name=selected_species,
            )
        )
        radar_fig.update_layout(
            polar=dict(radialaxis=dict(visible=True, range=[0, 1])),
            title=f"Role Profile — {selected_species}",
            template="plotly_white",
        )
    return (radar_fig,)


@app.cell
def _(mo, radar_fig, species_dropdown):
    return mo.ui.hstack(
        [species_dropdown, mo.ui.plotly(radar_fig) if radar_fig else ""]
    )


@app.cell
def _(mo, role_filter, roles_df):
    role_filter  # ensure dependency

    top10 = (
        roles_df[roles_df["role_template"] == role_filter.value].head(10).copy()
        if role_filter.value != "all"
        else roles_df.groupby("role_template").head(10).copy()
    )
    top10.index = range(1, len(top10) + 1)

    return mo.vstack(
        [
            mo.md(
                f"#### Top 10 per Role {'(all roles)' if role_filter.value == 'all' else role_filter.value}"
            ),
            mo.ui.table(top10[["name", "role_template", "score"]]),
        ]
    )


@app.cell
def _(FORMAT_ID, mo, query_df):
    cluster_df = query_df(
        """
        SELECT species_id, name, base_hp, base_atk, base_def,
               base_spatk, base_spdef, base_spe
        FROM dim_pokemon_species
        WHERE species_id NOT IN (
            SELECT species_id FROM dim_format_banned_species
            WHERE format_id = %s
        )
        """,
        (FORMAT_ID,),
    )

    algo_dropdown = mo.ui.dropdown(
        options=["K-means", "DBSCAN", "Agglomerative"],
        value="K-means",
        label="Algorithm",
    )
    k_slider = mo.ui.slider(start=2, stop=12, step=1, value=6, label="K (K-means)")
    eps_slider = mo.ui.slider(
        start=0.3, stop=1.5, step=0.05, value=0.8, label="eps (DBSCAN)"
    )
    return algo_dropdown, cluster_df, eps_slider, k_slider


@app.cell
def _(
    AgglomerativeClustering,
    DBSCAN,
    KMeans,
    MinMaxScaler,
    PCA,
    algo_dropdown,
    cluster_df,
    eps_slider,
    go,
    k_slider,
    silhouette_score,
):
    stat_cols = [
        "base_hp",
        "base_atk",
        "base_def",
        "base_spatk",
        "base_spdef",
        "base_spe",
    ]
    bst = cluster_df[stat_cols].sum(axis=1).replace(0, 1)
    pct = cluster_df[stat_cols].div(bst, axis=0)

    scaler = MinMaxScaler()
    X = scaler.fit_transform(pct.values)

    pca = PCA(n_components=2)
    X2 = pca.fit_transform(X)

    algo = algo_dropdown.value
    labels = None
    model_name = algo

    if algo == "K-means":
        model = KMeans(n_clusters=k_slider.value, n_init=10, random_state=42)
        labels = model.fit_predict(X)
        model_name = f"K-means (k={k_slider.value})"
    elif algo == "DBSCAN":
        model = DBSCAN(eps=eps_slider.value, min_samples=3)
        labels = model.fit_predict(X)
        model_name = f"DBSCAN (eps={eps_slider.value})"
    else:
        model = AgglomerativeClustering(n_clusters=k_slider.value)
        labels = model.fit_predict(X)
        model_name = f"Agglomerative (k={k_slider.value})"

    sil = silhouette_score(X, labels) if len(set(labels)) > 1 else float("nan")

    vis_df = cluster_df[["species_id", "name"]].copy()
    vis_df["x"] = X2[:, 0]
    vis_df["y"] = X2[:, 1]
    vis_df["cluster"] = labels.astype(str)

    fig_clust = go.Figure()
    for cl in sorted(vis_df["cluster"].unique()):
        sub = vis_df[vis_df["cluster"] == cl]
        fig_clust.add_trace(
            go.Scattergl(
                x=sub["x"],
                y=sub["y"],
                mode="markers",
                text=sub["name"],
                name=f"Cluster {cl}",
                marker=dict(size=7),
                hovertemplate="%{text}<extra>Cluster " + cl + "</extra>",
            )
        )
    fig_clust.update_layout(
        title=f"{model_name} — PCA projection",
        xaxis_title="PC1",
        yaxis_title="PC2",
        template="plotly_white",
    )
    return fig_clust, sil, vis_df


@app.cell
def _(algo_dropdown, eps_slider, k_slider, mo, sil, vis_df):
    controls = mo.ui.hstack([algo_dropdown, k_slider, eps_slider], gap=2)

    mo.md(
        f"### Clustering\n\n"
        f"**Species clustered:** {len(vis_df)} · "
        f"**Silhouette score:** {sil:.3f}"
    )
    return (controls,)


@app.cell
def _(controls, fig_clust, mo):
    return mo.vstack([controls, mo.ui.plotly(fig_clust)])


@app.cell
def _(FORMAT_ID, mo, query_df):
    all_species = query_df(
        """
        SELECT DISTINCT s.species_id, s.name
        FROM dim_pokemon_species s
        WHERE s.species_id NOT IN (
            SELECT species_id FROM dim_format_banned_species
            WHERE format_id = %s
        )
        ORDER BY s.name
        """,
        (FORMAT_ID,),
    )

    species_options = {
        row["name"]: row["species_id"] for _, row in all_species.iterrows()
    }

    team_select = mo.ui.multiselect(
        options=list(species_options.keys()),
        label="Team members (1–5)",
        max_selections=5,
    )

    weight_power = mo.ui.slider(start=0, stop=1, step=0.05, value=0.25, label="Power")
    weight_synergy = mo.ui.slider(
        start=0, stop=1, step=0.05, value=0.30, label="Synergy"
    )
    weight_coverage = mo.ui.slider(
        start=0, stop=1, step=0.05, value=0.25, label="Coverage"
    )
    weight_role_fit = mo.ui.slider(
        start=0, stop=1, step=0.05, value=0.20, label="Role Fit"
    )
    return (
        species_options,
        team_select,
        weight_coverage,
        weight_power,
        weight_role_fit,
        weight_synergy,
    )


@app.cell
def _(mo, sprite_html, team_select):
    selected_team = team_select.value or []
    team_cards = ""
    for name in selected_team:
        team_cards += f"<span style='display:inline-block;margin:4px;text-align:center;'>{sprite_html(name)}<br><small>{name}</small></span>"

    mo.md(
        f"### Selected Team\n\n{team_cards}"
        if selected_team
        else "### Selected Team\n\n_No species selected yet._"
    )
    return (selected_team,)


@app.cell
def _(
    FORMAT_ID,
    pd,
    recommend_candidates,
    selected_team,
    species_options,
    weight_coverage,
    weight_power,
    weight_role_fit,
    weight_synergy,
):
    rec_df = pd.DataFrame()

    if 1 <= len(selected_team) <= 5:
        team_ids = [species_options[n] for n in selected_team]

        weights = {
            "power": weight_power.value,
            "synergy": weight_synergy.value,
            "coverage": weight_coverage.value,
            "role_fit": weight_role_fit.value,
        }

        try:
            rec_df = recommend_candidates(
                format_id=FORMAT_ID,
                current_team_ids=team_ids,
                weights=weights,
                limit=10,
            )
        except Exception:
            rec_df = pd.DataFrame()
    return (rec_df,)


@app.cell
def _(mo, rec_df, selected_team):
    if rec_df.empty or not selected_team:
        mo.md(
            "### Recommendations\n\n_Add 1–5 team members above to get recommendations._"
        )
    else:
        mo.md("### Top 10 Recommendations")
        mo.ui.table(
            rec_df[
                [
                    "name",
                    "composite_score",
                    "synergy_score",
                    "coverage_improvement",
                    "role_gap_score",
                    "final_score",
                ]
            ]
        )
    return


@app.cell
def _(FORMAT_ID, analyze_team_gaps, go, rec_df):
    top_rec_name = None
    radar_fig_rec = None

    if not rec_df.empty:
        top_rec_name = rec_df.iloc[0]["name"]

        try:
            gaps = analyze_team_gaps(
                format_id=FORMAT_ID,
                current_team_ids=[],
            )
            dims = ["power", "synergy", "coverage", "role_fit"]
            vals = [
                float(rec_df.iloc[0].get("composite_score", 0)),
                float(rec_df.iloc[0].get("synergy_score", 0)),
                float(rec_df.iloc[0].get("coverage_improvement", 0)),
                float(rec_df.iloc[0].get("role_gap_score", 0)),
            ]
            vals_plot = vals + [vals[0]]
            dims_plot = dims + [dims[0]]

            radar_fig_rec = go.Figure(
                go.Scatterpolar(
                    r=vals_plot,
                    theta=dims_plot,
                    fill="toself",
                    name=top_rec_name,
                )
            )
            radar_fig_rec.update_layout(
                polar=dict(radialaxis=dict(visible=True, range=[0, 1])),
                title=f"4-Dim Profile — {top_rec_name}",
                template="plotly_white",
                height=400,
            )
        except Exception:
            radar_fig_rec = None
    return radar_fig_rec, top_rec_name


@app.cell
def _(mo, radar_fig_rec, top_rec_name):
    if radar_fig_rec:
        return mo.vstack(
            [
                mo.md(f"### Top Recommendation: **{top_rec_name}**"),
                mo.ui.plotly(radar_fig_rec),
            ]
        )
    return None


@app.cell
def _(
    mo,
    team_select,
    weight_coverage,
    weight_power,
    weight_role_fit,
    weight_synergy,
):
    mo.md("#### Weights")
    mo.ui.hstack(
        [weight_power, weight_synergy, weight_coverage, weight_role_fit], gap=3
    )

    team_select
    return


if __name__ == "__main__":
    app.run()
