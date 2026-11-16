#!/bin/bash -l
#SBATCH --job-name=engr501_diag
#SBATCH --account=ALLOCATION
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=02:00:00
#SBATCH --output=/scratch/ALLOCATION/USERNAME/engr501/logs/diagnose.%j.log
# Post-hoc score diagnostics for evaluated runs. Required: EXPORT_ROOT, RUNS (space-separated
# RUN/MODEL dirs). Uses each run's own code snapshot for the model and the repo's script.
set -euo pipefail
: "${EXPORT_ROOT:?}" "${RUNS:?}"
REPO=${REPO:-/arc/home/USERNAME/coursework/ENGR501_Provenance}
BASE=/scratch/ALLOCATION/USERNAME/engr501
ENV=${ENGR501_ENV:-$BASE/envs/theia_cpu}
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
cp "$REPO/scripts/diagnose_scores.py" "$BASE/diagnostics_$SLURM_JOB_ID.py"
for run in $RUNS; do
    PYTHONPATH=$(dirname "$run")/code/src "$ENV/bin/python" "$BASE/diagnostics_$SLURM_JOB_ID.py" \
        --data "$EXPORT_ROOT" --run "$run" --out "$run/diagnostics_$SLURM_JOB_ID"
done
