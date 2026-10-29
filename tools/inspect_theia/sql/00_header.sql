-- Prepended to every query. Read-only session; bounded runtime; ET clock.
SET default_transaction_read_only = on;
SET statement_timeout = '40min';
SET work_mem = '512MB';
SET TIME ZONE 'America/New_York';
