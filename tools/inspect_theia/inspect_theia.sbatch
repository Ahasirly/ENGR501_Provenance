#!/bin/bash -l
#SBATCH --job-name=engr501_inspect_theia
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/inspect_theia.%j.log

# ENGR 501: read-only THEIA_E3 inspection (docs/inspection_plan.md).
# Restores theia_e3.dump into a job-local, throw-away database through the research-side
# pg_env.sh (used unmodified), runs SELECT-only queries in read-only sessions, writes
# aggregate CSVs to scratch, and deletes the database when the job exits.
#   mkdir -p /scratch/ALLOCATION/USERNAME/engr501/logs
#   cd /scratch/ALLOCATION/USERNAME/engr501   # sbatch refuses /arc/home as cwd
#   sbatch --time=03:00:00 /arc/home/USERNAME/coursework/ENGR501_Provenance/tools/inspect_theia/inspect_theia.sbatch
set -uo pipefail

REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
GT_ROOT=/arc/project/ALLOCATION/USERNAME/PIDSMaker/Ground_Truth
OUT=/scratch/ALLOCATION/USERNAME/engr501/inspection/$SLURM_JOB_ID
SQL=$REPO/tools/inspect_theia/sql
DB=theia_e3

mkdir -p "$OUT"
echo "host: $(hostname)  job: $SLURM_JOB_ID  start: $(date)"

source /arc/project/ALLOCATION/USERNAME/scripts/pgdb/pg_env.sh || exit 1
pg_up "$DB" || exit 1

/usr/bin/python3 -I "$REPO/tools/inspect_theia/make_gt_cte.py" "$GT_ROOT" > "$OUT/gt_cte.sql" || exit 1

# run <name> <sql files...> [-- psql -v args...]: header + files -> $OUT/<name>.csv
run() {
    local name=$1; shift
    local files=() t0=$SECONDS
    while [ $# -gt 0 ] && [ "$1" != "--" ]; do files+=("$1"); shift; done
    [ "${1:-}" = "--" ] && shift
    cat "$SQL/00_header.sql" "${files[@]}" |
        pg_tool psql -X -q --csv -v ON_ERROR_STOP=1 -d "$DB" "$@" -f - > "$OUT/$name.csv" 2> "$OUT/$name.err"
    local rc=$?
    echo "$name rc=$rc ${SECONDS}s_total $(( SECONDS - t0 ))s rows=$(( $(wc -l < "$OUT/$name.csv") - 1 ))" | tee -a "$OUT/status.txt"
}

day_ns() { echo "$(TZ=America/New_York date -d "$1 00:00" +%s)000000000"; }

run 01_node_tables        "$SQL/01_node_tables.sql"
run 02_netflow_attrs      "$SQL/02_netflow_attrs.sql"
run 03_netflow_top_values "$SQL/03_netflow_top_values.sql"
run 04_edge_type_matrix   "$SQL/04_edge_type_matrix.sql"
run 05_events_per_hour    "$SQL/05_events_per_hour.sql"
run 10_gt_match           "$OUT/gt_cte.sql" "$SQL/10_gt_match.sql"
run 11_gt_events_15min    "$OUT/gt_cte.sql" "$SQL/11_gt_events_15min.sql"
run 21_split_overlap      "$SQL/21_split_overlap.sql"

for day in 2018-04-04 2018-04-09 2018-04-10 2018-04-12; do
    t0=$(day_ns "$day"); t1=$(day_ns "$(date -d "$day + 1 day" +%F)")
    for win in 15 60 240; do
        run "20_window_sizes_${day}_${win}m" "$SQL/20_window_sizes.sql" -- -v win_min=$win -v t0=$t0 -v t1=$t1
    done
done
for day in 2018-04-04 2018-04-10; do
    t0=$(day_ns "$day"); t1=$(day_ns "$(date -d "$day + 1 day" +%F)")
    for win in 15 60 240; do
        run "22_window_context_${day}_${win}m" "$SQL/22_window_context.sql" -- -v win_min=$win -v t0=$t0 -v t1=$t1
    done
done

{
    echo "job_id: $SLURM_JOB_ID"
    echo "host: $(hostname)"
    echo "finished: $(date -Iseconds)"
    echo "dump_md5: $(md5sum /scratch/ALLOCATION/USERNAME/data/$DB.dump | cut -d' ' -f1)"
    echo "repo_commit: $(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo uncommitted)"
    echo "gt_root: $GT_ROOT"
} > "$OUT/manifest.txt"

pg_down
echo "done: $(date)  outputs: $OUT"
