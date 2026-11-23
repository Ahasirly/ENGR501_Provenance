#!/bin/bash
# Workflow B: full THEIA_E3 reproduction on a Slurm cluster (single entry point).
# How the author ran the pipeline on UBC ARC Sockeye (reference; the main entry point is
# notebooks/reproduce.ipynb). `cluster/run_on_slurm.sh --help` for usage; see cluster/README.md.
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SITE=$REPO/cluster/site.env
NAME=full
STAGES=
DRY=0
SEEDS="42 43 44 45 46"
MODELS="mlp graphsage"
SKIP_MD5=0
ALLOW_DIRTY=0
EXPORT_ROOT_ARG=
EPOCH_CONFIG=core          # core = the archived 10-epoch protocol; pilot = 1 epoch, no test access
REFERENCE_EXPORT=$REPO/results/export/core_14049209/manifest.json

usage() {
    cat <<'EOF'
Usage: cluster/run_on_slurm.sh [options] STAGE[,STAGE...]

Full THEIA_E3 reproduction: export -> 10 training/evaluation jobs -> archive -> tables/figures.
Jobs are asynchronous: run the submitting stages, then later `wait`/`status`, `collect`, `results`.

Stages (in pipeline order):
  check          prerequisites: site config, Slurm, Python env + pinned versions, dump MD5,
                 Orthrus ground-truth hashes, configs, sbatch syntax. Read-only.
  snapshot       freeze the committed source (git archive HEAD) that jobs will run
  export         submit cluster/export.sbatch (read-only SQL export; ~15 min)  [skipped with --export-root]
  verify-export  compare the export's per-file SHA-256 map with the archived export (job 14049209)
  train          submit one train+evaluate job per (model, seed); one afterany chain per model,
                 so at most two training jobs run at once; waits for the export job if needed
  wait           block until every recorded job has left the queue
  status         sacct summary of recorded jobs and run directories
  collect        archive finished runs (engr501.archive) into <state>/archive
  results        regenerate tables/figures from that archive (engr501.results)
                 and compare every number with the committed results/final/numbers.json
  Optional verification stages (no retraining; see docs/REPRODUCIBILITY.md):
  rescore        submit cluster/rescore.sbatch: re-score the committed checkpoints (models/) on the
                 export with the snapshot's code and compare with results/runs (~1 h)
  probe          submit cluster/probe.sbatch: bit-reproducibility probe across processes/threads
  submit         = check,snapshot,export,train            all = submit,wait,verify-export,collect,results

Options:
  --site FILE        site configuration (default cluster/site.env; template cluster/site.env.example)
  --name NAME        campaign name; state in $ENGR501_BASE/repro/NAME (default: full)
  --export-root DIR  reuse an existing validated export instead of running stage `export`
  --seeds "S ..."    seeds (default "42 43 44 45 46"; seed 42 uses configs/core.json)
  --models "M ..."   models (default "mlp graphsage")
  --pilot            use configs/pilot.json (1 epoch, EVALUATE=0: no test windows/labels read)
  --skip-md5         skip hashing the 1.1 GB dump in `check` (the export job always checks it)
  --allow-dirty      allow submission with uncommitted changes (jobs still run the committed HEAD)
  --dry-run          validate and print every command; submit nothing, write no state
  -h, --help         this help
Examples:
  cluster/run_on_slurm.sh --dry-run all
  cluster/run_on_slurm.sh submit            # later: cluster/run_on_slurm.sh wait,verify-export,collect,results
  cluster/run_on_slurm.sh --export-root $ENGR501_BASE/exports/theia_e3/core_14049209 --seeds 42 submit
EOF
}

while [ $# -gt 0 ]; do
    case $1 in
        --site) SITE=$2; shift 2 ;;
        --name) NAME=$2; shift 2 ;;
        --export-root) EXPORT_ROOT_ARG=$2; shift 2 ;;
        --seeds) SEEDS=$2; shift 2 ;;
        --models) MODELS=$2; shift 2 ;;
        --pilot) EPOCH_CONFIG=pilot; shift ;;
        --skip-md5) SKIP_MD5=1; shift ;;
        --allow-dirty) ALLOW_DIRTY=1; shift ;;
        --dry-run) DRY=1; shift ;;
        -h|--help) usage; exit 0 ;;
        -*) echo "unknown option $1" >&2; usage >&2; exit 2 ;;
        *) STAGES=$1; shift ;;
    esac
done
[ -n "$STAGES" ] || { usage >&2; exit 2; }
STAGES=${STAGES//submit/check,snapshot,export,train}
STAGES=${STAGES//all/check,snapshot,export,train,wait,verify-export,collect,results}

die() { echo "ERROR: $*" >&2; exit 1; }
[ -f "$SITE" ] || die "site config $SITE not found (copy cluster/site.env.example)"
set -a
# shellcheck source=/dev/null
source "$SITE"
set +a
for v in ENGR501_BASE ENGR501_ACCOUNT THEIA_DUMP THEIA_DUMP_MD5 ORTHRUS_GT_DIR ENGR501_PG_ENV; do
    [ -n "${!v:-}" ] || die "$v is not set in $SITE"
    case ${!v} in *'<'*'>'*) die "$v still contains a placeholder in $SITE" ;; esac
done
ENGR501_PARTITION=${ENGR501_PARTITION:-skylake}
ENGR501_ENV=${ENGR501_ENV:-$ENGR501_BASE/envs/theia_cpu}
PY=$ENGR501_ENV/bin/python
# Tables/figures need matplotlib, which the experiment environment does not have.
PY_RESULTS=${ENGR501_RESULTS_ENV:-$ENGR501_ENV}/bin/python
STATE_DIR=$ENGR501_BASE/repro/$NAME
STATE=$STATE_DIR/state.env
LOGS=$ENGR501_BASE/logs
[ -f "$STATE" ] && source "$STATE"
[ -n "$EXPORT_ROOT_ARG" ] && EXPORT_ROOT=$EXPORT_ROOT_ARG

log() { echo "[$(date '+%F %T')] $*"; [ "$DRY" = 1 ] || echo "[$(date '+%F %T')] $*" >> "$STATE_DIR/driver.log"; }
setstate() {  # KEY VALUE: persist for later invocations (resumable)
    printf -v "$1" '%s' "$2"
    [ "$DRY" = 1 ] && return 0
    grep -v "^$1=" "$STATE" > "$STATE.tmp" 2>/dev/null || true
    printf '%s=%q\n' "$1" "$2" >> "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
}
submit() {  # prints the job id; in dry-run prints the command and a placeholder id
    if [ "$DRY" = 1 ]; then
        echo "DRY-RUN: $*" >&2
        echo "DRYJOB$RANDOM"
    else
        # Some sites (e.g. Sockeye) refuse submissions from home directories: submit from the
        # campaign state directory on the work filesystem.
        (cd "$STATE_DIR" && "$@") | cut -d';' -f1
    fi
}
config_for() { if [ "$EPOCH_CONFIG" = pilot ]; then echo configs/pilot.json; elif [ "$1" = 42 ]; then echo configs/core.json; else echo "configs/core_seed$1.json"; fi; }
run_key() { echo "${1}_s${2}"; }
recorded_jobs() { local k; for k in $(compgen -v | grep -E '^(EXPORT_JOB|RESCORE_JOB|PROBE_JOB|TRAIN_JOB_(mlp|graphsage)_s[0-9]+)$'); do echo "${!k}"; done; }
[ "$DRY" = 1 ] || mkdir -p "$STATE_DIR" "$LOGS"

stage_check() {
    log "check: site=$SITE base=$ENGR501_BASE account=$ENGR501_ACCOUNT partition=$ENGR501_PARTITION"
    command -v sbatch >/dev/null || die "sbatch not found (run on the cluster login node)"
    [ -x "$PY" ] || die "python env $ENGR501_ENV missing; create it with: python3 -m venv DIR && DIR/bin/pip install -r requirements-cpu.txt"
    PYTHONPATH="$REPO/src" "$PY" -m engr501.envcheck --strict --requirements "$REPO/requirements-cpu.txt" >/dev/null || die "python env does not match requirements-cpu.txt (python -m engr501.envcheck --strict)"
    [ -f "$THEIA_DUMP" ] && [ "$(basename "$THEIA_DUMP")" = theia_e3.dump ] || die "THEIA_DUMP must be an existing file named theia_e3.dump"
    if [ "$SKIP_MD5" = 0 ]; then
        local md5; md5=$(md5sum "$THEIA_DUMP" | cut -d' ' -f1)
        [ "$md5" = "$THEIA_DUMP_MD5" ] || die "dump MD5 $md5 != $THEIA_DUMP_MD5"
        log "check: dump MD5 ok ($md5)"
    fi
    (cd "$ORTHRUS_GT_DIR" && sha256sum -c --quiet "${ENGR501_GT_SHA256:-$REPO/configs/orthrus_gt_theia_e3.sha256}") || die "Orthrus ground truth differs from the archived version"
    [ -f "$ENGR501_PG_ENV" ] || die "ENGR501_PG_ENV $ENGR501_PG_ENV missing"
    grep -q 'pg_up()' "$ENGR501_PG_ENV" && grep -q 'pg_tool()' "$ENGR501_PG_ENV" && grep -q 'pg_down()' "$ENGR501_PG_ENV" \
        || die "ENGR501_PG_ENV must define pg_up, pg_tool and pg_down (cluster/pgdb/README.md)"
    local s m
    for s in $SEEDS; do [ -f "$REPO/$(config_for "$s")" ] || die "missing $(config_for "$s")"; done
    for m in $MODELS; do case $m in mlp|graphsage) ;; *) die "unknown model $m" ;; esac; done
    for f in "$REPO"/cluster/{export,train}.sbatch; do bash -n "$f" || die "syntax error in $f"; done
    if [ -n "${EXPORT_ROOT:-}" ] && [ -z "${EXPORT_JOB:-}" ]; then
        [ -f "$EXPORT_ROOT/validated.json" ] || die "EXPORT_ROOT $EXPORT_ROOT is not a validated export"
    fi
    local dirty; dirty=$(git -C "$REPO" status --porcelain | wc -l)
    if [ "$dirty" != 0 ] && [ "$ALLOW_DIRTY" = 0 ]; then
        [ "$DRY" = 1 ] && log "check: WARNING working tree has $dirty uncommitted changes (submission would refuse)" \
            || die "working tree has $dirty uncommitted changes; commit or pass --allow-dirty"
    fi
    log "check: ok (commit $(git -C "$REPO" rev-parse --short HEAD), dirty lines $dirty)"
}

stage_snapshot() {
    local commit; commit=$(git -C "$REPO" rev-parse HEAD)
    if [ -n "${SOURCE_DIR:-}" ] && [ -d "$SOURCE_DIR" ] && [ "${SOURCE_COMMIT:-}" = "$commit" ]; then
        log "snapshot: reuse $SOURCE_DIR"; return
    fi
    [ -n "${TRAIN_JOB_IDS:-}" ] && die "jobs were already submitted from snapshot ${SOURCE_COMMIT:-?}; use a new --name"
    local dir=$STATE_DIR/source_${commit:0:12}
    log "snapshot: git archive $commit -> $dir"
    if [ "$DRY" = 0 ]; then
        mkdir -p "$dir"
        git -C "$REPO" archive --format=tar HEAD | tar -x -C "$dir"
    fi
    setstate SOURCE_DIR "$dir"; setstate SOURCE_COMMIT "$commit"
    setstate SOURCE_DIRTY_LINES "$(git -C "$REPO" status --porcelain | wc -l)"
}

common_env() { echo "ENGR501_BASE=$ENGR501_BASE ENGR501_ENV=$ENGR501_ENV REPO=$SOURCE_DIR REPO_COMMIT=$SOURCE_COMMIT REPO_DIRTY=0"; }

stage_export() {
    if [ -n "${EXPORT_ROOT:-}" ]; then log "export: using existing $EXPORT_ROOT"; setstate EXPORT_ROOT "$EXPORT_ROOT"; return; fi
    if [ -n "${EXPORT_JOB:-}" ]; then log "export: already submitted (job $EXPORT_JOB)"; return; fi
    local job
    job=$(submit env $(common_env) THEIA_DUMP="$THEIA_DUMP" THEIA_DUMP_MD5="$THEIA_DUMP_MD5" \
        ORTHRUS_GT_DIR="$ORTHRUS_GT_DIR" ENGR501_PG_ENV="$ENGR501_PG_ENV" \
        EXPORT_CONFIG=configs/export_core.json EXPORT_NAME="core_$NAME" \
        sbatch --parsable --account="$ENGR501_ACCOUNT" --partition="$ENGR501_PARTITION" --output="$LOGS/export.%j.log" \
        --export=ALL "$SOURCE_DIR/cluster/export.sbatch")
    setstate EXPORT_JOB "$job"
    setstate EXPORT_ROOT "$ENGR501_BASE/exports/theia_e3/core_${NAME}_$job"
    log "export: submitted job $job -> $EXPORT_ROOT"
}

stage_train() {
    [ -n "${EXPORT_ROOT:-}" ] || die "no export: run stage export or pass --export-root"
    local m s key cfg job dep prev evaluate=1 ids=${TRAIN_JOB_IDS:-}
    [ "$EPOCH_CONFIG" = pilot ] && evaluate=0
    for m in $MODELS; do
        prev=
        for s in $SEEDS; do
            key=$(run_key "$m" "$s"); cfg=$(config_for "$s")
            local jv=TRAIN_JOB_$key
            if [ -n "${!jv:-}" ]; then log "train: $key already submitted (job ${!jv})"; prev=${!jv}; continue; fi
            dep=
            [ -n "${EXPORT_JOB:-}" ] && dep="afterok:$EXPORT_JOB"
            [ -n "$prev" ] && dep="${dep:+$dep,}afterany:$prev"
            job=$(submit env $(common_env) EXPORT_ROOT="$EXPORT_ROOT" MODEL="$m" CONFIG="$cfg" \
                RUN_NAME="${EPOCH_CONFIG}_s${s}_$m" EVALUATE=$evaluate \
                sbatch --parsable --account="$ENGR501_ACCOUNT" --partition="$ENGR501_PARTITION" --output="$LOGS/train.%j.log" \
                ${dep:+--dependency=$dep} --export=ALL "$SOURCE_DIR/cluster/train.sbatch")
            setstate "$jv" "$job"
            setstate "RUN_DIR_$key" "$ENGR501_BASE/runs/${EPOCH_CONFIG}_s${s}_${m}_$job"
            ids="${ids:+$ids }$job"
            log "train: $key seed=$s config=$cfg job=$job dependency=${dep:-none}"
            prev=$job
        done
    done
    setstate TRAIN_JOB_IDS "$ids"
    setstate EPOCH_CONFIG "$EPOCH_CONFIG"
}

stage_wait() {
    local jobs; jobs=$(recorded_jobs | tr '\n' ',' | sed 's/,$//')
    [ -n "$jobs" ] || die "no recorded jobs"
    [ "$DRY" = 1 ] && { log "wait: would poll squeue for $jobs"; return; }
    log "wait: polling squeue for $jobs"
    while squeue -h -j "$jobs" 2>/dev/null | grep -q .; do sleep 120; done
    log "wait: all jobs left the queue"
    stage_status
}

stage_status() {
    local jobs; jobs=$(recorded_jobs | tr '\n' ',' | sed 's/,$//')
    [ -n "$jobs" ] || { log "status: no recorded jobs"; return; }
    [ "$DRY" = 1 ] && { log "status: would run sacct -j $jobs"; return; }
    sacct -X -n -j "$jobs" -o JobID,JobName%16,State%12,ExitCode,Elapsed,NodeList%10 | tee -a "$STATE_DIR/driver.log"
    local k
    for k in $(compgen -v | grep '^RUN_DIR_'); do
        local d=${!k} m=${k#RUN_DIR_}; m=${m%_s*}
        if [ -f "$d/$m/evaluation.json" ]; then echo "  ${k#RUN_DIR_}: evaluated ($d)";
        elif [ -f "$d/$m/last.pt" ]; then echo "  ${k#RUN_DIR_}: trained/partial, no evaluation ($d) - resume with RESUME_DIR=$d";
        else echo "  ${k#RUN_DIR_}: no output yet ($d)"; fi
    done
}

stage_verify_export() {
    [ -n "${EXPORT_ROOT:-}" ] || die "no export recorded"
    log "verify-export: $EXPORT_ROOT vs archived reference"
    if [ "$DRY" = 1 ]; then echo "DRY-RUN: $PY -m engr501.compare export --reference $REFERENCE_EXPORT --candidate $EXPORT_ROOT"; return; fi
    PYTHONPATH="$REPO/src" "$PY" -m engr501.compare export --reference "$REFERENCE_EXPORT" --candidate "$EXPORT_ROOT" \
        --out "$STATE_DIR/export_comparison.json" | tee -a "$STATE_DIR/driver.log"
}

stage_collect() {
    local archive=$STATE_DIR/archive m s key
    for m in $MODELS; do for s in $SEEDS; do
        key=$(run_key "$m" "$s"); local rv=RUN_DIR_$key
        [ -n "${!rv:-}" ] || die "no run recorded for $key"
        if [ -d "$archive/runs/$key" ]; then log "collect: $key already archived"; continue; fi
        if [ "$DRY" = 1 ]; then echo "DRY-RUN: $PY -m engr501.archive --job-root ${!rv} --model $m --archive $archive --models $archive/models"; continue; fi
        [ -f "${!rv}/$m/evaluation.json" ] || die "$key not evaluated (${!rv}); see stage status"
        PYTHONPATH="$REPO/src" "$PY" -m engr501.archive --job-root "${!rv}" --model "$m" --archive "$archive" --models "$archive/models" \
            | tee -a "$STATE_DIR/driver.log"
    done; done
}

stage_results() {
    local archive=$STATE_DIR/archive
    "$PY_RESULTS" -c 'import matplotlib, numpy' 2>/dev/null || [ "$DRY" = 1 ] \
        || die "ENGR501_RESULTS_ENV needs numpy+matplotlib (python3 -m venv DIR && DIR/bin/pip install -r requirements.txt)"
    local cmd=(env PYTHONPATH="$REPO/src" "$PY_RESULTS" -m engr501.results --archive "$archive" --out "$archive/final"
               --compare "$REPO/results/final/numbers.json")
    if [ "$DRY" = 1 ]; then echo "DRY-RUN: ${cmd[*]}"; return; fi
    "${cmd[@]}" | tee -a "$STATE_DIR/driver.log"
}

stage_rescore() {
    [ -n "${EXPORT_ROOT:-}" ] || die "rescore needs --export-root (the export the archived runs used)"
    local job
    job=$(submit env $(common_env) EXPORT_ROOT="$EXPORT_ROOT" OUT="$STATE_DIR/rescore" \
        sbatch --parsable --account="$ENGR501_ACCOUNT" --partition="$ENGR501_PARTITION" --output="$LOGS/rescore.%j.log" \
        ${EXPORT_JOB:+--dependency=afterok:$EXPORT_JOB} --export=ALL "$SOURCE_DIR/cluster/rescore.sbatch")
    setstate RESCORE_JOB "$job"; log "rescore: submitted job $job -> $STATE_DIR/rescore.json"
}

stage_probe() {
    [ -n "${EXPORT_ROOT:-}" ] || die "probe needs --export-root"
    local job dep=${PROBE_AFTER:-}
    job=$(submit env $(common_env) EXPORT_ROOT="$EXPORT_ROOT" OUT="$STATE_DIR/probe" \
        sbatch --parsable --account="$ENGR501_ACCOUNT" --partition="$ENGR501_PARTITION" --output="$LOGS/probe.%j.log" \
        ${dep:+--dependency=afterany:$dep} --export=ALL "$SOURCE_DIR/cluster/probe.sbatch")
    setstate PROBE_JOB "$job"; log "probe: submitted job $job -> $STATE_DIR/probe/summary.txt"
}

IFS=',' read -r -a STAGE_LIST <<< "$STAGES"
[ "$DRY" = 1 ] && log "DRY RUN: nothing will be submitted or written (state dir would be $STATE_DIR)"
for stage in "${STAGE_LIST[@]}"; do
    case $stage in
        check) stage_check ;;
        snapshot) stage_snapshot ;;
        export) [ -n "${SOURCE_DIR:-}" ] || stage_snapshot; stage_export ;;
        verify-export) stage_verify_export ;;
        train) [ -n "${SOURCE_DIR:-}" ] || stage_snapshot; stage_train ;;
        wait) stage_wait ;;
        status) stage_status ;;
        collect) stage_collect ;;
        results) stage_results ;;
        rescore) [ -n "${SOURCE_DIR:-}" ] || stage_snapshot; stage_rescore ;;
        probe) [ -n "${SOURCE_DIR:-}" ] || stage_snapshot; stage_probe ;;
        *) die "unknown stage $stage (see --help)" ;;
    esac
done
log "done: stages $STAGES (state: $STATE)"
