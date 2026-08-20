-- Rollback: Drop all tables and types in reverse dependency order

-- Gold tables (depend on dimensions)
DROP TABLE IF EXISTS gold_role_vector;
DROP TABLE IF EXISTS gold_synergy_matrix;
DROP TABLE IF EXISTS gold_composite_score;

-- Quarantine
DROP TABLE IF EXISTS quarantine_raw;

-- Fact tables (depend on dimensions)
DROP TABLE IF EXISTS fact_teammate_pairwise;
DROP TABLE IF EXISTS fact_species_attribute_usage;
DROP TABLE IF EXISTS fact_ladder_usage;
DROP TABLE IF EXISTS fact_tournament_entry;
DROP TABLE IF EXISTS fact_team_member;

-- Dimension tables
DROP TABLE IF EXISTS dim_team;
DROP TABLE IF EXISTS dim_tournament;
DROP TABLE IF EXISTS dim_region;
DROP TABLE IF EXISTS dim_format_restricted_species;
DROP TABLE IF EXISTS dim_format_banned_species;
DROP TABLE IF EXISTS dim_format;
DROP TABLE IF EXISTS species_move;
DROP TABLE IF EXISTS species_ability;
DROP TABLE IF EXISTS species_type;
DROP TABLE IF EXISTS dim_pokemon_species;
DROP TABLE IF EXISTS dim_item;
DROP TABLE IF EXISTS dim_move;
DROP TABLE IF EXISTS dim_ability;
DROP TABLE IF EXISTS dim_type_effectiveness;
DROP TABLE IF EXISTS dim_type;

-- Enums (drop after all tables using them are gone)
DROP TYPE IF EXISTS gimmick_type;
DROP TYPE IF EXISTS data_source;
DROP TYPE IF EXISTS attribute_type;
DROP TYPE IF EXISTS ability_slot;
DROP TYPE IF EXISTS item_category;
DROP TYPE IF EXISTS move_category;
