import marimo

__generated_with = "0.24.0"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import pandas as pd

    from vgc_recommender.pipeline.utils.db import get_connection, query_df
    from vgc_recommender.pipeline.utils.type_table import (
        TYPE_USAGE_WEIGHTS,
        compute_type_offensive_v2,
        get_average_defense,
        get_species_moves,
        get_species_types,
    )

    return (
        compute_type_offensive_v2,
        get_average_defense,
        get_connection,
        get_species_moves,
        get_species_types,
        mo,
        pd,
        query_df,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # Type Offensive Score v2

    ## Why "Type Offensive"?

    The name refers to **offensive type coverage** -- how well a Pokemon's typing
    (and movepool) deals damage to the meta. It's not about raw stats (that's
    `stat_power`), nor about survivability (that's `type_defensive`). It answers:
    **"Given what types are common in the meta, how hard can I hit them?"**

    ## Why this matters

    In VGC, a Pokemon's offensive value isn't just about raw stats -- it's about
    how well its movepool hits the **current meta**. A Pokemon with strong Fire
    moves is valuable if Grass, Ice, Bug, and Steel types are common; less so if
    the meta is dominated by Water or Rock or Ground types.

    The composite score uses four dimensions: **stat_power**, **type_offensive**,
    **type_defensive**, and **movepool_quality**. This notebook focuses on
    **type_offensive** -- how effectively a species can deal damage to the meta.
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## v1: Type Coverage Score (what we had)

    v1 answered: **"How many types can I hit super-effectively?"**

    $$\text{v1} = \frac{\sum_{t=1}^{18} w_t \cdot C(\text{eff}_t)}{\sum_{t=1}^{18} w_t}$$

    Where:
    - $w_t$ = `TYPE_USAGE_WEIGHT[t]` -- how common type $t$ is in the meta
    - $C$ = category weight based on effectiveness:

    | Effectiveness | $C$ | Meaning |
    |---|---|---|
    | 4x SE | +1.0 | We hit 4x super-effective |
    | 2x SE | +0.75 | We hit super-effective |
    | 1x Neutral | 0.0 | Neutral damage |
    | 0.5x resisted | -0.25 | Not very effective |
    | 0.25x double resist | -0.5 | Double resistance |
    | 0x immune | -0.75 | Target immune to our attack |

    **The problem:** v1 treats all SE moves equally. A 40 BP Ember and a 120 BP
    Flamethrower both count as "2x SE" -- but they deal very different damage.
    v1 also ignores STAB, accuracy, and the attacker's actual Attack stat.
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## v2: Actual Damage Score (what we have now)

    v2 answers: **"How much damage can I actually deal?"**

    ### Step 1: Single move damage

    The Gen V+ Pokemon damage formula (simplified, Level=50):

    $$\text{damage} = \underbrace{\frac{\lfloor 2L/5 \rfloor + 2}{50}}_{\text{level\_factor}} \cdot \frac{BP \cdot \text{acc}}{100} \cdot \frac{A}{\overline{D}} \cdot S \cdot E$$

    Where:

    | Symbol | Meaning |
    |---|---|
    | $L$ | Level (50 for VGC, 100 for Big formats) |
    | $BP$ | Move base power |
    | $\text{acc}$ | Move accuracy (defaults to 100 if unknown) |
    | $A$ | Attacker's base Attack (physical) or Sp. Attack (special) |
    | $\overline{D}$ | Average defense of all legal species in the format |
    | $S$ | STAB: 1.5 if move type = species type, 1.0 otherwise |
    | $E$ | Effectiveness: 0.25x to 4x based on defending type combo |

    For Level 50: $\text{level\_factor} = \frac{22}{50} = 0.44$

    ### Step 2: Best move per combo

    For each defending type combo $j$ in the meta, find the move that maximizes damage:

    $$d_j = \max_{m \in \text{moves}} \text{damage}(m, \text{combo}_j)$$

    **Note**: in the logs of the calculation for $d_j$, you can observe no 'combo' mention, it was changed to 'deffensive-types' for better comprehension

    ### Step 3: Weighted average across meta

    $$\text{weighted\_sum} = \sum_{j} f_j \cdot d_j$$

    Where $f_j$ = frequency of combo $j$ in the meta (all legal species).

    ### Step 4: Normalize

    $$\text{type\_offensive} = \frac{\text{weighted\_sum}}{\max_{\text{all species}} \text{weighted\_sum}}$$

    The global maximum ensures scores are in $[0, 1]$ -- the best offensive species
    scores 1.0, others are relative to it.

    ### Omitted factors (intentionally)

    - **Random factor (85-100)**: Omitted because it affects all Pokemon equally.
      Since we normalize scores relative to each other, the random variance
      doesn't change the ranking. Including it would add noise, not signal.
    - **Move penalties** (recharge, spread, two-turn): Skipped for now.
      Will be added when Pikalytics data provides usage-weighted move selection.

    For each species, we:
    1. Load all legal moves with accuracy data
    2. For each type combo in the meta, find the **best SE move** (highest damage)
    3. Average across all combos, weighted by meta frequency
    4. Normalize against the global maximum (so scores are 0-1)
    """)
    return


@app.cell
def _(mo, query_df):
    composite_df = query_df(
        """
        SELECT g.species_id, s.name, g.composite_score,
               g.stat_power, g.type_offensive, g.type_defensive,
               g.movepool_quality
        FROM gold_composite_score g
        JOIN dim_pokemon_species s USING (species_id)
        ORDER BY g.composite_score DESC
    """
    )

    mo.md(
        f"""
        ## Dataset

        We start with **{len(composite_df)} species** that have composite scores.
        These are the Pokemon currently in the database for Regulation M-B.
        """
    )
    return (composite_df,)


@app.cell
def _(composite_df, mo):
    mo.ui.table(composite_df.head(20))
    return


@app.cell
def _(get_average_defense, get_connection, mo):
    with get_connection() as _conn:
        avg_def_phys = get_average_defense(_conn, format_id=1, physical=True)
        avg_def_spec = get_average_defense(_conn, format_id=1, physical=False)

    mo.md(
        f"""
        ## Meta Defense Statistics

        Before computing offensive scores, we need to know what we're hitting **into**.
        These are the average defense stats of all legal species in the format:

        - **Average Physical Defense:** {avg_def_phys:.1f}
        - **Average Special Defense:** {avg_def_spec:.1f}

        These values are **not hardcoded** -- they're computed from the database.
        When usage data is available, they'll be weighted by usage percentage so
        common Pokemon have more influence.

        This matters because a move's damage depends on the target's defense.
        A 100 BP Earthquake hitting into 83.7 average defense deals different damage
        than hitting into 95.2.
        """
    )
    return


@app.cell
def _(composite_df, compute_type_offensive_v2, get_connection, mo, pd):
    top_20 = composite_df.head(20)

    results = []
    with get_connection() as _conn:
        for _, _row in top_20.iterrows():
            _sid = int(_row["species_id"])
            name = _row["name"]
            score_v1 = float(_row["type_offensive"])
            score_v2 = compute_type_offensive_v2(_sid, _conn, format_id=1)
            results.append(
                {
                    "species_id": _sid,
                    "name": name,
                    "type_offensive_v1": score_v1,
                    "type_offensive_v2": score_v2,
                    "difference": score_v2 - score_v1,
                }
            )

    scores_df = pd.DataFrame(results)

    mo.md(
        """
        ## v1 vs v2: Side by Side

        For the top 20 species by composite score, we compute both v1 and v2.
        The difference shows how the new formula changes our understanding of
        offensive value.

        **Key observation:** v2 scores are **consistently lower** than v1.
        This is expected -- v1 overestimated offensive value by counting type
        coverage breadth without considering actual damage output. A species
        with 8 SE types but weak, inaccurate moves scored high in v1 but
        correctly scores lower in v2.

        **What to look for:**
        - **Large negative difference** --> v1 overestimated this species
          (good coverage but weak moves/low attack)
        - **Small difference** --> v1 and v2 agree (strong moves match coverage)
        - **The ratio** matters more than absolute values
        """
    )
    return (scores_df,)


@app.cell
def _(mo, scores_df):
    mo.ui.table(scores_df)
    return


@app.cell
def _(mo, scores_df):
    import plotly.express as _px

    _fig = _px.histogram(
        scores_df,
        x=["type_offensive_v1", "type_offensive_v2"],
        barmode="overlay",
        title="Type Offensive Score Distribution: v1 vs v2",
        labels={"value": "Score", "variable": "Version"},
    )
    _fig.update_layout(height=400)

    mo.md(
        """
        ## Score Distribution

        The histogram shows how v1 and v2 scores distribute differently.
        v2 produces **lower, more differentiated** scores because it considers
        actual damage factors (move power, accuracy, STAB, attack stats).

        **Key insight:** The separation between distributions confirms that
        v2 is capturing signal that v1 misses. If they overlapped perfectly,
        the extra complexity wouldn't be justified.
        """
    )
    mo.ui.plotly(_fig)
    return


@app.cell
def _(composite_df, mo):
    species_options = composite_df["name"].tolist()
    species_select = mo.ui.dropdown(
        options=species_options,
        value=species_options[0],
        label="Select species for detailed breakdown:",
    )

    mo.md(
        """
        ## Deep Dive: Species Breakdown

        Select a species to see exactly how its offensive score is calculated.
        The verbose output shows:
        - Species stats (Attack, Sp. Attack)
        - Average defense of the meta
        - For each defending type combo: the best SE move and its damage
        - Final score: weighted average / global maximum
        """
    )
    species_select
    return (species_select,)


@app.cell
def _(
    compute_type_offensive_v2,
    get_connection,
    get_species_moves,
    get_species_types,
    mo,
    species_select,
):
    selected_name = species_select.value

    type_names = {
        1: "Normal",
        2: "Fire",
        3: "Water",
        4: "Electric",
        5: "Grass",
        6: "Ice",
        7: "Fighting",
        8: "Poison",
        9: "Ground",
        10: "Flying",
        11: "Psychic",
        12: "Bug",
        13: "Rock",
        14: "Ghost",
        15: "Dragon",
        16: "Dark",
        17: "Steel",
        18: "Fairy",
    }

    with get_connection() as _conn:
        with _conn.cursor() as _cur:
            _cur.execute(
                "SELECT species_id FROM dim_pokemon_species WHERE name = %s",
                (selected_name,),
            )
            _row = _cur.fetchone()
            _sid = int(_row["species_id"])

        types = get_species_types(_conn, _sid)
        type_labels = [type_names.get(t, f"Type {t}") for t in types]
        moves = get_species_moves(_conn, _sid)
        score = compute_type_offensive_v2(_sid, _conn, format_id=1, verbose=True)

    mo.md(
        f"""
        ### {selected_name}

        **Types:** {"/".join(type_labels)}
        **Type Offensive v2 Score:** {score:.4f}
        **Moves with power:** {len(moves)}
        """
    )
    return moves, type_names, types


@app.cell
def _(mo, moves, pd, type_names, types):
    from vgc_recommender.pipeline.utils.type_table import get_stab_bonus

    move_data = []
    for m in moves:
        stab = get_stab_bonus(types, m["type_id"])
        effective_power = m["base_power"] * (m.get("accuracy") or 100) / 100 * stab
        move_data.append(
            {
                "name": m["name"],
                "type": type_names.get(m["type_id"], f"Type {m['type_id']}"),
                "category": m["category"],
                "base_power": m["base_power"],
                "accuracy": m.get("accuracy"),
                "stab": stab,
                "effective_power": effective_power,
            }
        )

    move_df = pd.DataFrame(move_data).sort_values("effective_power", ascending=False)

    mo.md(r"""
        **Top moves by effective power** ($BP \cdot \frac{\text{acc}}{100} \cdot S$):

        These are the moves that contribute most to the offensive score.
        STAB moves with high base power and accuracy rank highest.
        """)
    mo.ui.table(move_df.head(15))
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Reading the Verbose Logs

    When `verbose=True`, the function logs a breakdown like this:

    ```
    type_offensive_v2_breakdown species=Metagross types=Steel/Psychic atk=135 spatk=95
      avg_def_phys=83.7 avg_def_spec=83.3 moves=64 top_n=1
      defensive-types=Fire         freq=0.028 damage=145.95 moves=['earthquake']
      defensive-types=Ground       freq=0.064 damage=216.93 moves=['focus-punch']
      defensive-types=Fairy        freq=0.018 damage=282.80 moves=['steel-roller']
      ...
    type_offensive_v2_result species=Metagross weighted_sum=145.23
      global_max=350.12 score=0.4148
    ```

    **How to read each line:**

    | Field | Meaning |
    |---|---|
    | `species=Metagross` | Pokemon being evaluated |
    | `types=Steel/Psychic` | Attacker's types (for STAB calculation) |
    | `atk=135 spatk=95` | Base Attack and Sp. Attack stats |
    | `avg_def_phys=83.7` | Average physical defense of meta (dynamic) |
    | `defensive-types=Fire` | What the defender is typing (combo of 1-2 types) |
    | `freq=0.028` | How common this combo is in the meta (2.8%) |
    | `damage=145.95` | Calculated damage (before normalization) |
    | `moves=['earthquake']` | Best SE move found for this matchup |
    | `weighted_sum=145.23` | $\sum_j f_j \cdot d_j$ across all combos |
    | `global_max=350.12` | $\max_{\text{all species}} \text{weighted\_sum}$ |
    | `score=0.4148` | Final score: $\frac{\text{weighted\_sum}}{\text{global\_max}}$ (0-1 range) |

    **Why some combos are missing:** If `damage=0` for a combo (no SE moves),
    it's skipped from the log to reduce noise.
    """)
    return


@app.cell
def _(mo):
    mo.md("""
    ## Scatter: v1 vs v2

    **All species fall below the diagonal** -- this is the key insight.

    v1 measured **type coverage breadth**: "how many types can I hit SE?"
    v2 measures **actual damage output**: "how hard can I hit them?"

    A species like Metagross can hit 8 types SE (high v1), but many of those
    moves have low BP, no STAB, or 90% accuracy -- so the actual damage is
    lower than v1 suggested (lower v2).

    **The diagonal line represents parity** (v1 = v2). Points far below
    the line had the biggest overestimation in v1.

    **This validates v2** -- it's not that v2 is "worse", it's that v1 was
    too generous. v2 provides a more realistic measure of offensive threat.
    """)
    return


@app.cell
def _(mo, scores_df):
    import plotly.graph_objects as go

    from vgc_recommender.pipeline.utils.sprites import sprite_url

    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=scores_df["type_offensive_v1"],
            y=scores_df["type_offensive_v2"],
            mode="markers+text",
            text=scores_df["name"],
            textposition="top center",
            hovertemplate="<b>%{text}</b><br>v1: %{x:.3f}<br>v2: %{y:.3f}<extra></extra>",
            marker=dict(size=8, color="#636EFA"),
        )
    )

    images = []
    for _, _row in scores_df.iterrows():
        url = sprite_url(_row["name"])
        if url:
            images.append(
                dict(
                    source=url,
                    xref="x",
                    yref="y",
                    x=_row["type_offensive_v1"],
                    y=_row["type_offensive_v2"],
                    sizex=0.05,
                    sizey=0.05,
                    xanchor="center",
                    yanchor="middle",
                    opacity=0.85,
                )
            )

    fig.update_layout(
        title="v1 vs v2: Why all species score lower in v2",
        xaxis_title="v1 Score (type coverage breadth)",
        yaxis_title="v2 Score (actual damage output)",
        height=600,
        images=images,
        shapes=[
            dict(
                type="line",
                x0=0,
                y0=0,
                x1=1,
                y1=1,
                line=dict(dash="dash", color="gray", width=1),
            )
        ],
    )

    mo.ui.plotly(fig)
    return


if __name__ == "__main__":
    app.run()
