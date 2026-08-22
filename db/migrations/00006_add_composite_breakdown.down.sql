ALTER TABLE gold_composite_score
    DROP COLUMN IF EXISTS stat_power,
    DROP COLUMN IF EXISTS type_offensive,
    DROP COLUMN IF EXISTS type_defensive,
    DROP COLUMN IF EXISTS movepool_quality;
