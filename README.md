# Does graph context help? MLP vs. GraphSAGE for node anomaly detection on DARPA THEIA_E3

ENGR 501 Deep Learning course project, UBC Okanagan. A controlled comparison of two node anomaly detectors
trained only on benign activity, on a real provenance graph. Both share data, features, objective, training and
threshold. **The only difference is whether the encoder can aggregate neighbours inside each 15-minute
window.**

**The complete reproduction pipeline is one Jupyter notebook: [`notebooks/reproduce.ipynb`](notebooks/reproduce.ipynb).**
It runs on an ordinary computer with a CPU; no GPU or cluster is needed.

| Deliverable | Location |
|---|---|
| Technical report and presentation | not yet in this repository; they will be added as `report/` and `presentation/` |
| Reproduction pipeline | [`notebooks/reproduce.ipynb`](notebooks/reproduce.ipynb) + the package [`src/engr501/`](src/engr501/) |
| Trained models | [`models/<model>_s<seed>/best.pt`](models/) (ten checkpoints, SHA-256 in `results/runs/*/run.json`) |
| Results | [`docs/RESULTS.md`](docs/RESULTS.md); tables, figures, numbers in [`results/final/`](results/final/README.md) |
| Details | [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md), [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md), [`docs/REPORT_PROVENANCE.md`](docs/REPORT_PROVENANCE.md), [`SUBMISSION_CHECKLIST.md`](SUBMISSION_CHECKLIST.md) |

## Research question

Provenance-based intrusion detectors model normal system activity (processes, files and network connections
linked by system calls) and flag deviations. Many recent detectors use graph neural networks. A large
re-evaluation (PIDSMaker) found that simple designs are often competitive and that results vary with the random
seed. This project asks:

> Does in-window neighbourhood context (two-layer mean **GraphSAGE**) improve offline node-level anomaly
> detection over an **MLP** that sees exactly the same node attributes but no graph, when both are trained only
> on benign activity with the same objective and evaluated with the same PIDSMaker threshold?

## Method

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

- **Data.** DARPA TC Engagement 3, THEIA host, from PIDSMaker's PostgreSQL dump. Training 2018-04-03..05,
  benign validation 04-09, test 04-10/12/13. The test set has 701,313 nodes, 118 of them attack nodes (Orthrus labels).
- **Shared by both models.** 355-d stateless hashed attribute features; a self-supervised task (predict each
  event's operation, 15 classes); time-ordered batches of 1,024 edge groups; Adam (lr 1e-3); 10 epochs;
  seeds 42–46; best-validation checkpoint; `max_val_loss` threshold with strict `>`.
- **Different.** GraphSAGE's neighbour aggregation, and the parameters it adds (58,895 vs 32,079).
- **Setting.** Detection is offline: the encoder sees the whole 15-minute window. It is not causal streaming
  detection. Design and every difference from PIDSMaker: [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).

## Key findings (five paired seeds)

![Paired seeds](results/final/figures/fig_paired_seeds.png)

| | MLP | GraphSAGE | GraphSAGE better in |
|---|---|---|---|
| Best benign validation loss | 1.235 ± 0.055 | **1.004 ± 0.051** | **5/5 seeds** |
| Test PR-AUC | 0.0058 ± 0.0070 | 0.0104 ± 0.0102 | 4/5 (difference smaller than its std) |
| Test ROC-AUC | 0.858 ± 0.046 | 0.880 ± 0.057 | 3/5 |
| Recall in the top 1,000 test nodes | 0.080 ± 0.128 | 0.202 ± 0.135 | 4/5 + 1 tie |
| True positives at `max_val_loss`, all seeds | 4 (in one run) | 0 | — |

1. **GraphSAGE consistently models benign behaviour better.** Its validation loss is lower in every seed.
2. **It tends to retrieve more attack nodes at the top of the ranking.** Seven attack artifacts are in its top
   1,000 in all seeds; for the MLP, none are.
3. **PR-AUC advantages vary strongly with the seed.** Seed 42 alone overstated the gap about 18×.
4. **The primary threshold yields almost no detections.** 9 of 10 runs have F1 = 0.
5. **Calibration is the bottleneck.** In every run the threshold is set by a single rare benign validation
   node, and benign behaviour shifts between days.
6. **A better benign model is not automatically a better threshold-based detector.**

## Reproduce

```bash
git clone https://github.com/Ahasirly/ENGR501_Provenance.git && cd ENGR501_Provenance
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt        # Python 3.9–3.12; CPU-only PyTorch 2.5.1
.venv/bin/jupyter lab notebooks/reproduce.ipynb  # then Run All
```

| Notebook part | What it does | Needs | Time |
|---|---|---|---|
| A. Results from the archive | regenerates every table, figure and number of the report from the archived runs, after checking hashes and recomputing each run's threshold and metrics exactly | nothing | ≈ 2 min |
| B. Pipeline demo | runs the whole pipeline (data → features → graphs → training → threshold → evaluation → figures) on a small synthetic dataset; the outputs are labelled SYNTHETIC DEMO and are not benchmark results | nothing | ≈ 3 min |
| C. Full reproduction | exports the THEIA_E3 database, trains and evaluates both models for 1–5 seeds, aggregates the results and compares every number with the report; it can also evaluate the archived trained models without training | your own copy of the THEIA_E3 database and the Orthrus labels | ≈ 15 min + 25–35 min per model and seed |

Data for Part C (not redistributed here): download PIDSMaker's `theia_e3.dump` and restore it into PostgreSQL,
and take the Orthrus labels from the PIDSMaker repository. Then set the `psql` command and the label folder in the
notebook's settings cell. Details: [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md) §2.

**Configuration used for the reported results:** one CPU node per run on the UBC ARC Sockeye cluster, with 8
cores (Intel Xeon Gold 6130), at most 1.3 GB of memory used, Python 3.9.25 and PyTorch 2.5.1+cpu; no GPU. MLP
trained in 25–27 min, GraphSAGE in 33–36 min. The Slurm scripts used, mapped to the notebook steps, are in
[`cluster/`](cluster/README.md).

Tests: `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests`.

## What was verified

| Check | Result |
|---|---|
| Data export re-run from the database | 675/675 files bit-identical to the original export |
| All 10 archived models re-scored in a new job | every node score, threshold and metric identical |
| Seed 42 retrained from scratch, both models | checkpoints, loss histories and score files bit-identical |
| Notebook Parts A and B in a fresh clone with a new environment (commit `e560220`) | completed without errors; Part A reproduces every reported number (0 of 980 differ); retraining bit-identical; 43/43 tests pass |

Commit IDs cited in the docs and run records are the original ones; see [`docs/COMMIT_IDS.md`](docs/COMMIT_IDS.md) for
their IDs in this history. Seeds 43–46 were not retrained; their archived models were re-scored. Records are in `results/verification/`; see
[`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md) §5 and §7 (determinism).

## Repository structure

```
notebooks/reproduce.ipynb   the reproduction pipeline (entry point)
src/engr501/                project code used by the notebook
  data.py features.py models.py metrics.py experiment.py   loader, features, models, metrics, training/evaluation
  export.py      read-only database export      synthetic.py   synthetic demo data
  validate.py    export validation               archive.py     run archiving (lossless compact scores)
  results.py     tables, figures, numbers         verify.py / compare.py   checks against the archive
  pipeline.py    notebook-level steps            envcheck.py    environment check
configs/        core.json + core_seed43..46.json (reported runs), export_core.json, quickstart.json, label hashes
models/         the ten trained checkpoints
results/runs/   per-run records of the reported runs (config, history, threshold, evaluation, scores, hashes)
results/final/  tables, figures, numbers.json / numbers.tex used by the report and slides
results/export/ manifest, queries and totals of the export used (job 14049209)
results/diagnostics/, results/verification/   node-level context; reproduction evidence
results/core_seed42, core_seeds, pilot_*, smoke_*, inspection/   historical records (2026-11-12..16)
cluster/        how the author ran the same steps on a Slurm cluster (scripts, configuration, job IDs)
tests/          unit and integration tests
docs/           EXPERIMENTS, RESULTS, REPRODUCIBILITY, REPORT_PROVENANCE, dataset notes; docs/development/ = history
```

## Limitations

- One dataset (THEIA_E3) with two attacks and 118 attack nodes. Five seeds show the size of the seed variance,
  but cannot establish small detection differences; no significance is claimed.
- Offline full-window context: not causal or streaming detection.
- Orthrus labels are not exhaustive, so false positives are *apparent* false positives.
- Node attributes are static final-state values.
- GraphSAGE has about 1.8× the MLP's parameters. This is disclosed, not matched.
- Simplifications relative to PIDSMaker: hashed features instead of word2vec, a node-level objective, and no
  dropout or early stopping.

## References and attribution

- PIDSMaker: T. Bilot, B. Jiang and T. Pasquier, "PIDSMaker: Building and Evaluating Provenance-based Intrusion
  Detection Systems," KDD '26, 2026; and T. Bilot, B. Jiang, Z. Li, N. El Madhoun, K. Al Agha, A. Zouaoui and
  T. Pasquier, "Sometimes Simpler is Better: A Comprehensive Analysis of State-of-the-Art Provenance-Based Intrusion
  Detection Systems," USENIX Security 2025. <https://github.com/ubc-provenance/PIDSMaker> (Apache-2.0). This project
  uses PIDSMaker's THEIA_E3 database dump, its Orthrus ground truth and its evaluation conventions; it contains no
  PIDSMaker code.
- Orthrus ground truth: B. Jiang, T. Bilot, N. El Madhoun, K. Al Agha, A. Zouaoui, S. Iqbal, X. Han and T. Pasquier,
  "ORTHRUS: Achieving High Quality of Attribution in Provenance-based Intrusion Detection Systems," USENIX Security
  2025. <https://github.com/ubc-provenance/orthrus>
- DARPA Transparent Computing Engagement 3 data: <https://github.com/darpa-i2o/Transparent-Computing>.
- GraphSAGE: W. Hamilton, R. Ying, J. Leskovec, NeurIPS 2017. The full bibliography is in the report.

If you build on this project, please also cite the works it relies on. The citations requested by
the PIDSMaker and Orthrus repositories are:

```bibtex
@inproceedings{bilot2026pidsmaker,
  title={PIDSMaker: Building and Evaluating Provenance-based Intrusion Detection Systems},
  author={Bilot, Tristan and Jiang, Baoxiang and Pasquier, Thomas},
  booktitle={Proceedings of the 32nd ACM SIGKDD Conference on Knowledge Discovery and Data Mining (KDD '26)},
  year={2026}
}
@inproceedings{bilot2025simpler,
  title={{Sometimes Simpler is Better: A Comprehensive Analysis of State-of-the-Art Provenance-Based Intrusion Detection Systems}},
  author={Bilot, Tristan and Jiang, Baoxiang and Li, Zefeng and El Madhoun, Nour and Al Agha, Khaldoun and Zouaoui, Anis and Pasquier, Thomas},
  booktitle={Security Symposium (USENIX Sec'25)},
  year={2025},
  organization={USENIX}
}
@inproceedings{jiang2025orthrus,
  title={{ORTHRUS: Achieving High Quality of Attribution in Provenance-based Intrusion Detection Systems}},
  author={Jiang, Baoxiang and Bilot, Tristan and El Madhoun, Nour and Al Agha, Khaldoun and Zouaoui, Anis and Iqbal, Shahrear and Han, Xueyuan and Pasquier, Thomas},
  booktitle={Security Symposium (USENIX Sec'25)},
  year={2025},
  organization={USENIX}
}
```

Course guidance from the instructor: workflow completeness and quality matter more than high detection performance.
