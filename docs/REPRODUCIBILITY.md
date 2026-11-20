# Reproducibility guide

Three independent workflows. Each section lists the exact commands, what they produce, how long
they take on measured runs, and how to check the result. Design and protocol: [EXPERIMENTS.md](EXPERIMENTS.md).
Results: [RESULTS.md](RESULTS.md). Status of every check: [SUBMISSION_CHECKLIST.md](../SUBMISSION_CHECKLIST.md).

| Workflow | Reproduces | Needs | Time (measured) |
|---|---|---|---|
| **A. Quick start** (`scripts/quickstart.sh`) | the complete pipeline on a small deterministic **synthetic** export: env, data, validation, features, graphs, training of both models, calibration, evaluation, metrics, plots, tests | Linux x86-64 (or macOS, untested), Python 3.9–3.12, internet for `pip` | ≈ 3 min for the pipeline plus the `pip` install (16.7 min in total from a fresh clone on Sockeye scratch, of which 13.5 min was `pip install`) |
| **B. Full THEIA_E3** (`scripts/reproduce_full.sh`) | the archived experiment from the database dump: export, 10 training/evaluation jobs, archive, tables, figures | Slurm cluster, the PIDSMaker THEIA_E3 dump and Orthrus labels, Apptainer/PostgreSQL helper | ≈ 15 min export + ≈ 2 × 3.4 h of chained jobs |
| **C. Results only** (`scripts/reproduce_results.py`) | every reported table, figure and number from the committed archive | Python with numpy + matplotlib | ≈ 2 min |

Synthetic outputs of workflow A are labelled **SYNTHETIC DEMO** everywhere. They are functional
demonstrations, not benchmark results, and say nothing about THEIA_E3.

## 1. Platforms, Python and dependencies

- **Verified:** Linux x86-64 (Rocky Linux 9, UBC ARC Sockeye login and `skylake` compute nodes),
  CPython 3.9.25, CPU only. All archived jobs ran there.
- **Supported by the pins** (all pinned wheels exist): CPython 3.9–3.12 on Linux x86-64.
  `scripts/check_env.py` refuses other Python versions.
- **macOS:** `scripts/setup_env.sh` installs `torch==2.5.1` from PyPI instead of the `+cpu` wheel.
  This path has **not** been tested.
- **Windows:** the shell scripts need bash; use WSL2 (untested).
- No GPU is used or required. Training uses `torch.use_deterministic_algorithms(True)`.

| File | Contents | Used by |
|---|---|---|
| `requirements.txt` | `torch==2.5.1+cpu`, `numpy==1.26.4`, `matplotlib==3.9.4` (+ the PyTorch CPU index) | workflows A, C, tests |
| `requirements-cpu.txt` | `torch==2.5.1+cpu`, `numpy==1.26.4` | the experiment environment of every archived Slurm job |
| `requirements-results.txt` | `numpy==1.26.4`, `matplotlib==3.9.4` | workflow C without PyTorch |
| `requirements-lock.txt` | `pip freeze` of a verified clean install of `requirements.txt` (Python 3.9.25, Linux, 2026-11-19) | exact transitive versions |
| `results/runs/*/environment.lock.txt` | `pip freeze` inside each archived job | provenance of the archived runs |

```bash
scripts/setup_env.sh --kind full .venv-engr501          # torch + numpy + matplotlib
scripts/setup_env.sh --kind experiment ENV_DIR           # as the archived Slurm jobs
scripts/setup_env.sh --kind results ENV_DIR              # numpy + matplotlib only
.venv-engr501/bin/python scripts/check_env.py --strict   # versions + PyTorch API checks (JSON report)
```

`setup_env.sh` never touches an existing directory, writes `ENV_DIR/requirements.lock.txt` and
`ENV_DIR/check_env.json`, and fails if the installed versions differ from the pins.

## 2. Data

### 2.1 Source and access

The THEIA_E3 provenance data come from the DARPA Transparent Computing (TC) Engagement 3 release.
This project uses the PostgreSQL dump distributed by **PIDSMaker** (Apache-2.0,
<https://github.com/ubc-provenance/PIDSMaker>), not the raw TC files. The dump and the ground truth
are **not redistributed here**. To obtain them legitimately:

1. Clone PIDSMaker (the archived experiment read its ground truth at commit `438a05a7`).
2. Follow PIDSMaker's `docs/ten-minute-install.md`: create a Google OAuth access token as described
   there and run `./download_datasets.sh theia_e3 <ACCESS_TOKEN>`, which downloads `data/theia_e3.dump`.
   Alternatively, build the database from the official DARPA TC files following PIDSMaker's
   `docs/create-db-from-scratch.md`.
3. Ground truth: `PIDSMaker/Ground_Truth/orthrus/E3-THEIA/` (Orthrus node labels).

Never commit the access token. The dump is used read-only.

| Required file | Expected checksum |
|---|---|
| `theia_e3.dump` (1,124,934,008 bytes) | MD5 `ec1448a25269b0b903c1cfdf182c42c1` |
| `node_Browser_Extension_Drakon_Dropper.csv` | SHA-256 `3744eb81…cb91250` (full: `configs/orthrus_gt_theia_e3.sha256`) |
| `node_Firefox_Backdoor_Drakon_In_Memory.csv` | SHA-256 `290da59a…62ca6` (full: `configs/orthrus_gt_theia_e3.sha256`) |

```bash
md5sum /path/to/theia_e3.dump
(cd /path/to/PIDSMaker/Ground_Truth/orthrus/E3-THEIA && sha256sum -c /path/to/repo/configs/orthrus_gt_theia_e3.sha256)
```

### 2.2 Export schema (version 1)

`tools/export_theia/export.py` turns the database into a directory of CSV files; the loader
(`src/engr501/data.py`) accepts nothing else. Synthetic exports use the same schema.

| File | Columns | Notes |
|---|---|---|
| `manifest.json` | — | `schema_version: 1`, `dataset: THEIA_E3` (schema identifier), `window_minutes: 15`, `purpose`, `dump_md5`, `repo_commit_base`, export script and query hashes, row/event counts, **SHA-256 of every CSV** |
| `nodes.csv` | `node_uuid,node_type,path,cmd,src_addr,src_port,dst_addr,dst_port` | final-state attributes of every node touched by a selected window; `node_type` ∈ subject/file/netflow |
| `windows.csv` | `window_id,t_start,t_end,split` | aligned 15-min windows, ns timestamps, `window_id = t_start // 900e9`; split from the America/New_York calendar |
| `events/<window_id>.csv` | `src_uuid,dst_uuid,event_type,timestamp,count` | one row per (src, dst, operation) in the window: earliest timestamp and multiplicity; header-only if the window is empty |
| `labels.csv` | `node_uuid,label,label_source,attack_id` | Orthrus positives only; opened **only** by `experiment evaluate` |
| `validated.json` | — | event totals per split after full loader validation |
| `sql/*.sql` | — | exact read-only queries (`SET default_transaction_read_only=on`) |

The loader fails on any checksum mismatch, misaligned or overlapping window, window outside the
frozen split, event outside its window, unknown operation, non-positive count or dangling endpoint.

**Splits** (frozen in `engr501.data.calendar_split`): train 2018-04-02..04-08 (events only on
04-03..04-05), validation 04-09, test 04-10/04-12/04-13; 04-11 is rejected.
**Features:** 355-d stateless hashed tokens, see [EXPERIMENTS.md](EXPERIMENTS.md#models-identical-except-for-graph-access).
**Labels:** Orthrus node membership; all other evaluated test nodes are negative.

## 3. Workflow A: quick local reproduction (synthetic)

```bash
git clone <this repository> engr501 && cd engr501
scripts/quickstart.sh                 # creates .venv-engr501, runs everything, writes outputs/quickstart/
# options: --venv DIR  --out DIR  --python python3.11  --skip-install (reuse venv)  --skip-tests
```

What it does (each step stops the script on failure; full log in `outputs/quickstart/quickstart.log`):

| Step | Command inside the script | Output |
|---|---|---|
| 1–3 | `scripts/setup_env.sh --kind full`, `scripts/check_env.py --strict` | `.venv-engr501/`, `check_env.json` |
| 4 | `scripts/make_synthetic_export.py --seed 0` (deterministic; same seed ⇒ identical bytes) | `data/` (90 nodes, 31 windows, 6,072 events, 3 positives) |
| 5–7 | `scripts/validate_export.py`: schema, hashes, windows, multiplicities, 355-d features, row-normalised loop-free adjacency | `validation.json` |
| 8 | `python -m engr501.experiment train` for MLP and GraphSAGE (`configs/quickstart.json`: 20 epochs, 256-group batches) with `ENGR501_ALLOW_LOCAL=1` | `runs/<model>/<model>/{best.pt,last.pt,history.jsonl,metadata.json}` |
| 9–10 | `python -m engr501.experiment evaluate`: `max_val_loss` threshold from benign validation, saved before test scoring; strict `>` | `threshold.json`, `evaluation.json`, `{val,test}_scores.csv` |
| 11 | `scripts/collect_run.py`, `scripts/reproduce_results.py --label "SYNTHETIC DEMO"`, `scripts/analyze_runs.py`, `scripts/compare_runs.py` | `archive/`, `final/{tables,figures,numbers.json}`, `analysis/*.svg` |
| — | retrain both models and compare weights bit for bit | log line `repeated training identical = True` |
| 12 | `python -m unittest discover -s tests` | test summary |

Expected tree:

```
outputs/quickstart/
  SUMMARY.md  quickstart.log  check_env.json  validation.json
  data/        manifest.json nodes.csv windows.csv labels.csv events/*.csv README.txt
  runs/{mlp,graphsage}/<model>/  config.json metadata.json history.jsonl best.pt last.pt
                                 threshold.json evaluation.json val_scores.csv test_scores.csv
  archive/runs/<model>_s42/  archive/models/<model>_s42/best.pt
  final/  README.md numbers.json numbers.tex provenance.json tables/ figures/
  analysis/  summary.md loss_curves.svg pr_curves.svg score_hist_*.svg comparison.csv
  repeat/{mlp,graphsage}/
```

Training outside Slurm requires the explicit opt-in `ENGR501_ALLOW_LOCAL=1`; without it
`experiment train` refuses, so full-size training is not started on a login node by accident.

## 4. Workflow B: full THEIA_E3 reproduction (Slurm)

### 4.1 Prerequisites

- A Slurm cluster with CPU nodes (8 cores, 48 GB per job), `sbatch`/`squeue`/`sacct`, and a shared
  work filesystem. Sockeye refuses `sbatch` from `/arc/home`; the driver submits from its state
  directory under `ENGR501_BASE`.
- The experiment environment: `scripts/setup_env.sh --kind experiment $ENGR501_BASE/envs/theia_cpu`
  and a results environment (`--kind results` or `--kind full`) for the last stage.
- The dump and ground truth (section 2.1).
- A **PostgreSQL helper**: a shell file that, inside a job, defines `pg_up DB` (start a job-local
  PostgreSQL and restore `<dump dir>/DB.dump`), `pg_tool CMD...` (run a client such as `psql`) and
  `pg_down`. The archived exports used the approved Sockeye helper (`pg_env.sh`: PostgreSQL 17 in
  Apptainer, data in node-local `$TMPDIR`, Unix socket only, `pg_restore -j $SLURM_CPUS_PER_TASK`).
  [`tools/pgdb/pg_env_template.sh`](../tools/pgdb/pg_env_template.sh) implements the same interface
  for other sites (**untested**); see [`tools/pgdb/README.md`](../tools/pgdb/README.md).
- `git` on the submitting host (compute nodes do not need it).

### 4.2 Site configuration

```bash
cp configs/site/site.env.example configs/site/site.env   # gitignored; edit every value
```

| Variable | Meaning |
|---|---|
| `ENGR501_BASE` | work root; the workflow creates `exports/ runs/ logs/ export_jobs/ repro/ verification/` below it |
| `ENGR501_ACCOUNT`, `ENGR501_PARTITION` | Slurm account and CPU partition (archived: `skylake`) |
| `ENGR501_ENV` | experiment environment (`requirements-cpu.txt`) |
| `ENGR501_RESULTS_ENV` | environment with numpy + matplotlib for stage `results` |
| `THEIA_DUMP`, `THEIA_DUMP_MD5` | dump path (basename `theia_e3.dump`) and expected MD5 |
| `ORTHRUS_GT_DIR` | `.../Ground_Truth/orthrus/E3-THEIA` |
| `ENGR501_PG_ENV` | PostgreSQL helper (4.1) |

No credentials are needed.

### 4.3 One entry point

```bash
scripts/reproduce_full.sh --help
scripts/reproduce_full.sh --dry-run all                  # validates everything, prints every sbatch/command, submits nothing
scripts/reproduce_full.sh submit                         # check, snapshot, export, train  (returns immediately)
scripts/reproduce_full.sh status                         # sacct table + per-run state
scripts/reproduce_full.sh wait,verify-export,collect,results   # after the jobs finish
```

| Stage | What happens | Fails if |
|---|---|---|
| `check` | site variables (no placeholders), `sbatch`, experiment env (`check_env.py --strict` vs `requirements-cpu.txt`), dump name and MD5 (`--skip-md5` to skip), ground-truth SHA-256, helper defines `pg_up/pg_tool/pg_down`, configs for all seeds, `bash -n` of the batch scripts, clean working tree | anything missing or different |
| `snapshot` | `git archive HEAD` into `$ENGR501_BASE/repro/<name>/source_<commit>`; **jobs run this snapshot**, so the recorded commit is exactly the code that ran, even if the working tree changes while jobs wait | uncommitted changes (unless `--allow-dirty`; the snapshot still contains HEAD only) |
| `export` | `sbatch slurm/export.sbatch` → `$ENGR501_BASE/exports/theia_e3/core_<name>_<job>/` | MD5 mismatch, SQL error, validation error |
| `verify-export` | `scripts/compare_exports.py`: per-file SHA-256 map vs `results/export/core_14049209/manifest.json` | any data file differs |
| `train` | 10 × `sbatch slurm/train.sbatch` (one model and seed per job: in-job tests, training, single test evaluation); `afterok` on the export job; one `afterany` chain per model, so at most two training jobs run at once | tests fail in the job, non-finite loss |
| `wait` / `status` | poll `squeue` / report `sacct` and run directories | — |
| `collect` | `scripts/collect_run.py` per run → `$ENGR501_BASE/repro/<name>/archive/` (records, verified checkpoints, lossless score files) | run not evaluated, checkpoint hash mismatch |
| `results` | `scripts/reproduce_results.py` on that archive, `--compare results/final/numbers.json` | integrity/consistency error; any regenerated number differs (exit 1) |
| `rescore` (optional) | `slurm/rescore.sbatch`: re-score the committed checkpoints with the snapshot code | any score/threshold/metric differs |
| `probe` (optional) | `slurm/probe.sbatch`: determinism probe (section 7) | — (diagnostic) |

State (job IDs, paths, snapshot commit) is kept in `$ENGR501_BASE/repro/<name>/state.env`; rerunning a
stage skips work already recorded, so the driver can be resumed after a disconnect. Use
`--name` for independent campaigns, `--export-root DIR` to reuse a validated export,
`--seeds "42"`/`--models "mlp"` for subsets, and `--pilot` for 1-epoch runs that never read test data.

Equivalent manual submission (what the driver runs; variables from `site.env`):

```bash
set -a; source configs/site/site.env; set +a
SRC=$ENGR501_BASE/repro/manual/source; mkdir -p "$SRC"; git archive HEAD | tar -x -C "$SRC"
cd "$ENGR501_BASE"; C=$(git -C "$OLDPWD" rev-parse HEAD)
EXPORT_JOB=$(env REPO=$SRC REPO_COMMIT=$C EXPORT_CONFIG=configs/export_core.json EXPORT_NAME=core \
  sbatch --parsable --account=$ENGR501_ACCOUNT --output=$ENGR501_BASE/logs/export.%j.log --export=ALL $SRC/slurm/export.sbatch)
EXPORT=$ENGR501_BASE/exports/theia_e3/core_$EXPORT_JOB
for m in mlp graphsage; do prev=
  for s in 42 43 44 45 46; do cfg=configs/core_seed$s.json; [ $s = 42 ] && cfg=configs/core.json
    dep=afterok:$EXPORT_JOB${prev:+,afterany:$prev}
    prev=$(env REPO=$SRC REPO_COMMIT=$C REPO_DIRTY=0 EXPORT_ROOT=$EXPORT MODEL=$m CONFIG=$cfg RUN_NAME=core_s${s}_$m EVALUATE=1 \
      sbatch --parsable --account=$ENGR501_ACCOUNT --output=$ENGR501_BASE/logs/train.%j.log --dependency=$dep --export=ALL $SRC/slurm/train.sbatch)
  done
done
```

Monitoring: `squeue -u $USER`, `sacct -j <jobs> -X -o JobID,JobName,State,Elapsed,MaxRSS`, and the
logs `$ENGR501_BASE/logs/{export,train}.<job>.log` (a progress line every 50 windows, one line per
epoch with train/val loss).

### 4.4 Outputs of one training job

```
$ENGR501_BASE/runs/core_s<seed>_<model>_<job>/
  code/ (source snapshot)  batch_script.sh  repo_commit.txt  repo_status.txt  node.txt
  environment.lock.txt  tests.log  <model>.train.log  <model>.evaluate.log
  <model>/ config.json metadata.json history.jsonl best.pt last.pt
           threshold.json evaluation.json evaluation.started val_scores.csv test_scores.csv
```

`metadata.json` records the export manifest SHA-256, SHA-256 of every source file, parameter
count, PyTorch/Python versions, Slurm job, wall time and peak RSS; `history.jsonl` records
per-epoch and per-window losses. A run directory can never be overwritten; evaluation verifies
code, export and checkpoint hashes and refuses a second test evaluation.

### 4.5 Measured durations and resources

| Job | Measured | Requested |
|---|---|---|
| Export (restore 110 s, 5 queries 264 s, split 106 s, finalize 144 s) | 10.7 min (job 14119891), 13.8 min (job 14049209) | 8 CPU, 48 GB, 4 h |
| MLP, 10 epochs + evaluation | 34–37 min per job (≈ 2.6 min/epoch), peak RSS 1.2 GiB | 8 CPU, 48 GB, 6 h |
| GraphSAGE, 10 epochs + evaluation | 44–46 min per job (≈ 3.3 min/epoch), peak RSS 1.3 GiB | 8 CPU, 48 GB, 6 h |
| Re-score 10 checkpoints (`rescore`) | 31.7 min (job 14119886), ≈ 3 min per run | 8 CPU, 48 GB, 3 h |
| Two chains of five jobs | ≈ 3.1 h (MLP) and 3.8 h (GraphSAGE) wall time when not queued | — |

Disk: the export is 734 MB (events) and each run directory about 45 MB (score CSVs dominate).

### 4.6 Provenance of the archived experiment

| Run | Slurm job | Source commit | Config | Export |
|---|---|---|---|---|
| MLP / GraphSAGE seed 42 | 14049272 / 14049273 | `a8522df` | `configs/core.json` | job 14049209, manifest `7b7ed55d…` |
| MLP seeds 43–46 | 14049480–14049483 | `1b69cc2` (its `src/` is identical to `a8522df`) | `configs/core_seed4{3..6}.json` | same |
| GraphSAGE seeds 43–46 | 14049484–14049487 | `1b69cc2` | same | same |

Per-run details (commit, config hash, checkpoint hash, source hashes, environment lock, tests log)
are in `results/runs/<model>_s<seed>/run.json` and `metadata.json`. The export was produced at
commit `ee6b55a` (`manifest.json: repo_commit_base`) from the dump with MD5 `ec1448a2…`.

The current HEAD differs from those commits only by tooling and documentation, plus one guard in
`experiment.train` (`ENGR501_ALLOW_LOCAL`); the training and evaluation computation is unchanged,
which sections 6 and 7 verify.

## 5. Workflow C: results only (no training, no dataset)

```bash
scripts/setup_env.sh --kind results .venv-results        # or reuse .venv-engr501
.venv-results/bin/python scripts/reproduce_results.py --compare results/final/numbers.json
```

Defaults: archive `results/` (reads `results/runs/*`), output `results/final/`, export manifest
`results/export/core_14049209/manifest.json`, node context `results/diagnostics/`. The script:

1. verifies every archived file against the SHA-256 list in its `run.json`, and that all runs share
   the export and the configuration except the seed;
2. recomputes, from the archived scores, the `max_val_loss` threshold and TP/FP/precision/recall/
   F1/PR-AUC and **requires exact equality** with each archived `threshold.json`/`evaluation.json`;
3. derives every table, figure and number; nothing is hard-coded;
4. with `--compare`, exits 1 if any regenerated number differs from the committed `numbers.json`.

The archive keeps node scores as gzip-compressed `.npy` float32 arrays sorted by score. The scores
were produced as float32, so this is lossless (checked when archiving); node UUIDs are dropped.
Statements that need node identities (which node sets each threshold, what the alerts are) come
from `results/diagnostics/threshold_nodes.json`, written by `scripts/node_context.py` from the
original score CSVs and the export (their SHA-256 are recorded in that file and in `run.json`).

### Every table and figure

| Item | File (in `results/final/`) | Derived from |
|---|---|---|
| Five-seed summary | `tables/seed_summary.*` | all `results/runs/*` |
| Paired GraphSAGE − MLP, win counts | `tables/paired.*` | same |
| Primary protocol per run | `tables/primary_per_run.*` | archived scores + `threshold.json`/`evaluation.json` (checked equal) |
| Ranking metrics per run | `tables/ranking_per_run.*` | archived test scores and labels |
| Benign-quantile grid | `tables/threshold_sensitivity.*` | archived val/test scores |
| Calibration | `tables/calibration.*`, `figures/fig_calibration.*` | archived scores |
| Training cost | `tables/training_per_run.*` | `metadata.json`, `history.jsonl` |
| Dataset statistics | `tables/dataset.*` | `evaluation.json`, `history.jsonl`, export manifest |
| Paired seeds figure | `figures/fig_paired_seeds.*` | per-run metrics above |
| Loss curves | `figures/fig_loss_curves.*` | `history.jsonl` |
| PR curves | `figures/fig_pr_curves.*` | archived test scores |
| Threshold sensitivity | `figures/fig_threshold_sensitivity.*` | archived scores |
| Every number in the report and slides | `numbers.json` (raw), `numbers.tex` (`\res{key}` macros) | all of the above, plus `results/diagnostics/*.json` |
| Architecture diagrams | `report/figures/architecture.tex` (TikZ), README (Mermaid) | — (drawn) |

`results/final/provenance.json` lists the generator hash, package versions, the hash of every
input `run.json`, run IDs, Slurm jobs, commits and the hash of every generated table.

The report (`report/main.tex`) and the slides (`presentation/slides.tex`) read numbers only through
`\res{key}` and figures only from `results/final/figures/`; rebuilding them after workflow C
therefore propagates any change (section 9).

## 6. Verifying manifests, hashes and the archive

```bash
# Is a local export the archived one? (its manifest hash; the CSVs themselves are not redistributed)
(cd $EXPORT && sha256sum -c $REPO/results/export/core_14049209/manifest.json.sha256)
# Every CSV of a local export against its own manifest (the loader also does this on every use):
python scripts/validate_export.py --data $EXPORT --max-windows 5
# A local export against the archived one (all 675 files):
python scripts/compare_exports.py --reference results/export/core_14049209/manifest.json --candidate $EXPORT
# Committed checkpoints against the archive:
python - <<'EOF'
import json, hashlib, pathlib
for p in sorted(pathlib.Path('results/runs').glob('*/run.json')):
    r = json.loads(p.read_text()); h = hashlib.sha256(pathlib.Path(r['checkpoint_path']).read_bytes()).hexdigest()
    print(r['run_id'], 'OK' if h == r['checkpoint_sha256'] else 'MISMATCH')
EOF
# Every archived file (done automatically by workflow C):
python scripts/reproduce_results.py --no-figures --out /tmp/check --compare results/final/numbers.json
# Re-score the committed checkpoints on the real export (Slurm, workflow B stage `rescore`):
scripts/reproduce_full.sh --name rescore --export-root $EXPORT rescore
```

Verification already performed (records in `results/verification/`):

| Check | Result |
|---|---|
| Export reproduced from the dump with the current driver (job 14119891, commit `208787b`) | **675/675 files bit-identical** to export 14049209, same row/event counts and split totals |
| Committed checkpoints re-scored with the current code (job 14119886, commit `208787b`) | **all 10 runs: every validation and test node score, threshold, best epoch, TP/FP/precision/recall/F1/PR-AUC identical** (`rescore_14119886.json`) |
| Seed 42 retrained from scratch with the current code through the driver (jobs 14119884, 14119885, commit `208787b`) | **both models bit-identical**: all 10 epochs and every per-window loss, checkpoint SHA-256, val/test score files, threshold and metrics (`rerun_{mlp,graphsage}_s42_*.json`, `scripts/compare_rerun.py`) |
| Workflow A from a fresh `git clone` and a new virtual environment (commit `294a091`) | completed in 16.7 min; both models retrained bit-identically |
| Seeds 43–46 | **not retrained**; their checkpoints were re-scored (row above) |
| `scripts/validate_export.py` on the archived export 14049209 (job 14120733) | valid: 675 files, 672 windows, all events/multiplicities/endpoints, 146,446 feature encodings, adjacency of 20 windows; split totals equal Table I (`validate_export_14120733.json`; first attempt 14120638 exposed a float32 tolerance bug in the validator, fixed) |
| Workflow C on the committed archive | all 10 runs pass integrity and exact-consistency checks; `--compare` reports 0 differing numbers |
| Workflow C vs the independent CSV-based analyses of November 16 (`results/core_seeds/aggregate/`) | identical per-run PR-AUC, F1, TP, FP, thresholds, ROC-AUC, ranks, recall@k and quantile-grid counts (`tests/test_reproducibility.py`) |

## 7. Determinism

Settings: `torch.use_deterministic_algorithms(True)`, fixed seeds, no dropout or shuffling, fixed
window and batch order, `PYTHONHASHSEED=42`, 8 CPU threads (`configs/core.json`), Intel MKL default mode.

| Observation | Evidence |
|---|---|
| Within one process, repeated training is bit-identical (both models). | `tests/test_reproducibility.py`, quick start |
| Inference is reproducible: the ten checkpoints re-scored in a new job give identical scores. | job 14119886 |
| Retraining seed 42 for 10 epochs in new jobs reproduced both archived models bit for bit. | jobs 14119884/5 |
| **But bit-identity across processes is not guaranteed at 8 threads.** In a probe (job 14120506, first 6 training windows, same node), separate processes with 8 threads differed from the second window on (relative differences ≈ 1e-8, then growing), for both models. With 1 thread, or 8 threads plus `MKL_CBWR=COMPATIBLE`, repeated processes were identical. | `results/verification/determinism_probe_14120506/summary.txt` |
| An earlier 1-epoch pilot of GraphSAGE (job 14049246) differed from the archived seed-42 run's first epoch by up to 13 % per-window loss, while the MLP pilot matched exactly. | `results/pilot_14049245_14049246/` vs `results/runs/*_s42/history.jsonl` |

Interpretation: the archived protocol used multithreaded Intel MKL without its conditional numerical
reproducibility (CNR) mode. Floating-point reductions can then depend on thread scheduling or memory
alignment, and training amplifies tiny differences. A rerun usually reproduces the archive exactly
(both seed-42 reruns did), but it is not guaranteed. The difference between two outcomes is of the same
kind as a seed change. This is one more reason to rely on the five-seed aggregate rather than any single
run.

To make future reruns bit-stable, add `MKL_CBWR=COMPATIBLE` (or use one thread). This was **not**
changed for the archived protocol, because it changes the arithmetic and therefore would not reproduce
the archived checkpoints. The quick start uses one thread and `MKL_CBWR=COMPATIBLE`.

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `sbatch: Submitting jobs from directories residing in /arc/home is not allowed` | Sockeye policy. The driver submits from `$ENGR501_BASE/repro/<name>`; when submitting manually, `cd` to scratch first. |
| `git: command not found` in a job | compute nodes have no git. Pass `REPO_COMMIT` from the submitting shell (the driver does). |
| `Training must run on a Slurm compute node` | intended guard. Use Slurm, or `ENGR501_ALLOW_LOCAL=1` for small local data only. |
| `checksum missing/mismatch` | the export was modified or copied incompletely; re-export or re-copy. Never edit export files. |
| `date outside frozen split` | a window outside the THEIA_E3 calendar split (e.g. 04-11) was requested. |
| `refusing to replace an existing export manifest` / `File exists` for a run directory | outputs are never overwritten; choose a new name or remove your own failed output after inspecting it. |
| `Test evaluation started; remove only after diagnosing a failed run` (`evaluation.started` exists) | a run can be evaluated once. Remove the lock only if the evaluation crashed before writing results. |
| A training job hit the walltime | resubmit with the same variables plus `RESUME_DIR=<run dir>`; `--resume` continues from `last.pt` and reproduces an uninterrupted run (tested). |
| `resume requires identical config, model, export and source` | resuming with different code or data is refused by design. |
| `python env does not match requirements-cpu.txt` | recreate the env with `scripts/setup_env.sh --kind experiment`. |
| `pg_up: missing image` / PostgreSQL fails to start | check the helper's container image path and that node-local `$TMPDIR` has room for the restored database. |
| `dump MD5 ... != expected` | wrong or truncated dump; download again. |
| `SHA-256 differs from run.json (modified artifact)` in workflow C | an archived file was edited; restore it with `git checkout`. |
| `compare with ...: N differing keys` | regenerated numbers differ from `results/final/numbers.json`; see `comparison.json` in the output directory. |
| very slow `pip install` or Python start-up on Sockeye scratch | scratch small-file metadata can be slow (seen on 2026-11-15); retry or create the env elsewhere. |

## 9. Rebuilding the report and slides

```bash
scripts/build_docs.sh          # pdflatex + bibtex for report/main.tex and presentation/slides.tex
```

Needs a TeX Live installation with `pgf/tikz`, `booktabs`, `beamer` (on Sockeye: the Compute Canada
CVMFS stack, `export PATH=/cvmfs/soft.computecanada.ca/gentoo/2023/x86-64-v3/usr/bin:$PATH`). The
IEEE class file `report/IEEEtran.cls` (LPPL, from CTAN) is included.
