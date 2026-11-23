#!/bin/bash -l
#SBATCH --job-name=engr501_probe
#SBATCH --partition=skylake
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:00:00
# Determinism probe (diagnostic only): repeats the first training windows of seed 42 in
# separate processes under different thread/MKL settings and compares losses and weights
# bit-for-bit (cluster/tools/determinism_probe.py). Required: ENGR501_BASE, REPO, EXPORT_ROOT.
set -euo pipefail
: "${ENGR501_BASE:?}" "${REPO:?}" "${EXPORT_ROOT:?}"
ENV=${ENGR501_ENV:-$ENGR501_BASE/envs/theia_cpu}
OUT=${OUT:-$ENGR501_BASE/verification/probe_$SLURM_JOB_ID}
mkdir -p "$OUT"
mkdir -p "$OUT/cluster"
cp -R "$REPO/src" "$REPO/configs" "$OUT/"
cp -R "$REPO/cluster/tools" "$OUT/cluster/"
export PYTHONPATH=$OUT/src PYTHONHASHSEED=42
echo "node=$(hostname) cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2-)" > "$OUT/node.txt"
run() {  # name, threads, extra env
    local name=$1 threads=$2; shift 2
    env OMP_NUM_THREADS=$threads MKL_NUM_THREADS=$threads "$@" "$ENV/bin/python" "$OUT/cluster/tools/determinism_probe.py" \
        --data "$EXPORT_ROOT" --windows "${PROBE_WINDOWS:-6}" --threads "$threads" --out "$OUT/$name.json"
}
for model in graphsage mlp; do
    export PROBE_MODEL=$model
    run ${model}_t8_a 8; run ${model}_t8_b 8; run ${model}_t8_c 8
    run ${model}_t1_a 1; run ${model}_t1_b 1
    run ${model}_t8_cbwr_a 8 MKL_CBWR=COMPATIBLE; run ${model}_t8_cbwr_b 8 MKL_CBWR=COMPATIBLE
done
"$ENV/bin/python" "$OUT/cluster/tools/determinism_probe.py" --compare "$OUT" | tee "$OUT/summary.txt"
