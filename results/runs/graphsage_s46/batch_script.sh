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
# Resume after a walltime stop: same variables plus RESUME_DIR=<the run's JOB_ROOT>.
# Submit with REPO_COMMIT=$(git -C $REPO rev-parse HEAD) REPO_DIRTY=$(git -C $REPO status --porcelain | wc -l).
set -euo pipefail
: "${EXPORT_ROOT:?}" "${MODEL:?}" "${CONFIG:?}" "${RUN_NAME:?}"
EVALUATE=${EVALUATE:-1}
REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
BASE=/scratch/ALLOCATION/USERNAME/engr501
ENV=${ENGR501_ENV:-$BASE/envs/theia_cpu}
if [ -n "${RESUME_DIR:-}" ]; then
    # Continue an interrupted run in place with ITS code snapshot (see experiment.py --resume).
    JOB_ROOT=$RESUME_DIR
    [ -f "$JOB_ROOT/$MODEL/last.pt" ] || { echo "no $JOB_ROOT/$MODEL/last.pt" >&2; exit 1; }
    echo "$SLURM_JOB_ID" >> "$JOB_ROOT/resume_jobs.txt"
    TRAIN_ARGS=(--resume)
    LOG_SUFFIX=".resume_$SLURM_JOB_ID"
else
    JOB_ROOT=$BASE/runs/${RUN_NAME}_$SLURM_JOB_ID
    mkdir -p "$JOB_ROOT/code"
    cp -R "$REPO/src" "$REPO/configs" "$REPO/tests" "$REPO/tools" "$REPO/scripts" "$JOB_ROOT/code/"
    cp "$0" "$JOB_ROOT/batch_script.sh"
    # Compute nodes have no git: pass REPO_COMMIT (and REPO_DIRTY) from the submitting shell.
    echo "${REPO_COMMIT:-not_supplied}" > "$JOB_ROOT/repo_commit.txt"
    echo "${REPO_DIRTY:-not_supplied}" > "$JOB_ROOT/repo_status.txt"
    TRAIN_ARGS=()
    LOG_SUFFIX=""
fi
export PYTHONPATH=$JOB_ROOT/code/src PYTHONHASHSEED=42 OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
"$ENV/bin/python" -m pip freeze > "$JOB_ROOT/environment.lock$LOG_SUFFIX.txt" 2>/dev/null
"$ENV/bin/python" -m unittest discover -s "$JOB_ROOT/code/tests" 2>&1 | tee "$JOB_ROOT/tests$LOG_SUFFIX.log"
"$ENV/bin/python" -m engr501.experiment train --data "$EXPORT_ROOT" --model "$MODEL" "${TRAIN_ARGS[@]}" \
    --config "$JOB_ROOT/code/$CONFIG" --out "$JOB_ROOT/$MODEL" 2>&1 | tee "$JOB_ROOT/$MODEL.train$LOG_SUFFIX.log"
if [ "$EVALUATE" = 1 ]; then
    "$ENV/bin/python" -m engr501.experiment evaluate --data "$EXPORT_ROOT" \
        --run "$JOB_ROOT/$MODEL" 2>&1 | tee "$JOB_ROOT/$MODEL.evaluate.log"
fi
echo "Run finished: $JOB_ROOT"
