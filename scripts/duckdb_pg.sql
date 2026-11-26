LOAD postgres;
ATTACH '' AS pg (TYPE postgres, READ_ONLY);
-- No CONNECT/USE here: `duckdb -ui` runs CALL start_ui() in this session and
-- Postgres has no start_ui(). Route the session from the UI instead.
