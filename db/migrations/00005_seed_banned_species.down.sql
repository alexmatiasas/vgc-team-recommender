-- Revert: remove all banned species for format 1
DELETE FROM dim_format_banned_species WHERE format_id = 1;
