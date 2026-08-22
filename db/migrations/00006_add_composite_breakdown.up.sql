-- Add component breakdown columns to gold_composite_score for debugging.
-- These store the individual contributions before the final weighted sum.

ALTER TABLE gold_composite_score
    ADD COLUMN stat_power      NUMERIC(6,3),
    ADD COLUMN type_offensive  NUMERIC(6,3),
    ADD COLUMN type_defensive  NUMERIC(6,3),
    ADD COLUMN movepool_quality NUMERIC(6,3);

COMMENT ON COLUMN gold_composite_score.stat_power IS 'BST normalized to max within format (0-1)';
COMMENT ON COLUMN gold_composite_score.type_offensive IS 'Weighted coverage: types hit SE weighted by meta usage rate';
COMMENT ON COLUMN gold_composite_score.type_defensive IS 'Weighted resistance: 1 - (types hitting SE weighted by meta usage rate)';
COMMENT ON COLUMN gold_composite_score.movepool_quality IS 'Diversity of move types and categories (0-1)';
