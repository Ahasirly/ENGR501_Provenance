#!/bin/bash
# Build report/main.pdf and presentation/slides.pdf with pdflatex + bibtex.
# Numbers and figures come from results/final/ (run scripts/reproduce_results.py first).
# Usage: scripts/build_docs.sh [report|slides|all]   (default all). Build files go to */build/.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
WHAT=${1:-all}
CVMFS_TEX=/cvmfs/soft.computecanada.ca/gentoo/2023/x86-64-v3/usr/bin
if ! command -v pdflatex >/dev/null && [ -x "$CVMFS_TEX/pdflatex" ]; then export PATH=$CVMFS_TEX:$PATH; fi
command -v pdflatex >/dev/null || { echo "pdflatex not found (install TeX Live)" >&2; exit 1; }
[ -f "$REPO/results/final/numbers.tex" ] || { echo "results/final/numbers.tex missing: run scripts/reproduce_results.py" >&2; exit 1; }
build() {  # dir main
    local dir=$REPO/$1 main=$2
    mkdir -p "$dir/build"
    (cd "$dir" && pdflatex -interaction=nonstopmode -halt-on-error -output-directory=build "$main.tex" > build/pass1.log \
        || { tail -40 build/pass1.log; exit 1; })
    if grep -q '\\bibdata' "$dir/build/$main.aux"; then
        (cd "$dir" && BIBINPUTS=.: BSTINPUTS=.: bibtex "build/$main" > build/bibtex.log || { cat build/bibtex.log; exit 1; })
    fi
    for pass in 2 3; do
        (cd "$dir" && pdflatex -interaction=nonstopmode -halt-on-error -output-directory=build "$main.tex" > "build/pass$pass.log" \
            || { tail -40 "build/pass$pass.log"; exit 1; })
    done
    if grep -E "LaTeX Warning: (Reference|Citation).*undefined|There were undefined" "$dir/build/$main.log"; then
        echo "undefined references in $main" >&2; exit 1
    fi
    cp "$dir/build/$main.pdf" "$dir/$main.pdf"
    echo "built $1/$main.pdf ($(pdfinfo "$dir/$main.pdf" 2>/dev/null | grep Pages || echo '? pages'))"
}
case $WHAT in
    report) build report main ;;
    slides) build presentation slides ;;
    all) build report main; build presentation slides ;;
    *) echo "usage: $0 [report|slides|all]" >&2; exit 2 ;;
esac
