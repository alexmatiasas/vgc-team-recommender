-- Fix active_gimmick from tera to mega (current format uses Mega Evolution)
UPDATE dim_format SET active_gimmick = '{mega}' WHERE format_id = 1;
