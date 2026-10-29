#!/bin/bash -l
#SBATCH --job-name=engr501_diversity
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/inspect_diversity.%j.log

# PREPARED ONLY. Review commands/resources in docs/inspection_plan.md before submission.
# Existing unmodified helper restores a disposable job-local DB; research DB is untouched.
set -euo pipefail
REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
OUT=/scratch/ALLOCATION/USERNAME/engr501/inspection/$SLURM_JOB_ID
SQL=$REPO/tools/inspect_theia/sql
DB=theia_e3
mkdir -p "$OUT"
cp "$0" "$OUT/batch_script.sh"
# Freeze the SQL actually executed, even if the working tree changes during the job.
mkdir "$OUT/sql"
for f in 00_header 39_diversity_base 40_diversity_attributes 41_diversity_behavior 49_diversity_metrics; do
    cp "$SQL/$f.sql" "$OUT/sql/"
done
(cd "$OUT" && sha256sum batch_script.sh sql/*.sql > inputs.sha256)
{
    echo "job_id: $SLURM_JOB_ID"
    echo "host: $(hostname)"
    echo "started: $(date -Iseconds)"
    echo "repo_commit_base: ${REPO_COMMIT:-not supplied}; executed inputs: inputs.sha256"
    echo "split: ET calendar train 2018-04-02..08; val 2018-04-09; 15-minute windows"
    echo "dump_md5: $(md5sum /scratch/ALLOCATION/USERNAME/data/$DB.dump | cut -d' ' -f1)"
} > "$OUT/manifest.txt"
source /arc/project/ALLOCATION/USERNAME/scripts/pgdb/pg_env.sh
trap 'rc=$?; trap - EXIT; pg_down || true; echo "exit_code: $rc; finished: $(date -Iseconds)" >> "$OUT/manifest.txt"; exit "$rc"' EXIT
pg_up "$DB"
SQL=$OUT/sql
for name in 40_diversity_attributes 41_diversity_behavior; do
    t0=$SECONDS
    if {
        cat "$SQL/00_header.sql"
        # Limit per-worker sort/hash memory; large groupings can spill to local disk.
        echo "SET work_mem = '128MB'; SET max_parallel_workers_per_gather = 2;"
        cat "$SQL/39_diversity_base.sql" "$SQL/$name.sql" "$SQL/49_diversity_metrics.sql"
    } | pg_tool psql -X -q --csv -v ON_ERROR_STOP=1 -d "$DB" -f - > "$OUT/$name.csv" 2> "$OUT/$name.err"; then
        echo "$name rc=0 elapsed_seconds=$((SECONDS-t0))" >> "$OUT/status.txt"
    else
        rc=$?
        echo "$name rc=$rc elapsed_seconds=$((SECONDS-t0))" >> "$OUT/status.txt"
        exit "$rc"
    fi
done
