#!/bin/bash -l
#SBATCH --job-name=engr501_rescore
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=03:00:00
# Evaluation reproducibility check (no training, writes nothing into run dirs): re-score every
# archived checkpoint with the CURRENT repository code and compare node scores, threshold and
# metrics with the archived run records (scripts/verify_checkpoints.py).
# Required: ENGR501_BASE, REPO, EXPORT_ROOT. Optional: ARCHIVE (default $REPO/results), OUT.
#   sbatch --account=$ENGR501_ACCOUNT --output=$ENGR501_BASE/logs/rescore.%j.log slurm/rescore.sbatch
set -euo pipefail
: "${ENGR501_BASE:?}" "${REPO:?}" "${EXPORT_ROOT:?}"
ENV=${ENGR501_ENV:-$ENGR501_BASE/envs/theia_cpu}
ARCHIVE=${ARCHIVE:-$REPO/results}
OUT=${OUT:-$ENGR501_BASE/verification/rescore_$SLURM_JOB_ID}
CODE=$ENGR501_BASE/verification/code_$SLURM_JOB_ID
mkdir -p "$CODE" "$(dirname "$OUT")"
cp -R "$REPO/src" "$REPO/scripts" "$CODE/"
echo "${REPO_COMMIT:-not_supplied}" > "$CODE/repo_commit.txt"
export PYTHONPATH=$CODE/src PYTHONHASHSEED=42 OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
"$ENV/bin/python" "$CODE/scripts/verify_checkpoints.py" --data "$EXPORT_ROOT" --archive "$ARCHIVE" \
    --models-dir "$REPO/models" --out "$OUT.json" --threads "$SLURM_CPUS_PER_TASK" ${RUNS:+--runs $RUNS}
echo "Rescore report: $OUT.json"
