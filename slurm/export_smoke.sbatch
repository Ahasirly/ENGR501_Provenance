#!/bin/bash -l
#SBATCH --job-name=engr501_export_smoke
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/export_smoke.%j.log
# Prepared for review; submission is never automatic.
set -euo pipefail
REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
BASE=/scratch/ALLOCATION/USERNAME/engr501
OUT=${EXPORT_OUT:-$BASE/exports/theia_e3/smoke_$SLURM_JOB_ID}
CODE=$BASE/export_jobs/$SLURM_JOB_ID
mkdir -p "$CODE"
cp -R "$REPO/src" "$REPO/tools" "$REPO/configs" "$CODE/"
cp "$0" "$CODE/batch_script.sh"
(cd "$CODE" && find src tools configs -type f ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum) > "$CODE/inputs.sha256"
/usr/bin/python3 -I "$CODE/tools/export_theia/export.py" prepare --config "$CODE/configs/export_smoke.json" --out "$OUT"
source /arc/project/ALLOCATION/USERNAME/scripts/pgdb/pg_env.sh
trap 'rc=$?; trap - EXIT; pg_down || true; echo "export_exit_code: $rc"; exit "$rc"' EXIT
pg_up theia_e3
pg_tool psql -X -q -v ON_ERROR_STOP=1 -d theia_e3 -f "$OUT/sql/nodes.sql" > "$OUT/nodes.csv"
while IFS=, read -r window_id rest; do
    [ "$window_id" = 'window_id' ] && continue
    pg_tool psql -X -q -v ON_ERROR_STOP=1 -d theia_e3 -f "$OUT/sql/$window_id.sql" > "$OUT/events/$window_id.csv"
done < "$OUT/windows.csv"
DUMP_MD5=$(md5sum /scratch/ALLOCATION/USERNAME/data/theia_e3.dump | cut -d' ' -f1)
/usr/bin/python3 -I "$CODE/tools/export_theia/export.py" finalize --out "$OUT" \
    --gt /arc/project/ALLOCATION/USERNAME/PIDSMaker/Ground_Truth/orthrus/E3-THEIA \
    --dump-md5 "$DUMP_MD5" --commit "${REPO_COMMIT:-not_supplied_see_inputs_sha256}"
cp "$CODE/inputs.sha256" "$OUT/export_inputs.sha256"
echo "Validated export: $OUT"
