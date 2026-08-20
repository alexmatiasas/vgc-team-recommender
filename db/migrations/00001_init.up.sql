-- Initial schema for VGC Team Recommender
-- Based on medallion architecture

-- ═══════════════════════════════════════════════════════════════════════
-- ENUMS (type-safe values)
-- ═══════════════════════════════════════════════════════════════════════

CREATE TYPE move_category AS ENUM ('physical', 'special', 'status');
CREATE TYPE item_category AS ENUM ('choice', 'berry', 'mega_stone', 'other');
CREATE TYPE ability_slot AS ENUM ('slot_1', 'slot_2', 'hidden');
CREATE TYPE attribute_type AS ENUM ('move', 'item', 'ability', 'tera');
CREATE TYPE data_source AS ENUM ('rk9', 'limitless', 'user_saved');
CREATE TYPE gimmick_type AS ENUM ('mega', 'zmove', 'dynamax', 'tera');

-- ═══════════════════════════════════════════════════════════════════════
-- DIMENSIONS
-- ═══════════════════════════════════════════════════════════════════════

CREATE TABLE dim_type (
    type_id     SMALLINT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE
);

CREATE TABLE dim_type_effectiveness (
    attacking_type_id SMALLINT REFERENCES dim_type(type_id),
    defending_type_id SMALLINT REFERENCES dim_type(type_id),
    multiplier        NUMERIC(3,2) NOT NULL,
    PRIMARY KEY (attacking_type_id, defending_type_id),
    CONSTRAINT chk_multiplier CHECK (multiplier IN (0, 0.5, 1, 2))
);

CREATE TABLE dim_ability (
    ability_id  SMALLINT PRIMARY KEY,
    name        TEXT NOT NULL,
    effect_text TEXT
);

CREATE TABLE dim_move (
    move_id     SMALLINT PRIMARY KEY,
    name        TEXT NOT NULL,
    type_id     SMALLINT REFERENCES dim_type(type_id),
    category    move_category NOT NULL,
    base_power  SMALLINT,
    accuracy    SMALLINT,
    priority    SMALLINT DEFAULT 0,
    CONSTRAINT chk_base_power CHECK (base_power IS NULL OR base_power BETWEEN 0 AND 255),
    CONSTRAINT chk_accuracy CHECK (accuracy IS NULL OR accuracy BETWEEN 0 AND 100),
    CONSTRAINT chk_priority CHECK (priority >= 0)
);

CREATE TABLE dim_item (
    item_id     SMALLINT PRIMARY KEY,
    name        TEXT NOT NULL,
    category    item_category
);

CREATE TABLE dim_pokemon_species (
    species_id      SMALLINT PRIMARY KEY,
    name            TEXT NOT NULL,
    base_species_id SMALLINT REFERENCES dim_pokemon_species(species_id),
    base_hp         SMALLINT NOT NULL,
    base_atk        SMALLINT NOT NULL,
    base_def        SMALLINT NOT NULL,
    base_spatk      SMALLINT NOT NULL,
    base_spdef      SMALLINT NOT NULL,
    base_spe        SMALLINT NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_base_stats CHECK (
        base_hp BETWEEN 1 AND 255 AND
        base_atk BETWEEN 1 AND 255 AND
        base_def BETWEEN 1 AND 255 AND
        base_spatk BETWEEN 1 AND 255 AND
        base_spdef BETWEEN 1 AND 255 AND
        base_spe BETWEEN 1 AND 255
    )
);

CREATE TABLE species_type (
    species_id  SMALLINT REFERENCES dim_pokemon_species(species_id),
    type_id     SMALLINT REFERENCES dim_type(type_id),
    slot        SMALLINT NOT NULL,
    PRIMARY KEY (species_id, slot),
    CONSTRAINT chk_type_slot CHECK (slot IN (1, 2))
);

CREATE TABLE species_ability (
    species_id  SMALLINT REFERENCES dim_pokemon_species(species_id),
    ability_id  SMALLINT REFERENCES dim_ability(ability_id),
    slot        ability_slot NOT NULL,
    PRIMARY KEY (species_id, slot)
);

CREATE TABLE species_move (
    species_id  SMALLINT REFERENCES dim_pokemon_species(species_id),
    move_id     SMALLINT REFERENCES dim_move(move_id),
    PRIMARY KEY (species_id, move_id)
);

CREATE TABLE dim_format (
    format_id       SERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    regulation_code TEXT NOT NULL,
    active_gimmick  gimmick_type[] NOT NULL,
    valid_from      DATE NOT NULL,
    valid_to        DATE,
    CONSTRAINT chk_format_dates CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE TABLE dim_format_banned_species (
    format_id   INT REFERENCES dim_format(format_id),
    species_id  SMALLINT REFERENCES dim_pokemon_species(species_id),
    PRIMARY KEY (format_id, species_id)
);

CREATE TABLE dim_format_restricted_species (
    format_id   INT REFERENCES dim_format(format_id),
    species_id  SMALLINT REFERENCES dim_pokemon_species(species_id),
    max_allowed SMALLINT NOT NULL,
    PRIMARY KEY (format_id, species_id),
    CONSTRAINT chk_max_allowed CHECK (max_allowed > 0)
);

CREATE TABLE dim_region (
    region_id   SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    code        TEXT NOT NULL UNIQUE
);

CREATE TABLE dim_tournament (
    tournament_id   SERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    event_date      DATE NOT NULL,
    region_id       INT REFERENCES dim_region(region_id),
    format_id       INT REFERENCES dim_format(format_id),
    tier            TEXT,
    source          data_source NOT NULL
);

CREATE TABLE dim_team (
    team_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    format_id   INT REFERENCES dim_format(format_id),
    source      data_source NOT NULL,
    label       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ═══════════════════════════════════════════════════════════════════════
-- FACTS (append-only, nunca sobreescribir)
-- ═══════════════════════════════════════════════════════════════════════

CREATE TABLE fact_team_member (
    team_id     UUID REFERENCES dim_team(team_id) ON DELETE CASCADE,
    species_id  SMALLINT REFERENCES dim_pokemon_species(species_id),
    item_id     SMALLINT REFERENCES dim_item(item_id),
    tera_type_id SMALLINT REFERENCES dim_type(type_id),
    slot        SMALLINT NOT NULL,
    PRIMARY KEY (team_id, slot),
    CONSTRAINT chk_team_slot CHECK (slot BETWEEN 1 AND 6)
);

CREATE TABLE fact_tournament_entry (
    id              SERIAL PRIMARY KEY,
    tournament_id   INT REFERENCES dim_tournament(tournament_id),
    team_id         UUID REFERENCES dim_team(team_id),
    placement       INT NOT NULL,
    CONSTRAINT chk_placement CHECK (placement > 0)
);

CREATE TABLE fact_ladder_usage (
    id              BIGSERIAL PRIMARY KEY,
    species_id      SMALLINT REFERENCES dim_pokemon_species(species_id),
    format_id       INT REFERENCES dim_format(format_id),
    snapshot_date   DATE NOT NULL,
    usage_pct       NUMERIC(5,2) NOT NULL,
    raw_count       INT,
    UNIQUE (species_id, format_id, snapshot_date),
    CONSTRAINT chk_usage_pct CHECK (usage_pct BETWEEN 0 AND 100),
    CONSTRAINT chk_raw_count CHECK (raw_count IS NULL OR raw_count > 0)
);

CREATE TABLE fact_species_attribute_usage (
    id              BIGSERIAL PRIMARY KEY,
    species_id      SMALLINT REFERENCES dim_pokemon_species(species_id),
    format_id       INT REFERENCES dim_format(format_id),
    snapshot_date   DATE NOT NULL,
    attribute_type  attribute_type NOT NULL,
    attribute_value TEXT NOT NULL,
    usage_pct       NUMERIC(5,2) NOT NULL,
    CONSTRAINT chk_attribute_usage_pct CHECK (usage_pct BETWEEN 0 AND 100)
);

CREATE TABLE fact_teammate_pairwise (
    species_id          SMALLINT REFERENCES dim_pokemon_species(species_id),
    teammate_species_id SMALLINT REFERENCES dim_pokemon_species(species_id),
    format_id           INT REFERENCES dim_format(format_id),
    snapshot_date        DATE NOT NULL,
    co_occurrence_pct    NUMERIC(5,2) NOT NULL,
    PRIMARY KEY (species_id, teammate_species_id, format_id, snapshot_date),
    CONSTRAINT chk_co_occurrence CHECK (co_occurrence_pct BETWEEN 0 AND 100),
    CONSTRAINT chk_no_self_pair CHECK (species_id != teammate_species_id)
);

-- ═══════════════════════════════════════════════════════════════════════
-- QUARANTINE (filas que fallan validacion)
-- ═══════════════════════════════════════════════════════════════════════

CREATE TABLE quarantine_raw (
    id                BIGSERIAL PRIMARY KEY,
    source            TEXT NOT NULL,
    snapshot_date     DATE NOT NULL,
    raw_payload       JSONB NOT NULL,
    validation_errors TEXT[],
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ═══════════════════════════════════════════════════════════════════════
-- GOLD (calculado por el pipeline)
-- ═══════════════════════════════════════════════════════════════════════

CREATE TABLE gold_composite_score (
    species_id        SMALLINT REFERENCES dim_pokemon_species(species_id),
    format_id         INT REFERENCES dim_format(format_id),
    region_id         INT REFERENCES dim_region(region_id),
    snapshot_date      DATE NOT NULL,
    composite_score    NUMERIC(6,3) NOT NULL,
    PRIMARY KEY (species_id, format_id, region_id, snapshot_date),
    CONSTRAINT chk_composite_score CHECK (composite_score BETWEEN 0 AND 1)
);

CREATE TABLE gold_synergy_matrix (
    species_a_id      SMALLINT REFERENCES dim_pokemon_species(species_id),
    species_b_id      SMALLINT REFERENCES dim_pokemon_species(species_id),
    format_id         INT REFERENCES dim_format(format_id),
    synergy_score     NUMERIC(6,3) NOT NULL,
    sample_size       INT,
    PRIMARY KEY (species_a_id, species_b_id, format_id),
    CONSTRAINT chk_synergy_score CHECK (synergy_score BETWEEN -1 AND 1),
    CONSTRAINT chk_sample_size CHECK (sample_size IS NULL OR sample_size > 0),
    CONSTRAINT chk_no_self_synergy CHECK (species_a_id != species_b_id)
);

CREATE TABLE gold_role_vector (
    species_id        SMALLINT REFERENCES dim_pokemon_species(species_id),
    role_template      TEXT NOT NULL,
    score              NUMERIC(5,2) NOT NULL,
    PRIMARY KEY (species_id, role_template),
    CONSTRAINT chk_role_score CHECK (score BETWEEN 0 AND 100)
);

-- ═══════════════════════════════════════════════════════════════════════
-- INDEXES (core lookups)
-- ═══════════════════════════════════════════════════════════════════════

-- Format lookups
CREATE INDEX idx_dim_tournament_format ON dim_tournament(format_id);
CREATE INDEX idx_dim_tournament_date ON dim_tournament(event_date);
CREATE INDEX idx_dim_team_format ON dim_team(format_id);

-- Species lookups
CREATE INDEX idx_species_type_species ON species_type(species_id);
CREATE INDEX idx_species_type_type ON species_type(type_id);
CREATE INDEX idx_species_ability_species ON species_ability(species_id);
CREATE INDEX idx_species_move_species ON species_move(species_id);
CREATE INDEX idx_species_move_move ON species_move(move_id);

-- Fact table lookups
CREATE INDEX idx_fact_team_member_species ON fact_team_member(species_id);
CREATE INDEX idx_fact_team_member_item ON fact_team_member(item_id);
CREATE INDEX idx_fact_tournament_entry_tournament ON fact_tournament_entry(tournament_id);
CREATE INDEX idx_fact_tournament_entry_team ON fact_tournament_entry(team_id);

-- Usage queries (species + format + date pattern)
CREATE INDEX idx_fact_ladder_usage_species_format ON fact_ladder_usage(species_id, format_id);
CREATE INDEX idx_fact_ladder_usage_date ON fact_ladder_usage(snapshot_date);
CREATE INDEX idx_fact_attribute_usage_species_format ON fact_species_attribute_usage(species_id, format_id);
CREATE INDEX idx_fact_teammate_species ON fact_teammate_pairwise(species_id);
CREATE INDEX idx_fact_teammate_teammate ON fact_teammate_pairwise(teammate_species_id);

-- Gold table lookups
CREATE INDEX idx_gold_composite_format ON gold_composite_score(format_id);
CREATE INDEX idx_gold_composite_species ON gold_composite_score(species_id);
CREATE INDEX idx_gold_synergy_format ON gold_synergy_matrix(format_id);
CREATE INDEX idx_gold_role_species ON gold_role_vector(species_id);

-- Quarantine lookups
CREATE INDEX idx_quarantine_source ON quarantine_raw(source);
CREATE INDEX idx_quarantine_date ON quarantine_raw(snapshot_date);
