#!/bin/bash -l
#SBATCH --job-name=engr501_inspect_followup
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/inspect_followup.%j.log

# ENGR 501: read-only follow-up to job 13772638 (per-node orthrus activity, repeated edges).
# Same safeguards as inspect_theia.sbatch: job-local throw-away DB via the research-side
# pg_env.sh (unmodified), SELECT-only read-only sessions, aggregate CSVs to scratch.
# Git is not available on the compute node, so the submitter passes the commit and the job
# records SHA-256 hashes of every file it executes:
#   cd /scratch/ALLOCATION/USERNAME/engr501   # sbatch refuses /arc/home as cwd
#   REPO=/arc/home/USERNAME/coursework/ENGR501_Provenance
#   [ -z "$(git -C $REPO status --porcelain)" ] &&
#     sbatch --export=ALL,REPO_COMMIT=$(git -C $REPO rev-parse HEAD) $REPO/tools/inspect_theia/inspect_followup.sbatch
set -uo pipefail

REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
GT_ROOT=/arc/project/ALLOCATION/USERNAME/PIDSMaker/Ground_Truth
OUT=/scratch/ALLOCATION/USERNAME/engr501/inspection/$SLURM_JOB_ID
TOOLS=$REPO/tools/inspect_theia
SQL=$TOOLS/sql
DB=theia_e3

mkdir -p "$OUT"
echo "host: $(hostname)  job: $SLURM_JOB_ID  start: $(date)"
# Hash the inputs before running, so the manifest describes what was executed.
( cd "$REPO" && sha256sum tools/inspect_theia/make_gt_cte.py tools/inspect_theia/sql/00_header.sql \
    tools/inspect_theia/sql/3*.sql ) > "$OUT/inputs.sha256"
cp "$0" "$OUT/batch_script.sh"

source /arc/project/ALLOCATION/USERNAME/scripts/pgdb/pg_env.sh || exit 1
pg_up "$DB" || exit 1

/usr/bin/python3 -I "$TOOLS/make_gt_cte.py" "$GT_ROOT" > "$OUT/gt_cte.sql" || exit 1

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

run 30_orthrus_per_node "$OUT/gt_cte.sql" "$SQL/30_orthrus_per_node.sql"

for day in 2018-04-04 2018-04-09 2018-04-10 2018-04-12; do
    t0=$(day_ns "$day"); t1=$(day_ns "$(date -d "$day + 1 day" +%F)")
    run "32_edge_multiplicity_${day}_15m"       "$SQL/32_edge_multiplicity.sql"       -- -v win_min=15 -v t0=$t0 -v t1=$t1
    run "33_edge_multiplicity_by_op_${day}_15m" "$SQL/33_edge_multiplicity_by_op.sql" -- -v win_min=15 -v t0=$t0 -v t1=$t1
done

{
    echo "job_id: $SLURM_JOB_ID"
    echo "host: $(hostname)"
    echo "finished: $(date -Iseconds)"
    echo "dump_md5: $(md5sum /scratch/ALLOCATION/USERNAME/data/$DB.dump | cut -d' ' -f1)"
    echo "repo_commit_passed_at_submit: ${REPO_COMMIT:-not passed}"
    echo "repo_commit_from_git_in_job: $(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo 'git unavailable')"
    echo "inputs: inputs.sha256, batch_script.sh, gt_cte.sql (sha256 $(sha256sum < "$OUT/gt_cte.sql" | cut -d' ' -f1))"
    echo "gt_root: $GT_ROOT"
} > "$OUT/manifest.txt"

pg_down
echo "done: $(date)  outputs: $OUT"
