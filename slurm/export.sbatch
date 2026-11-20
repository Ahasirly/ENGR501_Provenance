#!/bin/bash -l
#SBATCH --job-name=engr501_export
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=04:00:00
# Read-only THEIA_E3 export: restore the PIDSMaker dump into a job-local PostgreSQL, run the
# prepared SELECTs, split into per-window CSVs, attach Orthrus labels, hash and validate.
# Normally submitted by scripts/reproduce_full.sh (stage `export`). Manual submission:
#   set -a; source configs/site/site.env; set +a
#   REPO=$PWD EXPORT_CONFIG=configs/export_core.json EXPORT_NAME=core REPO_COMMIT=$(git rev-parse HEAD) \
#   sbatch --account=$ENGR501_ACCOUNT --output=$ENGR501_BASE/logs/export.%j.log slurm/export.sbatch
# Required: ENGR501_BASE, REPO, THEIA_DUMP, THEIA_DUMP_MD5, ORTHRUS_GT_DIR, ENGR501_PG_ENV.
# Output: $ENGR501_BASE/exports/theia_e3/<EXPORT_NAME>_<jobid>/ (job 14049209 = archived export).
set -euo pipefail
: "${ENGR501_BASE:?}" "${REPO:?}" "${THEIA_DUMP:?}" "${THEIA_DUMP_MD5:?}" "${ORTHRUS_GT_DIR:?}" "${ENGR501_PG_ENV:?}"
EXPORT_CONFIG=${EXPORT_CONFIG:-configs/export_core.json}
EXPORT_NAME=${EXPORT_NAME:-core}
SYS_PYTHON=${ENGR501_SYS_PYTHON:-/usr/bin/python3}   # the exporter is stdlib only
OUT=$ENGR501_BASE/exports/theia_e3/${EXPORT_NAME}_$SLURM_JOB_ID
CODE=$ENGR501_BASE/export_jobs/$SLURM_JOB_ID
[ "$(basename "$THEIA_DUMP")" = theia_e3.dump ] || { echo "THEIA_DUMP must be named theia_e3.dump" >&2; exit 2; }
for f in "$THEIA_DUMP" "$ENGR501_PG_ENV" "$ORTHRUS_GT_DIR"/node_Firefox_Backdoor_Drakon_In_Memory.csv \
         "$ORTHRUS_GT_DIR"/node_Browser_Extension_Drakon_Dropper.csv; do
    [ -f "$f" ] || { echo "missing $f" >&2; exit 2; }
done
DUMP_MD5=$(md5sum "$THEIA_DUMP" | cut -d' ' -f1)
[ "$DUMP_MD5" = "$THEIA_DUMP_MD5" ] || { echo "dump MD5 $DUMP_MD5 != expected $THEIA_DUMP_MD5" >&2; exit 2; }
mkdir -p "$CODE"
cp -R "$REPO/src" "$REPO/tools" "$REPO/configs" "$CODE/"
rm -f "$CODE/configs/site/site.env"
cp "$0" "$CODE/batch_script.sh"
(cd "$CODE" && find src tools configs -type f ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum) > "$CODE/inputs.sha256"
EXPORT_PY=("$SYS_PYTHON" -I "$CODE/tools/export_theia/export.py")
"${EXPORT_PY[@]}" prepare --config "$CODE/$EXPORT_CONFIG" --out "$OUT"
# shellcheck source=/dev/null
source "$ENGR501_PG_ENV"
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
t0=$SECONDS
"${EXPORT_PY[@]}" finalize --out "$OUT" --gt "$ORTHRUS_GT_DIR" \
    --dump-md5 "$DUMP_MD5" --commit "${REPO_COMMIT:-not_supplied_see_inputs_sha256}"
echo "finalize: $(( SECONDS - t0 ))s"
# Raw range output duplicates events/; keep only its hashes.
(cd "$OUT" && sha256sum raw/*.csv) > "$OUT/raw_ranges.sha256" && rm -f "$OUT"/raw/*.csv && rmdir "$OUT/raw"
cp "$CODE/inputs.sha256" "$OUT/export_inputs.sha256"
echo "Validated export: $OUT"
