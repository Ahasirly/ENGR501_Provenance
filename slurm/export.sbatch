#!/bin/bash -l
#SBATCH --job-name=engr501_export
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=04:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/export.%j.log
# Read-only THEIA_E3 export into coursework scratch. Usage (from coursework scratch):
#   sbatch --export=ALL,EXPORT_CONFIG=configs/export_core.json,EXPORT_NAME=core,REPO_COMMIT=$(git -C $REPO rev-parse HEAD) $REPO/slurm/export.sbatch
# Output: engr501/exports/theia_e3/<EXPORT_NAME>_<jobid>/. Replaces export_smoke.sbatch
# (job 14044085 used that per-window version; its snapshot is in engr501/export_jobs/14044085).
set -euo pipefail
REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
EXPORT_CONFIG=${EXPORT_CONFIG:-configs/export_smoke.json}
EXPORT_NAME=${EXPORT_NAME:-smoke}
BASE=/scratch/ALLOCATION/USERNAME/engr501
OUT=$BASE/exports/theia_e3/${EXPORT_NAME}_$SLURM_JOB_ID
CODE=$BASE/export_jobs/$SLURM_JOB_ID
mkdir -p "$CODE"
cp -R "$REPO/src" "$REPO/tools" "$REPO/configs" "$CODE/"
cp "$0" "$CODE/batch_script.sh"
(cd "$CODE" && find src tools configs -type f ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum) > "$CODE/inputs.sha256"
EXPORT_PY=("/usr/bin/python3" -I "$CODE/tools/export_theia/export.py")
"${EXPORT_PY[@]}" prepare --config "$CODE/$EXPORT_CONFIG" --out "$OUT"
source /arc/project/ALLOCATION/USERNAME/scripts/pgdb/pg_env.sh
trap 'rc=$?; trap - EXIT; pg_down || true; echo "export_exit_code: $rc"; exit "$rc"' EXIT
pg_up theia_e3
run_sql() {  # one container start + one scan per query; elapsed time is logged
    local t0=$SECONDS
    pg_tool psql -X -q -v ON_ERROR_STOP=1 -d theia_e3 -f "$1" > "$2"
    echo "query $(basename "$1"): $(( SECONDS - t0 ))s, $(wc -l < "$2") lines"
}
run_sql "$OUT/sql/nodes.sql" "$OUT/nodes.csv"
for sql in "$OUT"/sql/range_*.sql; do
    run_sql "$sql" "$OUT/raw/$(basename "$sql" .sql).csv"
done
pg_down
trap 'rc=$?; trap - EXIT; echo "export_exit_code: $rc"; exit "$rc"' EXIT
t0=$SECONDS; "${EXPORT_PY[@]}" split --out "$OUT"; echo "split: $(( SECONDS - t0 ))s"
DUMP_MD5=$(md5sum /scratch/ALLOCATION/USERNAME/data/theia_e3.dump | cut -d' ' -f1)
t0=$SECONDS
"${EXPORT_PY[@]}" finalize --out "$OUT" \
    --gt /arc/project/ALLOCATION/USERNAME/PIDSMaker/Ground_Truth/orthrus/E3-THEIA \
    --dump-md5 "$DUMP_MD5" --commit "${REPO_COMMIT:-not_supplied_see_inputs_sha256}"
echo "finalize: $(( SECONDS - t0 ))s"
# Raw range output duplicates events/; keep only its hashes.
(cd "$OUT" && sha256sum raw/*.csv) > "$OUT/raw_ranges.sha256" && rm -f "$OUT"/raw/*.csv && rmdir "$OUT/raw"
cp "$CODE/inputs.sha256" "$OUT/export_inputs.sha256"
echo "Validated export: $OUT"
