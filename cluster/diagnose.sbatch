#!/bin/bash -l
#SBATCH --job-name=engr501_diag
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=02:00:00
# Post-hoc score diagnostics for evaluated runs (analysis only; job 14049488 = archived run).
# Required: ENGR501_BASE, REPO, EXPORT_ROOT, RUNS (space-separated RUN/MODEL dirs). Uses each
# run's own code snapshot for the model and the repository's cluster/tools/diagnose_scores.py.
#   sbatch --account=$ENGR501_ACCOUNT --output=$ENGR501_BASE/logs/diagnose.%j.log cluster/diagnose.sbatch
set -euo pipefail
: "${ENGR501_BASE:?}" "${REPO:?}" "${EXPORT_ROOT:?}" "${RUNS:?}"
ENV=${ENGR501_ENV:-$ENGR501_BASE/envs/theia_cpu}
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
cp "$REPO/cluster/tools/diagnose_scores.py" "$ENGR501_BASE/diagnostics_$SLURM_JOB_ID.py"
for run in $RUNS; do
    PYTHONPATH=$(dirname "$run")/code/src "$ENV/bin/python" "$ENGR501_BASE/diagnostics_$SLURM_JOB_ID.py" \
        --data "$EXPORT_ROOT" --run "$run" --out "$run/diagnostics_$SLURM_JOB_ID"
done
