#!/bin/bash
# Workflow A: quick local reproduction on SYNTHETIC data (CPU only; no Slurm, PostgreSQL or THEIA).
# Runs the real pipeline end to end on a small deterministic synthetic export and labels every
# output "SYNTHETIC DEMO": a functional demonstration, NOT benchmark results.
# Usage: scripts/quickstart.sh [--venv DIR] [--out DIR] [--python PY] [--skip-install] [--skip-tests]
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
VENV=$REPO/.venv-engr501
OUT=$REPO/outputs/quickstart
PYTHON_BIN=${PYTHON:-python3}
SKIP_INSTALL=0
SKIP_TESTS=0
while [ $# -gt 0 ]; do
    case $1 in
        --venv) VENV=$2; shift 2 ;;
        --out) OUT=$2; shift 2 ;;
        --python) PYTHON_BIN=$2; shift 2 ;;
        --skip-install) SKIP_INSTALL=1; shift ;;
        --skip-tests) SKIP_TESTS=1; shift ;;
        -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
done
step() { echo; echo "=== [$(date '+%T')] $*"; }
if [ -e "$OUT" ]; then
    [ -f "$OUT/.quickstart" ] || { echo "$OUT exists and was not created by quickstart.sh; choose --out" >&2; exit 1; }
    rm -rf "$OUT"
fi
mkdir -p "$OUT"
touch "$OUT/.quickstart"
exec > >(tee "$OUT/quickstart.log") 2>&1

step "1-3. Isolated environment with pinned dependencies ($VENV)"
if [ ! -x "$VENV/bin/python" ]; then
    [ "$SKIP_INSTALL" = 1 ] && { echo "no environment at $VENV" >&2; exit 1; }
    PYTHON=$PYTHON_BIN "$REPO/scripts/setup_env.sh" --kind full "$VENV"
fi
PY=$VENV/bin/python
"$PY" "$REPO/scripts/check_env.py" --strict --requirements "$REPO/requirements.txt" > "$OUT/check_env.json"
"$PY" -c "import json; r=json.load(open('$OUT/check_env.json')); print('python', r['python'], {k: v['installed'] for k, v in r['packages'].items()})"
# One thread + MKL conditional numerical reproducibility: bit-identical reruns on any machine
# (multithreaded MKL reductions can differ between processes; see docs/REPRODUCIBILITY.md §7).
export PYTHONPATH=$REPO/src PYTHONHASHSEED=42 ENGR501_ALLOW_LOCAL=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 MKL_CBWR=COMPATIBLE

step "4. Deterministic synthetic export (seed 0)"
"$PY" "$REPO/scripts/make_synthetic_export.py" --out "$OUT/data" --seed 0

step "5-7. Schema/manifest validation, shared 355-d features, window graphs"
"$PY" "$REPO/scripts/validate_export.py" --data "$OUT/data" --out "$OUT/validation.json" > /dev/null
"$PY" -c "import json; r=json.load(open('$OUT/validation.json')); [print(' ', k, '-', v) for k, v in r['checks'].items()]"

for MODEL in mlp graphsage; do
    step "8. Train $MODEL (configs/quickstart.json: 20 epochs, 256-group batches)"
    mkdir -p "$OUT/runs/$MODEL"
    "$PY" -m engr501.experiment train --data "$OUT/data" --model "$MODEL" --config "$REPO/configs/quickstart.json" \
        --out "$OUT/runs/$MODEL/$MODEL" | tail -3
    step "9-10. Calibrate the max_val_loss threshold on benign validation, then evaluate $MODEL on test"
    "$PY" -m engr501.experiment evaluate --data "$OUT/data" --run "$OUT/runs/$MODEL/$MODEL"
    "$PY" "$REPO/scripts/collect_run.py" --job-root "$OUT/runs/$MODEL" --model "$MODEL" \
        --archive "$OUT/archive" --models "$OUT/archive/models"
done

step "11. Metrics, tables, plots (Workflow C code path) and the legacy run analysis"
"$PY" "$REPO/scripts/reproduce_results.py" --archive "$OUT/archive" --out "$OUT/final" --label "SYNTHETIC DEMO" \
    --export-manifest "" --diagnostics ""
"$PY" "$REPO/scripts/analyze_runs.py" --run "mlp=$OUT/runs/mlp/mlp" --run "graphsage=$OUT/runs/graphsage/graphsage" \
    --out "$OUT/analysis" --title "SYNTHETIC DEMO" > /dev/null
"$PY" "$REPO/scripts/compare_runs.py" --mlp "$OUT/runs/mlp/mlp" --graphsage "$OUT/runs/graphsage/graphsage" \
    --out "$OUT/analysis/comparison.csv"

step "Determinism: retrain both models and compare weights bit for bit"
for MODEL in mlp graphsage; do
    "$PY" -m engr501.experiment train --data "$OUT/data" --model "$MODEL" --config "$REPO/configs/quickstart.json" \
        --out "$OUT/repeat/$MODEL" > /dev/null
done
"$PY" - "$OUT" <<'PYEOF'
import sys, torch
out = sys.argv[1]
for m in ('mlp', 'graphsage'):
    a = torch.load(f'{out}/runs/{m}/{m}/best.pt', weights_only=True)['model']
    b = torch.load(f'{out}/repeat/{m}/best.pt', weights_only=True)['model']
    same = a.keys() == b.keys() and all(torch.equal(a[k], b[k]) for k in a)
    print(f'  {m}: repeated training identical = {same}')
    if not same:
        sys.exit(f'{m}: training is not reproducible in this environment')
PYEOF

if [ "$SKIP_TESTS" = 0 ]; then
    step "12. Unit and integration tests"
    "$PY" -m unittest discover -s "$REPO/tests" 2>&1 | tail -4
fi
cat > "$OUT/SUMMARY.md" <<SUMEOF
# Quick-start output: SYNTHETIC DEMO

**Functional demonstration on synthetic data. These are NOT benchmark results** and say nothing
about THEIA_E3; the real five-seed results are in results/final/.

- Data: \`data/\` (scripts/make_synthetic_export.py --seed 0), validation report \`validation.json\`
- Runs: \`runs/<model>/<model>/\` (checkpoints best.pt/last.pt, history, threshold, evaluation, scores)
- Tables, figures, numbers: \`final/\` (same code as Workflow C); legacy SVG plots: \`analysis/\`
- Log: \`quickstart.log\`

$(cat "$OUT/final/tables/primary_per_run.md")
SUMEOF
step "Done. Summary: $OUT/SUMMARY.md (SYNTHETIC DEMO - not benchmark results)"
