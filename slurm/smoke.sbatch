#!/bin/bash -l
#SBATCH --job-name=engr501_smoke
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/smoke.%j.log
# Prepared for review. Run only AFTER the export and coursework environment are ready.
set -euo pipefail
: "${EXPORT_ROOT:?Pass the validated smoke export directory}"
REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
BASE=/scratch/ALLOCATION/USERNAME/engr501
ENV=${ENGR501_ENV:-$BASE/envs/theia_cpu}
JOB_ROOT=$BASE/runs/smoke_$SLURM_JOB_ID
mkdir -p "$JOB_ROOT/code"
cp -R "$REPO/src" "$REPO/configs" "$REPO/tests" "$REPO/tools" "$REPO/scripts" "$JOB_ROOT/code/"
cp "$0" "$JOB_ROOT/batch_script.sh"
export PYTHONPATH=$JOB_ROOT/code/src
export PYTHONHASHSEED=42
export OMP_NUM_THREADS=4
export MKL_NUM_THREADS=4
"$ENV/bin/python" -m pip freeze > "$JOB_ROOT/environment.lock.txt"
# Require actual model tests, rather than silently passing dependency-based skips.
"$ENV/bin/python" -c 'import torch, numpy; print(torch.__version__, numpy.__version__)'
"$ENV/bin/python" -m unittest discover -s "$JOB_ROOT/code/tests" -v 2>&1 | tee "$JOB_ROOT/tests.log"
for model in mlp graphsage; do
    "$ENV/bin/python" -m engr501.experiment train --data "$EXPORT_ROOT" --model "$model" \
        --config "$JOB_ROOT/code/configs/smoke.json" --out "$JOB_ROOT/$model" 2>&1 | tee "$JOB_ROOT/$model.train.log"
    "$ENV/bin/python" -m engr501.experiment evaluate --data "$EXPORT_ROOT" \
        --run "$JOB_ROOT/$model" 2>&1 | tee "$JOB_ROOT/$model.evaluate.log"
done
"$ENV/bin/python" "$JOB_ROOT/code/scripts/compare_runs.py" --mlp "$JOB_ROOT/mlp" \
    --graphsage "$JOB_ROOT/graphsage" --out "$JOB_ROOT/comparison.csv"
echo "Smoke test finished: $JOB_ROOT (subset metrics only, not the full benchmark)"
