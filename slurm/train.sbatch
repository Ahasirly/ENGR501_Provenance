#!/bin/bash -l
#SBATCH --job-name=engr501_train
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=06:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/train.%j.log
# One model per job. Required: EXPORT_ROOT, MODEL (mlp|graphsage), CONFIG (repo-relative),
# RUN_NAME. EVALUATE=1 runs the single test evaluation after training; EVALUATE=0 (pilot)
# trains and scores validation only and never opens test windows or labels.
# Submit with REPO_COMMIT=$(git -C $REPO rev-parse HEAD) REPO_DIRTY=$(git -C $REPO status --porcelain | wc -l).
set -euo pipefail
: "${EXPORT_ROOT:?}" "${MODEL:?}" "${CONFIG:?}" "${RUN_NAME:?}"
EVALUATE=${EVALUATE:-1}
REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
BASE=/scratch/ALLOCATION/USERNAME/engr501
ENV=${ENGR501_ENV:-$BASE/envs/theia_cpu}
JOB_ROOT=$BASE/runs/${RUN_NAME}_$SLURM_JOB_ID
mkdir -p "$JOB_ROOT/code"
cp -R "$REPO/src" "$REPO/configs" "$REPO/tests" "$REPO/tools" "$REPO/scripts" "$JOB_ROOT/code/"
cp "$0" "$JOB_ROOT/batch_script.sh"
# Compute nodes have no git: pass REPO_COMMIT (and REPO_DIRTY) from the submitting shell.
echo "${REPO_COMMIT:-not_supplied}" > "$JOB_ROOT/repo_commit.txt"
echo "${REPO_DIRTY:-not_supplied}" > "$JOB_ROOT/repo_status.txt"
export PYTHONPATH=$JOB_ROOT/code/src PYTHONHASHSEED=42 OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
"$ENV/bin/python" -m pip freeze > "$JOB_ROOT/environment.lock.txt" 2>/dev/null
"$ENV/bin/python" -m unittest discover -s "$JOB_ROOT/code/tests" 2>&1 | tee "$JOB_ROOT/tests.log"
"$ENV/bin/python" -m engr501.experiment train --data "$EXPORT_ROOT" --model "$MODEL" \
    --config "$JOB_ROOT/code/$CONFIG" --out "$JOB_ROOT/$MODEL" 2>&1 | tee "$JOB_ROOT/$MODEL.train.log"
if [ "$EVALUATE" = 1 ]; then
    "$ENV/bin/python" -m engr501.experiment evaluate --data "$EXPORT_ROOT" \
        --run "$JOB_ROOT/$MODEL" 2>&1 | tee "$JOB_ROOT/$MODEL.evaluate.log"
fi
echo "Run finished: $JOB_ROOT"
