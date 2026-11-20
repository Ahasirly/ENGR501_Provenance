# Job-local, disposable PostgreSQL for the read-only THEIA_E3 export (template; UNTESTED).
#
# Same interface as the helper used for the archived exports on UBC ARC Sockeye:
#   source pg_env_template.sh      # inside a Slurm job
#   pg_up theia_e3                 # start postgres in node-local $TMPDIR and restore $PG_DUMPS/theia_e3.dump
#   pg_tool psql -d theia_e3 -c 'SELECT count(*) FROM event_table'
#   pg_down                        # also runs when the job exits
# Configure with environment variables (e.g. in configs/site/site.env):
#   PG_APPTAINER  apptainer/singularity binary (default: first on PATH)
#   PG_SIF        PostgreSQL 17 image, e.g. built with: apptainer build postgres_17.sif docker://postgres:17
#   PG_DUMPS      directory holding <database>.dump (default: directory of $THEIA_DUMP)
#   PG_LOGDIR     server logs (default: $ENGR501_BASE/logs/postgres)
# The database lives in node-local $TMPDIR, runs with fsync off (it is rebuilt by every job and
# only read), and listens on a mode-700 Unix socket only (no TCP port, no password).

if [ -z "${SLURM_JOB_ID:-}" ]; then
    echo "pg_env_template.sh: use inside a Slurm job" >&2
    return 1 2>/dev/null || exit 1
fi
PG_APPTAINER=${PG_APPTAINER:-$(command -v apptainer || command -v singularity)}
PG_SIF=${PG_SIF:?set PG_SIF to a PostgreSQL 17 Apptainer image}
PG_DUMPS=${PG_DUMPS:-$(dirname "${THEIA_DUMP:?}")}
PG_LOGDIR=${PG_LOGDIR:-${ENGR501_BASE:?}/logs/postgres}
PG_LOCAL=${TMPDIR:-/tmp}/pg_$SLURM_JOB_ID
PG_DATA=$PG_LOCAL/data
PG_SOCKDIR=$PG_LOCAL/sock
export PGHOST=$PG_SOCKDIR PGUSER=postgres PGPORT=5432

pg_tool() {
    "$PG_APPTAINER" exec --cleanenv --env PGUSER=postgres \
        --bind "$PG_DATA:/var/lib/postgresql/data" --bind "$PG_SOCKDIR:/var/run/postgresql" \
        --bind "$PG_DUMPS:/data:ro" "$PG_SIF" "$@"
}

pg_restore_ds() {
    local ds=$1 jobs=${SLURM_CPUS_PER_TASK:-1} t0=$SECONDS
    [ -f "$PG_DUMPS/$ds.dump" ] || { echo "pg_up: missing $PG_DUMPS/$ds.dump" >&2; return 1; }
    if [ "$(pg_tool psql -tAc "SELECT 1 FROM pg_database WHERE datname='$ds'")" = 1 ]; then return 0; fi
    pg_tool psql -q -c "CREATE DATABASE \"$ds\"" &&
    pg_tool pg_restore -j "$jobs" --no-owner --no-privileges -d "$ds" "/data/$ds.dump" &&
    pg_tool psql -q -d "$ds" -c "ANALYZE" || { echo "pg_up: restore of $ds failed" >&2; return 1; }
    echo "  $ds: restored in $(( SECONDS - t0 ))s"
}

pg_up() {
    [ -f "$PG_SIF" ] || { echo "pg_up: missing image $PG_SIF" >&2; return 1; }
    mkdir -p -m 700 "$PG_LOCAL" "$PG_DATA" "$PG_SOCKDIR" && mkdir -p "$PG_LOGDIR" || return 1
    local mem_mb=${SLURM_MEM_PER_NODE:-4096} sb
    sb=$(( mem_mb / 4 )); [ $sb -lt 128 ] && sb=128; [ $sb -gt 16384 ] && sb=16384
    nohup "$PG_APPTAINER" exec --cleanenv \
        --bind "$PG_DATA:/var/lib/postgresql/data" --bind "$PG_SOCKDIR:/var/run/postgresql" \
        "$PG_SIF" docker-entrypoint.sh postgres -c listen_addresses= -c unix_socket_directories=/var/run/postgresql \
        -c shared_buffers=${sb}MB -c maintenance_work_mem=1GB -c max_wal_size=16GB \
        -c fsync=off -c synchronous_commit=off -c full_page_writes=off \
        >> "$PG_LOGDIR/postgres_${SLURM_JOB_ID}.log" 2>&1 &
    PG_SERVER_PID=$!
    trap 'pg_down' EXIT
    local i
    for i in $(seq 1 150); do
        pg_tool pg_isready -q 2>/dev/null && break
        kill -0 "$PG_SERVER_PID" 2>/dev/null || { echo "pg_up: postgres exited, see $PG_LOGDIR" >&2; return 1; }
        sleep 2
    done
    pg_tool pg_isready -q || { echo "pg_up: postgres did not start" >&2; return 1; }
    local ds
    for ds in "$@"; do pg_restore_ds "$ds" || return 1; done
}

pg_down() {
    [ -f "$PG_DATA/postmaster.pid" ] && pg_tool pg_ctl -D /var/lib/postgresql/data stop -m fast -t 120 >/dev/null 2>&1
    [ -n "${PG_SERVER_PID:-}" ] && wait "$PG_SERVER_PID" 2>/dev/null
    unset PG_SERVER_PID
    rm -rf "$PG_LOCAL"
    trap - EXIT
}
