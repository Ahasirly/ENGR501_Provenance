# Reproducibility guide

The reproduction pipeline is one Jupyter notebook, [`notebooks/reproduce.ipynb`](../notebooks/reproduce.ipynb).
It runs on an ordinary computer with a CPU (no GPU, no cluster) and calls the project code in `src/engr501/`.
This guide explains what each part of the notebook does, what it needs, what it produces, how long it takes, and
how the results were verified. Design and protocol: [EXPERIMENTS.md](EXPERIMENTS.md). Results: [RESULTS.md](RESULTS.md).
How the author ran the same steps on a Slurm cluster: [`cluster/README.md`](../cluster/README.md).

| Notebook part | Reproduces | Needs | Time |
|---|---|---|---|
| **A. Results from the archive** | every table, figure and number of the report, checked against the original runs | nothing beyond the Python packages | ≈ 2 min |
| **B. Pipeline demo** | the whole pipeline on a small deterministic **synthetic** dataset | nothing beyond the Python packages | ≈ 3 min |
| **C. Full reproduction** | export, training and evaluation of both models for five seeds, aggregation, comparison with the report | the THEIA_E3 database and the Orthrus labels (§2) | ≈ 15 min export; 25–35 min per model and seed on 8 cores (≈ 5 h for all ten runs) |

Part B outputs are labelled **SYNTHETIC DEMO** everywhere. They show that the pipeline works and are not
benchmark results.

## 1. Environment

- **Verified:** Linux x86-64 (Rocky Linux 9), CPython 3.9.25, CPU only.
- **Supported by the pins:** CPython 3.9–3.12. Every pinned package has wheels for these versions.
- **macOS:** install `torch==2.5.1` from PyPI instead of the `+cpu` wheel (see the comment in
  `requirements.txt`). Not tested.
- **Windows:** not tested. WSL2 behaves like Linux.
- **GPU:** not used. The code runs on the CPU only, as in the reported experiments.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt        # torch 2.5.1 (CPU), numpy 1.26.4, matplotlib 3.9.4, jupyterlab
.venv/bin/jupyter lab notebooks/reproduce.ipynb
```

| File | Contents |
|---|---|
| `requirements.txt` | pins for the notebook environment |
| `requirements-lock.txt` | `pip freeze` of a verified install of `requirements.txt` (Python 3.9.25, Linux) |
| `requirements-cpu.txt` | environment of the archived cluster jobs (torch + numpy only) |
| `results/runs/*/environment.lock.txt` | `pip freeze` recorded inside each reported run |

The first notebook cell checks the installed versions against `requirements.txt` (`engr501.envcheck`).

## 2. Data

### 2.1 What you need

The project uses the DARPA Transparent Computing Engagement 3 THEIA data in the PostgreSQL form distributed by
**PIDSMaker** (<https://github.com/ubc-provenance/PIDSMaker>, Apache-2.0), plus PIDSMaker's Orthrus node labels.
Neither is redistributed here. Obtaining the data and running the database are your own setup. The notebook
assumes that the database is restored and readable with a `psql` command, and that the label files are on disk.

1. **Database dump.** PIDSMaker's documentation (*ten-minute install*) describes the download
   (`./download_datasets.sh theia_e3 <ACCESS_TOKEN>`, with a Google OAuth token). Alternatively, build the database
   from the official DARPA TC files (`docs/create-db-from-scratch.md` in PIDSMaker). Restore it into a database
   named as you like, for example `createdb theia_e3 && pg_restore --no-owner -d theia_e3 theia_e3.dump`.
2. **Labels.** `PIDSMaker/Ground_Truth/orthrus/E3-THEIA/` (the reported runs used PIDSMaker commit `438a05a7`).
3. In the notebook settings cell, set `PSQL` (e.g. `['psql', '-d', 'theia_e3']` or a connection URI) and `ORTHRUS_GT_DIR`.

| File used for the reported results | Checksum |
|---|---|
| `theia_e3.dump` (1,124,934,008 bytes) | MD5 `ec1448a25269b0b903c1cfdf182c42c1` |
| `node_Browser_Extension_Drakon_Dropper.csv` | SHA-256 `3744eb81…cb91250` |
| `node_Firefox_Backdoor_Drakon_In_Memory.csv` | SHA-256 `290da59a…62ca6` |

Full hashes: `configs/orthrus_gt_theia_e3.sha256`. Notebook step C.1 checks the label files against them.

### 2.2 Export format (schema version 1)

`engr501.export` turns the database into a directory of CSV files. The loader (`engr501.data.Dataset`) accepts
nothing else, and the synthetic demo data use the same format.

| File | Columns | Notes |
|---|---|---|
| `manifest.json` | — | `schema_version: 1`, `dataset: THEIA_E3` (schema identifier), `window_minutes: 15`, `purpose`, `dump_md5`, query hashes, row/event counts, **SHA-256 of every CSV** |
| `nodes.csv` | `node_uuid,node_type,path,cmd,src_addr,src_port,dst_addr,dst_port` | attributes of every node touched by a selected window; `node_type` ∈ subject/file/netflow |
| `windows.csv` | `window_id,t_start,t_end,split` | aligned 15-minute windows (ns timestamps; `window_id = t_start // 900e9`); split from the America/New_York calendar |
| `events/<window_id>.csv` | `src_uuid,dst_uuid,event_type,timestamp,count` | one row per (source, destination, operation) in the window, with its earliest timestamp and number of events; header only if the window is empty |
| `labels.csv` | `node_uuid,label,label_source,attack_id` | Orthrus positives; opened **only** during test evaluation |
| `validated.json`, `raw_ranges.sha256`, `sql/*.sql` | — | split totals after full validation, hashes of the raw query output, the exact read-only queries |

The loader stops on any checksum mismatch, misaligned or overlapping window, window outside the frozen split,
event outside its window, unknown operation, non-positive count or dangling endpoint.

**Splits** (fixed in `engr501.data.calendar_split`): training 2018-04-02..04-08 (events only on 04-03..04-05),
validation 04-09, test 04-10, 04-12 and 04-13. 04-11 is rejected.
**Features:** 355-dimensional stateless hashed attribute tokens ([EXPERIMENTS.md](EXPERIMENTS.md)).
**Labels:** membership in the Orthrus node files; all other evaluated test nodes are negatives.

## 3. Notebook walk-through

### Part 0: setup and settings
The first cell finds the repository and checks the environment. The settings cell holds the Part C paths
(`PSQL`, `ORTHRUS_GT_DIR`, `EXPORT_DIR`) and switches (`RUN_EXPORT`, `RUN_TRAINING`, `SEEDS`, `RUN_RESCORE`). All
outputs go to `work/`, which git ignores.

### Part A: results from the archive (`pipeline.regenerate` → `results.generate`)
1. Every file of `results/runs/<model>_s<seed>/` is checked against the SHA-256 list in its `run.json`. All runs
   must share the export and the configuration apart from the seed.
2. From the archived scores, each run's `max_val_loss` threshold and its TP, FP, precision, recall, F1 and PR-AUC
   are recomputed, and must **exactly** equal that run's original `threshold.json` and `evaluation.json`.
3. All tables, figures and numbers are written to `work/archive_check/`, and every number is compared with
   `results/final/numbers.json` (the numbers in the report). The expected result is 0 differences.

The archive stores node scores as gzip-compressed `.npy` float32 arrays sorted by score. The scores were produced
as float32, so this is lossless (checked when archiving); node identifiers are dropped. Statements that need node
identities, such as which node sets each threshold or what the alerts are, come from
`results/diagnostics/*.json`. Those files were written from the original score files and the export by
`cluster/tools/node_context.py`.

### Part B: synthetic demo (`pipeline.run_demo`)
1. A synthetic export is generated (`engr501.synthetic`, seed 0): 90 nodes, 31 windows, 6,072 events, 3 attack
   nodes. The same seed produces identical bytes.
2. It is validated (`engr501.validate`): schema, hashes, windows, multiplicities, 355-dimensional features, and
   loop-free row-normalised window graphs.
3. Both models are trained and evaluated with `configs/quickstart.json` (20 epochs, 256-group batches, one thread).
4. The runs are archived, and tables and figures are written to `work/demo/final/`.
5. Both models are retrained from scratch and their weights compared bit for bit.

### Part C: full reproduction
| Step | Function | Output |
|---|---|---|
| C.1 data check | label hashes vs `configs/orthrus_gt_theia_e3.sha256` | — |
| C.2 export | `export.export_from_database(EXPORT_DIR, PSQL, ORTHRUS_GT_DIR)`, then `validate.validate` and `compare.compare_exports` (file-by-file against the export used for the report) | `work/export/` (≈ 734 MB) |
| C.3 training + evaluation | `pipeline.run_experiment` → for each model and seed `experiment.train` then `experiment.evaluate`, with the archived configs `configs/core.json`, `core_seed43..46.json` | `work/runs/<model>_s<seed>/<model>/`: `config.json`, `metadata.json`, `history.jsonl`, `best.pt`, `last.pt`, `threshold.json`, `evaluation.json`, `val_scores.csv`, `test_scores.csv` (≈ 45 MB per run) |
| C.4 (alternative) | `verify.verify_archive`: evaluate the archived trained models (`models/`) on your export and compare every score and metric | report dict |
| C.5 aggregate + compare | `pipeline.archive_runs`, `pipeline.regenerate`, `compare.compare_rerun` | `work/archive/`, `work/final/`, per-run comparison with the report |

Each training run records the export's manifest hash, the hashes of all source files, versions, wall time and
peak memory. A run directory is never overwritten; a run is evaluated on the test split only once; evaluation
verifies the code, export and checkpoint hashes. Re-running C.3 skips finished runs and resumes interrupted
ones from `last.pt`. The resumed run is identical to an uninterrupted one (tested).

## 4. The configuration used for the reported results

The ten reported runs were executed as Slurm jobs on the UBC ARC Sockeye cluster: one CPU node per run, 8 cores
(Intel Xeon Gold 6130), 48 GB requested (peak use 1.3 GB), Python 3.9.25, PyTorch 2.5.1+cpu, no GPU. The
measured times are in the table at the top. The scripts, job IDs and the mapping from notebook steps to jobs
are in [`cluster/README.md`](../cluster/README.md).

| Run | Slurm job | Source commit | Config |
|---|---|---|---|
| MLP / GraphSAGE seed 42 | 14049272 / 14049273 | `a8522df` | `configs/core.json` |
| MLP seeds 43–46 | 14049480–14049483 | `1b69cc2` (same `src/` as `a8522df`) | `configs/core_seed4{3..6}.json` |
| GraphSAGE seeds 43–46 | 14049484–14049487 | `1b69cc2` | same |

All runs used export job 14049209 (manifest SHA-256 `7b7ed55d…`, archived in `results/export/core_14049209/`).
Per-run details: `results/runs/<model>_s<seed>/run.json` and `metadata.json`.

The verification jobs below (commit `208787b`) ran the same training and evaluation code. Afterwards the
supporting code was reorganised into the package the notebook uses, and training no longer requires a Slurm
job. `pass_split`, `train`, `evaluate`, the models, features, data loader and metrics were not changed by that
reorganisation (`git diff 208787b -- src/engr501/{data,features,models,metrics}.py` is empty; in
`experiment.py` only the Slurm guard and the list of hashed source folders changed). The reorganised notebook
path was verified end to end on synthetic data, not re-run on the full dataset.

## 5. Verification performed

Records are in `results/verification/`.

| Check | Result |
|---|---|
| Export re-run from the dump (job 14119891) | **675/675 files bit-identical** to export 14049209, same counts and split totals |
| Export validation (job 14120733) | valid: 675 files, 672 windows, all events and endpoints, 146,446 feature encodings, graphs of 20 windows |
| All ten archived models re-scored in a new job (job 14119886, commit `208787b`) | every validation and test node score, threshold, best epoch and metric **identical** |
| Seed 42 retrained from scratch for both models (jobs 14119884/5) | **bit-identical** checkpoints, loss histories (all epochs and windows), score files and metrics |
| Seeds 43–46 | **not retrained**; their archived models were re-scored (row above) |
| Part A on the committed archive | all 10 runs pass the integrity and exact-consistency checks; 0 differing numbers |
| Part A vs the independent CSV-based analyses of 2026-11-16 (`results/core_seeds/aggregate/`) | identical per-run PR-AUC, F1, TP, FP, thresholds, ROC-AUC, ranks, recall@k and quantile-grid counts |
| Part B in a fresh clone with a new environment | completed; retraining bit-identical; full test suite passes |
| Export code path without a database | `tests/test_export.py` runs `export_from_database` end to end with a stand-in `psql` |

The database read itself (`psql` against your server) depends on your own setup and is not tested here.

## 6. Checking hashes yourself

```python
import json, hashlib, pathlib
# trained models against the archive
for p in sorted(pathlib.Path('results/runs').glob('*/run.json')):
    r = json.loads(p.read_text())
    ok = hashlib.sha256(pathlib.Path(r['checkpoint_path']).read_bytes()).hexdigest() == r['checkpoint_sha256']
    print(r['run_id'], 'OK' if ok else 'MISMATCH')
```

- Your export against the reported one: notebook step C.2 (`compare.compare_exports`), or
  `sha256sum` of `manifest.json` vs `results/export/core_14049209/manifest.json.sha256`. Identical data give 675/675
  identical files, but a different manifest hash, because the manifest records its creation time.
- Every archived file: Part A, which stops with `SHA-256 differs from run.json` on any modified file.

## 7. Determinism

Settings: `torch.use_deterministic_algorithms(True)`, fixed seeds, no dropout or shuffling, fixed window and
batch order, 8 CPU threads (`configs/core.json`), Intel MKL in its default mode.

| Observation | Evidence |
|---|---|
| Within one process, repeated training is bit-identical for both models. | tests, Part B |
| Inference is reproducible: re-scoring the ten archived models in a new job gives identical scores. | job 14119886 |
| Retraining seed 42 for 10 epochs in new jobs reproduced both archived models bit for bit. | jobs 14119884/5 |
| **Bit-identity across processes is not guaranteed at 8 threads.** In a probe, separate processes with 8 threads differed from the second training window on, for both models. With 1 thread, or 8 threads plus `MKL_CBWR=COMPATIBLE`, they were identical. | job 14120506, `results/verification/determinism_probe_14120506/` |
| An earlier 1-epoch GraphSAGE pilot differed from the reported run's first epoch, while the MLP pilot matched. | `results/pilot_14049245_14049246/` |

Multithreaded MKL reductions can depend on thread scheduling and memory alignment, and training amplifies tiny
differences. A rerun on the same kind of machine usually matches exactly; on other machines or with other
thread counts it may not. Such a difference behaves like a different seed, which is why the conclusions rest on
five seeds. For bit-stable reruns, use one thread or set `MKL_CBWR=COMPATIBLE`. The reported protocol does not,
because that changes the arithmetic and would no longer reproduce the archived models. Part B uses one thread.

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `environment` problems in the first cell | recreate the environment from `requirements.txt` (Python 3.9–3.12) |
| `psql` errors in C.2 | the database connection is your setup: check that `PSQL` + `-c 'SELECT count(*) FROM event_table'` works in a terminal |
| `checksum missing/mismatch` | the export was modified or copied incompletely; export again; never edit export files |
| `refusing to replace an existing export manifest` / `File exists` | outputs are never overwritten; delete your own incomplete output or choose a new `EXPORT_DIR` / `WORK` |
| `Test evaluation started; remove only after diagnosing a failed run` | a run is evaluated once; delete `evaluation.started` only if evaluation crashed before writing results |
| `resume requires identical config, model, export and source` | an interrupted run continues only with the same code and data |
| `SHA-256 differs from run.json (modified artifact)` in Part A | an archived file was edited; restore it with `git checkout` |
| Training much slower than the table | fewer CPU cores; the configs request 8 threads |

## 9. Rebuilding the report and slides

The `report/` and `presentation/` folders are not yet published in this repository; this section applies once
they are added.

`report/build.sh` runs pdflatex and bibtex for `report/main.tex` and `presentation/slides.tex`. It needs TeX Live
with TikZ, booktabs and beamer. Both documents read numbers only through `\res{key}` macros from
`results/final/numbers.tex` and figures only from `results/final/figures/`, so regenerating the results (Part A,
writing to `results/final/`) and rebuilding propagates any change. `report/IEEEtran.cls` (LPPL, from CTAN) is included.
