-- Fix chk_priority to allow negative values (e.g., Whirlwind -6, Counter -5)
ALTER TABLE dim_move DROP CONSTRAINT chk_priority;
ALTER TABLE dim_move ADD CONSTRAINT chk_priority CHECK (priority BETWEEN -6 AND 6);
