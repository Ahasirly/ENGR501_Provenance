#!/bin/bash
# Create an isolated Python virtual environment with pinned dependencies.
# Usage: scripts/setup_env.sh [--kind full|experiment|results] [--python python3] ENV_DIR
#   full        torch + numpy + matplotlib (requirements.txt): quick start, tests, figures
#   experiment  torch + numpy (requirements-cpu.txt): the environment of the archived Slurm jobs
#   results     numpy + matplotlib (requirements-results.txt): results-only workflow
# Never modifies an existing directory. Writes ENV_DIR/requirements.lock.txt (pip freeze).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
KIND=full
PYTHON=${PYTHON:-python3}
while [ $# -gt 1 ]; do
    case $1 in
        --kind) KIND=$2; shift 2 ;;
        --python) PYTHON=$2; shift 2 ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
done
ENV=${1:?usage: scripts/setup_env.sh [--kind full|experiment|results] ENV_DIR}
case $KIND in
    full) REQ=$REPO/requirements.txt ;;
    experiment) REQ=$REPO/requirements-cpu.txt ;;
    results) REQ=$REPO/requirements-results.txt ;;
    *) echo "unknown kind $KIND" >&2; exit 2 ;;
esac
[ -e "$ENV" ] && { echo "Refusing to overwrite existing $ENV" >&2; exit 1; }
"$PYTHON" -c 'import sys; v=sys.version_info[:2]; sys.exit(0 if (3,9)<=v<=(3,12) else "Python 3.9-3.12 required, found %d.%d" % v)'
"$PYTHON" -m venv "$ENV"
"$ENV/bin/python" -m pip install --quiet --upgrade pip
if [ "$(uname -s)" = Darwin ] && [ "$KIND" != results ]; then
    # No +cpu wheels on macOS: install the same torch release from PyPI.
    grep -v -e '^--extra-index-url' -e '^torch==' "$REQ" > "$ENV/requirements.macos.txt"
    echo "torch==2.5.1" >> "$ENV/requirements.macos.txt"
    REQ=$ENV/requirements.macos.txt
fi
"$ENV/bin/python" -m pip install --quiet -r "$REQ"
"$ENV/bin/python" -m pip freeze > "$ENV/requirements.lock.txt"
NO_TORCH=; [ "$KIND" = results ] && NO_TORCH=--no-torch
"$ENV/bin/python" "$REPO/scripts/check_env.py" --strict --requirements "$REQ" $NO_TORCH > "$ENV/check_env.json"
echo "Environment ready: $ENV ($KIND); check: $ENV/check_env.json"
