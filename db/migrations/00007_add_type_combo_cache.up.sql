-- Pre-computed type interaction tables for all 221 type combos.
-- One row per combo, one row per interaction per direction/multiplier.
-- Populated by gold.compute_type_tables(), queried by gold score functions.

CREATE TABLE gold_type_combo (
    type_combo_id   SERIAL PRIMARY KEY,
    type_1_id       SMALLINT NOT NULL REFERENCES dim_type(type_id),
    type_2_id       SMALLINT REFERENCES dim_type(type_id),  -- NULL for single-type
    UNIQUE(type_1_id, type_2_id)
);

CREATE TABLE gold_type_combo_detail (
    detail_id       SERIAL PRIMARY KEY,
    type_combo_id   INT NOT NULL REFERENCES gold_type_combo(type_combo_id) ON DELETE CASCADE,
    direction       TEXT NOT NULL CHECK (direction IN ('defensive', 'offensive')),
    multiplier      NUMERIC(3,2) NOT NULL,  -- combined effectiveness multiplier
    type_id         SMALLINT NOT NULL REFERENCES dim_type(type_id),
    UNIQUE(type_combo_id, direction, multiplier, type_id)
);

CREATE INDEX idx_type_combo_detail_combo ON gold_type_combo_detail(type_combo_id);
CREATE INDEX idx_type_combo_detail_dir ON gold_type_combo_detail(direction, multiplier);
