# Does graph context help? MLP vs. GraphSAGE for node anomaly detection on DARPA THEIA_E3

ENGR 501 Deep Learning course project, UBC Okanagan. A controlled comparison of two benign-trained node
anomaly detectors on a real provenance graph. They share data, features, objective, training and
threshold. **The only difference is whether the encoder can aggregate neighbours inside each 15-minute
window.** Every reported number is regenerated from archived artifacts. The data export and a full
retraining were re-run and reproduced bit for bit.

| Deliverable | Location |
|---|---|
| Technical report (IEEE two-column, source + PDF) | [`report/main.tex`](report/main.tex), `report/main.pdf`, number provenance [`docs/REPORT_PROVENANCE.md`](docs/REPORT_PROVENANCE.md) |
| 3-minute presentation (deck, narration script, timing) | [`presentation/`](presentation/README.md) |
| Results | [`docs/RESULTS.md`](docs/RESULTS.md), tables/figures/numbers in [`results/final/`](results/final/README.md) |
| Reproduction guide | [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md) |
| Experiment design | [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md) |
| Submission status | [`SUBMISSION_CHECKLIST.md`](SUBMISSION_CHECKLIST.md) |

## Research question

Provenance-based intrusion detectors model what benign system activity looks like and flag deviations.
Many recent ones use graph neural networks, but a large re-evaluation (PIDSMaker) found that simple
designs are often competitive and that results vary with the random seed. This project asks:

> Does in-window neighbourhood context (two-layer mean **GraphSAGE**) improve offline node-level anomaly
> detection over an **MLP** that sees exactly the same node attributes but no graph, when both are trained
> only on benign activity with the same objective and evaluated with the same PIDSMaker threshold?

## Method in one picture

```mermaid
flowchart LR
    W["15-min window graph<br/>(processes, files, netflows)"] --> X["355-d node features<br/>(hashed path / cmd / address / port)"]
    X --> M["MLP encoder<br/>2 × Linear-ReLU, 64"]
    X --> S["GraphSAGE encoder<br/>2 × (self + mean of neighbours), 64"]
    W -. "window adjacency (GraphSAGE only)" .-> S
    M --> H["shared head 64→64→15<br/>predict each incident event's operation"]
    S --> H
    H --> L["cross-entropy per event endpoint"]
    L --> N["node score = max loss"]
    V["threshold = max benign validation score<br/>(PIDSMaker max_val_loss)"] --> D{"alert iff score > threshold"}
    N --> D
```

- **Data:** DARPA TC Engagement 3, THEIA host, from PIDSMaker's PostgreSQL dump. Train 2018-04-03..05,
  benign validation 04-09, test 04-10/12/13. Test: 701,313 nodes, 118 attack nodes (Orthrus labels).
- **Shared:** 355-d stateless hashed attribute features, operation-prediction objective (15 classes),
  time-ordered batches of 1,024 edge groups, Adam (lr 1e-3), 10 epochs, seeds 42–46, best-validation
  checkpoint, `max_val_loss` threshold with strict `>`.
- **Different:** GraphSAGE's neighbour aggregation (and the parameter count it adds: 58,895 vs 32,079).
- Detection is **offline**: the encoder sees the whole 15-minute window. It is not causal streaming detection.

Full design and every difference from PIDSMaker: [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).

## Key findings (five paired seeds)

![Paired seeds](results/final/figures/fig_paired_seeds.png)

| | MLP | GraphSAGE | GraphSAGE better in |
|---|---|---|---|
| Best benign validation loss | 1.235 ± 0.055 | **1.004 ± 0.051** | **5/5 seeds** |
| Test PR-AUC | 0.0058 ± 0.0070 | 0.0104 ± 0.0102 | 4/5 (difference < its std) |
| Test ROC-AUC | 0.858 ± 0.046 | 0.880 ± 0.057 | 3/5 |
| Recall in top 1,000 test nodes | 0.080 ± 0.128 | 0.202 ± 0.135 | 4/5 + 1 tie |
| True positives at `max_val_loss` (all seeds) | 4 (one run) | 0 | — |

1. **GraphSAGE consistently models benign behaviour better.** Its validation loss is lower in every seed.
2. **It tends to retrieve more attack nodes at the top of the ranking.** Seven attack artifacts (implant
   files, connections to the attacker's address) are in its top 1,000 in all seeds; for the MLP, none are.
3. **PR-AUC advantages vary strongly by seed.** Seed 42, the first configuration run, was GraphSAGE's best
   seed on every ranking metric and overstated the gap about 18×.
4. **The primary threshold yields almost no detections.** 9 of 10 runs have F1 = 0.
5. **Calibration is the bottleneck.** In every run the threshold is the score of a single rare benign
   validation node, for example `/dev/pts/0` with an operation that never occurs in training. Benign
   behaviour also shifts between days.
6. **A better benign model is not automatically a better threshold-based detector.**

Details, per-run tables and secondary analyses: [`docs/RESULTS.md`](docs/RESULTS.md).

## Installation

Requirements: Linux x86-64 (verified: Rocky Linux 9, Python 3.9.25), Python 3.9–3.12, bash, internet
access for `pip`. CPU only. macOS is supported by the setup script but untested.

```bash
scripts/setup_env.sh --kind full .venv-engr501     # torch 2.5.1 (CPU), numpy 1.26.4, matplotlib 3.9.4
.venv-engr501/bin/python scripts/check_env.py --strict
```

Pins: [`requirements.txt`](requirements.txt). Exact verified install: [`requirements-lock.txt`](requirements-lock.txt).
The archived Slurm jobs used [`requirements-cpu.txt`](requirements-cpu.txt); their per-job lock is in
`results/runs/*/environment.lock.txt`.

## Reproduce

### A. Quick start: synthetic data, any CPU, about 3 minutes plus install

```bash
scripts/quickstart.sh            # → outputs/quickstart/SUMMARY.md
```

This creates the environment, generates a deterministic synthetic export in the THEIA schema, validates
it, builds features and window graphs, trains both models, calibrates, evaluates, writes metrics, tables
and plots, checks that retraining is bit-identical, and runs the tests. **All outputs are labelled
SYNTHETIC DEMO: they demonstrate the pipeline and are not benchmark results.**

### B. Full THEIA_E3 reproduction (Slurm cluster, dataset access)

```bash
cp configs/site/site.env.example configs/site/site.env   # paths, Slurm account, dump, labels, DB helper
scripts/reproduce_full.sh --dry-run all                  # validate everything, print every command
scripts/reproduce_full.sh submit                         # export + 10 train/evaluate jobs (≤ 2 concurrent)
scripts/reproduce_full.sh wait,verify-export,collect,results
```

This takes about 15 minutes for the export and about 3.8 hours for the two job chains. The last stage compares every
regenerated number with [`results/final/numbers.json`](results/final/numbers.json). Data access (the
PIDSMaker dump and Orthrus labels are not redistributed here), stages, resources, manual `sbatch`
commands and troubleshooting: [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md).

### C. Results only: no training, no dataset, about 2 minutes

```bash
python scripts/reproduce_results.py --compare results/final/numbers.json   # needs numpy + matplotlib
```

This checks every archived file's SHA-256 and recomputes each run's threshold and metrics from the
archived scores, requiring an exact match with the archived evaluation. It then regenerates all tables,
figures and the `\res{...}` number macros used by the report and slides.

### Tests

```bash
PYTHONPATH=src .venv-engr501/bin/python -m unittest discover -s tests
```

The 39 tests cover:

- features: dimensionality and determinism
- data: schema and manifest validation, temporal batching and multiplicity, split isolation, no label
  access during training
- models: output shapes, finite gradients, checkpoint save/load/resume
- thresholds and alerts: threshold computation, strict alerting
- reproducibility: bit-identical retraining, archive integrity and losslessness, agreement with the
  original analyses, driver dry runs, failure on missing or tampered inputs, documentation links

## What was verified

| Check | Result | Evidence |
|---|---|---|
| Export regenerated from the dump with the final driver | 675/675 files bit-identical | `results/verification/export_reproduction_14119891.json` |
| All 10 committed checkpoints re-scored with the final code | every node score, threshold and metric identical | `results/verification/rescore_14119886.json` |
| Seed 42 retrained from scratch with the final code (both models) | checkpoints, loss histories and score files bit-identical | `results/verification/rerun_*_s42_*.json` |
| Workflow A from a fresh clone and a new virtual environment | completed; retraining bit-identical | `SUBMISSION_CHECKLIST.md` |
| Workflow C on the committed archive | 0 differing numbers; matches the original CSV-based analyses | `tests/test_reproducibility.py` |

The remaining eight runs (seeds 43–46) were **not** retrained; their checkpoints were re-scored.

## Repository structure

```
src/engr501/        data loader (strict schema, checksums, calendar split), features, models, metrics,
                    experiment (train / evaluate entry point)
tools/export_theia/ read-only SQL export from the PIDSMaker PostgreSQL dump
tools/pgdb/         PostgreSQL helper interface and template for the export job
tools/inspect_theia/ dataset inspection queries used before the experiment (historical)
configs/            core.json + core_seed43..46.json (archived protocol), export_core.json, quickstart.json,
                    pilot/smoke configs, site/site.env.example, Orthrus label hashes
slurm/              export, train, rescore, probe, diagnose, smoke batch scripts
scripts/            reproduce_full.sh (workflow B), quickstart.sh (A), reproduce_results.py (C),
                    collect_run.py, verify_checkpoints.py, compare_exports.py, compare_rerun.py,
                    validate_export.py, make_synthetic_export.py, node_context.py, check_env.py,
                    setup_env.sh, build_docs.sh, plus the original analysis scripts
tests/              unit and integration tests
models/<model>_s<seed>/best.pt     the ten trained checkpoints (SHA-256 in results/runs/*/run.json)
results/runs/       per-run records: config, metadata, history, threshold, evaluation, env lock, test log,
                    lossless compact scores, run.json with hashes, job, commit
results/final/      regenerated tables, figures, numbers.json / numbers.tex, provenance.json
results/export/     archived export manifest, queries, validation totals (job 14049209)
results/diagnostics/ node-level context (threshold nodes, alerts, positive ranks, operation mix)
results/verification/ reproduction evidence (export, rescore, retraining)
results/core_seed42, core_seeds, pilot_*, smoke_*, inspection/   historical records (2026-11-12..16)
report/             LaTeX source, bibliography, IEEEtran class, architecture figure
presentation/       Beamer deck, narration script, outline and timing, video assembly script
docs/               EXPERIMENTS, RESULTS, REPRODUCIBILITY, REPORT_PROVENANCE, dataset documents;
                    docs/development/ = proposal, plan, progress log and drafts (history)
```

## Limitations

- One dataset (THEIA_E3) with two attacks and 118 positive nodes. Five seeds show the size of the
  seed variance but cannot establish small detection differences, and no significance is claimed.
- Offline full-window context: not causal or streaming detection.
- Orthrus labels are not exhaustive, so false positives are *apparent* false positives.
- Node attributes are static final-state values. Long-lived entities later labelled malicious are also
  present in training.
- GraphSAGE has about 1.8× the MLP's parameters (neighbour weights). This is disclosed, not matched.
- Simplifications relative to PIDSMaker: hashed features instead of word2vec, a node-level objective
  instead of edge-type prediction, no dropout or early stopping. See [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).

## References and attribution

- PIDSMaker: T. Bilot, B. Jiang, T. Pasquier, *PIDSMaker: Building and Evaluating Provenance-based
  Intrusion Detection Systems*, arXiv:2601.22983, 2026; and T. Bilot et al., *Sometimes Simpler is Better*,
  USENIX Security 2025. <https://github.com/ubc-provenance/PIDSMaker> (Apache-2.0). This project uses
  PIDSMaker's THEIA_E3 database dump, its Orthrus ground truth, and its evaluation conventions
  (`max_val_loss`, intra-window edge batching). It does not contain PIDSMaker code.
- Orthrus ground truth: B. Jiang et al., *ORTHRUS*, USENIX Security 2025.
- DARPA Transparent Computing Engagement 3 data release (THEIA): <https://github.com/darpa-i2o/Transparent-Computing>.
- GraphSAGE: W. Hamilton, R. Ying, J. Leskovec, NeurIPS 2017. Full bibliography: [`report/references.bib`](report/references.bib).
- `report/IEEEtran.cls` and `IEEEtran.bst` are the IEEE LaTeX class files (LPPL), included unmodified.

The dataset dump, the raw export, and the score CSVs (42 MB per run) are not included. Their checksums
and regeneration commands are. Course guidance recorded from the instructor: workflow completeness and
quality matter more than high detection performance.
