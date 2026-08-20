-- Remove PP column from dim_move
ALTER TABLE dim_move DROP CONSTRAINT IF EXISTS chk_pp;
ALTER TABLE dim_move DROP COLUMN IF EXISTS pp;
