-- Revert chk_priority to non-negative only
ALTER TABLE dim_move DROP CONSTRAINT chk_priority;
ALTER TABLE dim_move ADD CONSTRAINT chk_priority CHECK (priority >= 0);
