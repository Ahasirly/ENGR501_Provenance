#!/bin/bash -l
#SBATCH --job-name=engr501_smoke
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:00:00
# Historical engineering smoke test (jobs 14044276, 14044448): both models, 2 epochs, on a
# small real export (configs/export_smoke.json). Not part of the reported experiment.
# Required: ENGR501_BASE, REPO, EXPORT_ROOT.
#   sbatch --account=$ENGR501_ACCOUNT --output=$ENGR501_BASE/logs/smoke.%j.log cluster/smoke.sbatch
set -euo pipefail
: "${ENGR501_BASE:?}" "${REPO:?}" "${EXPORT_ROOT:?Pass the validated smoke export directory}"
ENV=${ENGR501_ENV:-$ENGR501_BASE/envs/theia_cpu}
JOB_ROOT=$ENGR501_BASE/runs/smoke_$SLURM_JOB_ID
mkdir -p "$JOB_ROOT/code"
mkdir -p "$JOB_ROOT/code/cluster"
cp -R "$REPO/src" "$REPO/configs" "$REPO/tests" "$JOB_ROOT/code/"
cp -R "$REPO/cluster/tools" "$JOB_ROOT/code/cluster/"
cp "$0" "$JOB_ROOT/batch_script.sh"
export PYTHONPATH=$JOB_ROOT/code/src PYTHONHASHSEED=42 OMP_NUM_THREADS=4 MKL_NUM_THREADS=4
"$ENV/bin/python" -m pip freeze > "$JOB_ROOT/environment.lock.txt"
"$ENV/bin/python" -c 'import torch, numpy; print(torch.__version__, numpy.__version__)'
"$ENV/bin/python" -m unittest discover -s "$JOB_ROOT/code/tests" -v 2>&1 | tee "$JOB_ROOT/tests.log"
for model in mlp graphsage; do
    "$ENV/bin/python" -m engr501.experiment train --data "$EXPORT_ROOT" --model "$model" \
        --config "$JOB_ROOT/code/configs/smoke.json" --out "$JOB_ROOT/$model" 2>&1 | tee "$JOB_ROOT/$model.train.log"
    "$ENV/bin/python" -m engr501.experiment evaluate --data "$EXPORT_ROOT" \
        --run "$JOB_ROOT/$model" 2>&1 | tee "$JOB_ROOT/$model.evaluate.log"
done
"$ENV/bin/python" "$JOB_ROOT/code/cluster/tools/compare_runs.py" --mlp "$JOB_ROOT/mlp" \
    --graphsage "$JOB_ROOT/graphsage" --out "$JOB_ROOT/comparison.csv"
echo "Smoke test finished: $JOB_ROOT (subset metrics only, not the full benchmark)"
