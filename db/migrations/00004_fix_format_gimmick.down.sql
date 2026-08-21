-- Revert active_gimmick from mega to tera
UPDATE dim_format SET active_gimmick = '{tera}' WHERE format_id = 1;
