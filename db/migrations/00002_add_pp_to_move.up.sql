-- Add PP column to dim_move
ALTER TABLE dim_move ADD COLUMN pp SMALLINT;
ALTER TABLE dim_move ADD CONSTRAINT chk_pp CHECK (pp IS NULL OR pp BETWEEN 0 AND 99);
