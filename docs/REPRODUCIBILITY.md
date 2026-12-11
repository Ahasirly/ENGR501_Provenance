# Reproducibility guide

The reproduction pipeline is one Jupyter notebook, [`notebooks/reproduce.ipynb`](../notebooks/reproduce.ipynb).
It runs on an ordinary computer with a CPU and calls the project code in `src/engr501/`. This guide explains
what each part of the notebook does, what it needs and what it produces. Design and protocol:
[EXPERIMENTS.md](EXPERIMENTS.md). Results: [RESULTS.md](RESULTS.md).

| Notebook part | Reproduces | Needs |
|---|---|---|
| **A. Results from the archive** | every table, figure and number of the report, checked against the original runs | the Python packages |
| **B. Pipeline demo** | the complete pipeline on a small deterministic **synthetic** dataset | the Python packages |
| **C. Full reproduction** | export, training and evaluation of both models for five seeds, aggregation, comparison with the report | the THEIA_E3 database and the Orthrus labels (§2) |

Part B outputs are labelled **SYNTHETIC DEMO**; they demonstrate the pipeline, not benchmark results.

## 1. Environment

Python 3.9–3.12 on Linux, macOS or Windows (WSL2); CPU only.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt        # torch 2.5.1 (CPU), numpy 1.26.4, matplotlib 3.9.4, jupyterlab
.venv/bin/jupyter lab notebooks/reproduce.ipynb
```

On macOS, install `torch==2.5.1` from PyPI instead of the `+cpu` wheel (see the comment in `requirements.txt`).

| File | Contents |
|---|---|
| `requirements.txt` | pins for the notebook environment |
| `requirements-lock.txt` | `pip freeze` of a verified install of `requirements.txt` |
| `requirements-cpu.txt` | environment of the reported runs (torch + numpy) |
| `results/runs/*/environment.lock.txt` | `pip freeze` recorded inside each reported run |

The first notebook cell checks the installed versions against `requirements.txt` (`engr501.envcheck`).

## 2. Data

### 2.1 Getting the data

The project uses the DARPA Transparent Computing Engagement 3 THEIA data in the PostgreSQL form distributed by
**PIDSMaker** (<https://github.com/ubc-provenance/PIDSMaker>, Apache-2.0), plus PIDSMaker's Orthrus node labels.
Both are obtained from PIDSMaker:

1. **Database dump.** Download `theia_e3.dump` as described in PIDSMaker's documentation
   (`./download_datasets.sh theia_e3 <ACCESS_TOKEN>`), or build the database from the official DARPA TC files
   (`docs/create-db-from-scratch.md` in PIDSMaker). Restore it, for example
   `createdb theia_e3 && pg_restore --no-owner -d theia_e3 theia_e3.dump`.
2. **Labels.** `PIDSMaker/Ground_Truth/orthrus/E3-THEIA/` (PIDSMaker commit `438a05a7`).
3. In the notebook's *Settings* cell, set `PSQL` (e.g. `['psql', '-d', 'theia_e3']` or a connection URI) and
   `ORTHRUS_GT_DIR`.

| File used for the reported results | Checksum |
|---|---|
| `theia_e3.dump` (1,124,934,008 bytes) | MD5 `ec1448a25269b0b903c1cfdf182c42c1` |
| `node_Browser_Extension_Drakon_Dropper.csv` | SHA-256 `3744eb81…cb91250` |
| `node_Firefox_Backdoor_Drakon_In_Memory.csv` | SHA-256 `290da59a…62ca6` |

Full hashes: `configs/orthrus_gt_theia_e3.sha256`. Notebook step C.1 checks the label files against them.

### 2.2 Export format (schema version 1)

`engr501.export` turns the database into a directory of CSV files. The loader (`engr501.data.Dataset`) reads
this format, and the synthetic demo data use it too.

| File | Columns | Notes |
|---|---|---|
| `manifest.json` | — | `schema_version: 1`, `dataset: THEIA_E3`, `window_minutes: 15`, `purpose`, `dump_md5`, query hashes, row/event counts, **SHA-256 of every CSV** |
| `nodes.csv` | `node_uuid,node_type,path,cmd,src_addr,src_port,dst_addr,dst_port` | attributes of every node touched by a selected window; `node_type` ∈ subject/file/netflow |
| `windows.csv` | `window_id,t_start,t_end,split` | aligned 15-minute windows (ns timestamps; `window_id = t_start // 900e9`); split from the America/New_York calendar |
| `events/<window_id>.csv` | `src_uuid,dst_uuid,event_type,timestamp,count` | one row per (source, destination, operation) in the window, with its earliest timestamp and number of events |
| `labels.csv` | `node_uuid,label,label_source,attack_id` | Orthrus positives; opened **only** during test evaluation |
| `validated.json`, `raw_ranges.sha256`, `sql/*.sql` | — | split totals after full validation, hashes of the raw query output, the exact read-only queries |

The loader checks every file hash, window alignment, the frozen split, event times, operation types,
multiplicities and endpoints before any training starts.

**Splits** (fixed in `engr501.data.calendar_split`): training 2018-04-02..04-08 (events on 04-03..04-05),
validation 04-09, test 04-10, 04-12 and 04-13.
**Features:** 355-dimensional stateless hashed attribute tokens ([EXPERIMENTS.md](EXPERIMENTS.md)).
**Labels:** membership in the Orthrus node files; all other evaluated test nodes are negatives.

## 3. Notebook walk-through

### Part 0: setup and settings
The first cell finds the repository and checks the environment. The *Settings* cell holds the Part C paths
(`PSQL`, `ORTHRUS_GT_DIR`, `EXPORT_DIR`) and switches (`RUN_EXPORT`, `RUN_TRAINING`, `SEEDS`, `RUN_RESCORE`). All
outputs go to `work/`, which git ignores.

### Part A: results from the archive (`pipeline.regenerate` → `results.generate`)
1. Every file of `results/runs/<model>_s<seed>/` is checked against the SHA-256 list in its `run.json`.
2. From the archived scores, each run's `max_val_loss` threshold and its TP, FP, precision, recall, F1 and PR-AUC
   are recomputed and must **exactly** equal that run's original `threshold.json` and `evaluation.json`.
3. All tables, figures and numbers are written to `work/archive_check/` and compared with
   `results/final/numbers.json`, the numbers in the report.

The archive stores node scores losslessly as compressed float32 arrays. Node-level statements (which node sets
each threshold, which attack nodes rank highest) come from `results/diagnostics/*.json`.

### Part B: synthetic demo (`pipeline.run_demo`)
1. A synthetic export is generated (`engr501.synthetic`): 90 nodes, 31 windows, 6,072 events, 3 attack nodes.
2. It is validated (`engr501.validate`): schema, hashes, windows, multiplicities, 355-dimensional features and
   window graphs.
3. Both models are trained and evaluated with `configs/quickstart.json`.
4. The runs are archived, and tables and figures are written to `work/demo/final/`.
5. Both models are retrained from scratch and their weights compared bit for bit.

### Part C: full reproduction
| Step | Function | Output |
|---|---|---|
| C.1 data check | label hashes vs `configs/orthrus_gt_theia_e3.sha256` | — |
| C.2 export | `export.export_from_database(EXPORT_DIR, PSQL, ORTHRUS_GT_DIR)`, then `validate.validate` and `compare.compare_exports` (file by file against the export used for the report) | `work/export/` |
| C.3 training + evaluation | `pipeline.run_experiment`: for each model and seed, `experiment.train` then `experiment.evaluate`, with `configs/core.json` and `core_seed43..46.json` | `work/runs/<model>_s<seed>/<model>/`: config, metadata, history, checkpoints, threshold, evaluation, scores |
| C.4 (alternative) | `verify.verify_archive`: evaluate the trained models in `models/` on your export and compare every score and metric | report dict |
| C.5 aggregate + compare | `pipeline.archive_runs`, `pipeline.regenerate`, `compare.compare_rerun` | `work/archive/`, `work/final/`, per-run comparison with the report |

Each training run records the export's manifest hash, the hashes of all source files, the package versions,
wall time and peak memory. Runs are never overwritten, each run is evaluated on the test split once, and
evaluation verifies the code, export and checkpoint hashes. Re-running C.3 skips finished runs and resumes
interrupted ones exactly from `last.pt`.

## 4. Configuration used for the reported results

The ten reported runs were executed on the UBC ARC Sockeye cluster: one CPU node per run, 8 cores (Intel Xeon
Gold 6130), Python 3.9.25, PyTorch 2.5.1+cpu. The Slurm scripts and the mapping from notebook steps to jobs are
in [`cluster/README.md`](../cluster/README.md).

| Run | Slurm job | Config |
|---|---|---|
| MLP / GraphSAGE seed 42 | 14049272 / 14049273 | `configs/core.json` |
| MLP seeds 43–46 | 14049480–14049483 | `configs/core_seed4{3..6}.json` |
| GraphSAGE seeds 43–46 | 14049484–14049487 | same |

All runs used export job 14049209 (manifest archived in `results/export/core_14049209/`). Per-run details:
`results/runs/<model>_s<seed>/run.json` and `metadata.json`.

## 5. Verification

Records are in `results/verification/`.

| Check | Result |
|---|---|
| Export re-run from the database dump | **675/675 files bit-identical** to the reported export, same counts and split totals |
| Full validation of the export | 675 files, 672 windows, all events and endpoints, 146,446 feature encodings |
| All ten trained models re-evaluated in a new job | every validation and test node score, threshold, best epoch and metric **identical** |
| Both seed-42 models retrained from scratch | **bit-identical** checkpoints, loss histories, score files and metrics |
| Part A on the committed archive | all ten runs pass the integrity and exact-consistency checks; every reported number reproduced |
| Part A vs the independent analyses of the original score files | identical per-run metrics, thresholds, ranks and recall values |
| Notebook in a fresh clone with a new environment | Parts A and B complete; retraining bit-identical; full test suite passes |

## 6. Checking hashes yourself

```python
import json, hashlib, pathlib
# trained models against the archive
for p in sorted(pathlib.Path('results/runs').glob('*/run.json')):
    r = json.loads(p.read_text())
    ok = hashlib.sha256(pathlib.Path(r['checkpoint_path']).read_bytes()).hexdigest() == r['checkpoint_sha256']
    print(r['run_id'], 'OK' if ok else 'MISMATCH')
```

- Your export against the reported one: notebook step C.2 (`compare.compare_exports`) compares all 675 files.
- Every archived file: Part A stops with `SHA-256 differs from run.json` on any modified file.

## 7. Determinism

Training is deterministic: `torch.use_deterministic_algorithms(True)`, fixed seeds, no dropout or shuffling,
and a fixed window and batch order. Retraining seed 42 in new jobs reproduced both archived models bit for bit,
and re-evaluating all ten models reproduced every score.

The reported runs use 8 CPU threads (`configs/core.json`). On a different machine or thread count,
multithreaded Intel MKL reductions can introduce floating-point differences comparable to a change of seed;
the five-seed design accounts for this. For bit-stable reruns on any machine, use one thread or set
`MKL_CBWR=COMPATIBLE` (Part B uses one thread). Evidence: `results/verification/determinism_probe_14120506/`.

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| version mismatch in the first cell | recreate the environment from `requirements.txt` (Python 3.9–3.12) |
| `psql` errors in C.2 | check that the `PSQL` command plus `-c 'SELECT count(*) FROM event_table'` works in a terminal |
| `checksum missing/mismatch` | the export was modified or copied incompletely; export again |
| `refusing to replace an existing export manifest` / `File exists` | outputs are never overwritten; remove the incomplete output or choose a new `EXPORT_DIR` / `WORK` |
| `Test evaluation started; remove only after diagnosing a failed run` | a run is evaluated once; delete `evaluation.started` only if evaluation crashed before writing results |
| `resume requires identical config, model, export and source` | an interrupted run continues only with the same code and data |
| `SHA-256 differs from run.json (modified artifact)` in Part A | an archived file was edited; restore it with `git checkout` |
