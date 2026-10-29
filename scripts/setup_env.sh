#!/bin/bash
# PREPARED ONLY: discuss the install/download before running. Independent coursework venv.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
ENV=${ENGR501_ENV:-/scratch/ALLOCATION/USERNAME/engr501/envs/theia_cpu}
if [ -e "$ENV" ]; then
    echo "Refusing to overwrite $ENV" >&2
    exit 1
fi
/usr/bin/python3 -m venv "$ENV"
PIP_CACHE_DIR=/scratch/ALLOCATION/USERNAME/engr501/pip_cache \
    "$ENV/bin/python" -m pip install -r "$REPO/requirements-cpu.txt"
"$ENV/bin/python" -m pip freeze > "$ENV/requirements.lock.txt"
"$ENV/bin/python" -c 'import torch, numpy; print(torch.__version__, numpy.__version__)'
