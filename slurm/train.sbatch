#!/bin/bash -l
#SBATCH --job-name=engr501_train
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=06:00:00
# One model, one seed per job: in-job tests, training, and (EVALUATE=1) the single test
# evaluation. Normally submitted by scripts/reproduce_full.sh. Manual submission:
#   set -a; source configs/site/site.env; set +a
#   REPO=$PWD EXPORT_ROOT=... MODEL=mlp CONFIG=configs/core.json RUN_NAME=core_s42_mlp \
#   REPO_COMMIT=$(git rev-parse HEAD) REPO_DIRTY=$(git status --porcelain | wc -l) \
#   sbatch --account=$ENGR501_ACCOUNT --output=$ENGR501_BASE/logs/train.%j.log slurm/train.sbatch
# Required: ENGR501_BASE, REPO, EXPORT_ROOT, MODEL (mlp|graphsage), CONFIG (repo-relative), RUN_NAME.
# EVALUATE=0 (pilot) trains and scores validation only and never opens test windows or labels.
# Resume after a walltime stop: same variables plus RESUME_DIR=<the run's JOB_ROOT>.
set -euo pipefail
: "${ENGR501_BASE:?}" "${REPO:?}" "${EXPORT_ROOT:?}" "${MODEL:?}" "${CONFIG:?}" "${RUN_NAME:?}"
EVALUATE=${EVALUATE:-1}
ENV=${ENGR501_ENV:-$ENGR501_BASE/envs/theia_cpu}
RUNS_DIR=${RUNS_DIR:-$ENGR501_BASE/runs}
[ -x "$ENV/bin/python" ] || { echo "missing python env $ENV" >&2; exit 2; }
[ -f "$EXPORT_ROOT/manifest.json" ] || { echo "missing export $EXPORT_ROOT" >&2; exit 2; }
if [ -n "${RESUME_DIR:-}" ]; then
    # Continue an interrupted run in place with ITS code snapshot (see experiment.py --resume).
    JOB_ROOT=$RESUME_DIR
    [ -f "$JOB_ROOT/$MODEL/last.pt" ] || { echo "no $JOB_ROOT/$MODEL/last.pt" >&2; exit 1; }
    echo "$SLURM_JOB_ID" >> "$JOB_ROOT/resume_jobs.txt"
    TRAIN_ARGS=(--resume)
    LOG_SUFFIX=".resume_$SLURM_JOB_ID"
else
    JOB_ROOT=$RUNS_DIR/${RUN_NAME}_$SLURM_JOB_ID
    mkdir -p "$JOB_ROOT/code"
    cp -R "$REPO/src" "$REPO/configs" "$REPO/tests" "$REPO/tools" "$REPO/scripts" "$JOB_ROOT/code/"
    rm -f "$JOB_ROOT/code/configs/site/site.env"   # local paths only; not part of the run
    cp "$0" "$JOB_ROOT/batch_script.sh"
    # Compute nodes have no git: pass REPO_COMMIT (and REPO_DIRTY) from the submitting shell.
    echo "${REPO_COMMIT:-not_supplied}" > "$JOB_ROOT/repo_commit.txt"
    echo "${REPO_DIRTY:-not_supplied}" > "$JOB_ROOT/repo_status.txt"
    TRAIN_ARGS=()
    LOG_SUFFIX=""
fi
echo "job=$SLURM_JOB_ID node=$(hostname) cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2-)" | tee "$JOB_ROOT/node$LOG_SUFFIX.txt"
export PYTHONPATH=$JOB_ROOT/code/src PYTHONHASHSEED=42 OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
"$ENV/bin/python" -m pip freeze > "$JOB_ROOT/environment.lock$LOG_SUFFIX.txt" 2>/dev/null
"$ENV/bin/python" -m unittest discover -s "$JOB_ROOT/code/tests" 2>&1 | tee "$JOB_ROOT/tests$LOG_SUFFIX.log"
grep -q '^OK' "$JOB_ROOT/tests$LOG_SUFFIX.log" || { echo "in-job tests failed" >&2; exit 3; }
"$ENV/bin/python" -m engr501.experiment train --data "$EXPORT_ROOT" --model "$MODEL" "${TRAIN_ARGS[@]}" \
    --config "$JOB_ROOT/code/$CONFIG" --out "$JOB_ROOT/$MODEL" 2>&1 | tee "$JOB_ROOT/$MODEL.train$LOG_SUFFIX.log"
if [ "$EVALUATE" = 1 ]; then
    "$ENV/bin/python" -m engr501.experiment evaluate --data "$EXPORT_ROOT" \
        --run "$JOB_ROOT/$MODEL" 2>&1 | tee "$JOB_ROOT/$MODEL.evaluate.log"
fi
echo "Run finished: $JOB_ROOT"
