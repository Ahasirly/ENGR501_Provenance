# PostgreSQL helper for the export job

`cluster/export.sbatch` sources the file named by `ENGR501_PG_ENV` and calls three shell functions:

| Function | Contract |
|---|---|
| `pg_up theia_e3` | start a PostgreSQL server private to the job and restore `<dump dir>/theia_e3.dump` (PIDSMaker's PostgreSQL custom-format dump) into database `theia_e3` |
| `pg_tool psql ...` | run a PostgreSQL client against that server (the export runs `psql -X -q -v ON_ERROR_STOP=1 -d theia_e3 -f QUERY.sql`) |
| `pg_down` | stop the server and delete its data |

The export only reads: every query starts with `SET default_transaction_read_only=on`.

- **Archived exports (jobs 14044085, 14049208, 14049209, 14119891)** used the approved Sockeye helper
  `pg_env.sh` maintained outside this repository (PostgreSQL 17 in Apptainer, data in node-local
  `$TMPDIR`, Unix socket only, parallel `pg_restore`). It is not copied here because it contains
  site-specific paths; its interface is the one above.
- [`pg_env_template.sh`](pg_env_template.sh) re-implements that interface with configurable paths
  (`PG_SIF`, `PG_DUMPS`, `PG_LOGDIR`, `PG_APPTAINER`). It has **not been tested** outside the
  original setup; check the first export with `cluster/run_on_slurm.sh verify-export` (or notebook step C.2).
- Without Apptainer, any PostgreSQL 16/17 installation works if the three functions wrap it, e.g.
  `pg_up() { createdb theia_e3 && pg_restore -j 8 --no-owner -d theia_e3 /path/theia_e3.dump; }`,
  `pg_tool() { "$@"; }`, `pg_down() { :; }` against a server you manage yourself.
