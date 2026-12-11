# Does graph context help? MLP vs. GraphSAGE for node anomaly detection on DARPA THEIA_E3

ENGR 501 Deep Learning course project, UBC Okanagan. A controlled comparison of two node anomaly detectors
trained only on benign activity, on a real provenance graph. Both share data, features, objective, training and
threshold. **The only difference is whether the encoder can aggregate neighbours inside each 15-minute
window.**

**The complete reproduction pipeline is one Jupyter notebook: [`notebooks/reproduce.ipynb`](notebooks/reproduce.ipynb).**
It runs on an ordinary computer with a CPU; no GPU or cluster is needed.

| Deliverable | Location |
|---|---|
| Reproduction pipeline | [`notebooks/reproduce.ipynb`](notebooks/reproduce.ipynb) + the package [`src/engr501/`](src/engr501/) |
| Trained models | [`models/<model>_s<seed>/best.pt`](models/) (ten checkpoints, SHA-256 in `results/runs/*/run.json`) |
| Results | [`docs/RESULTS.md`](docs/RESULTS.md); tables, figures, numbers in [`results/final/`](results/final/README.md) |
| Details | [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md), [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md), [`docs/REPORT_PROVENANCE.md`](docs/REPORT_PROVENANCE.md) |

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
| Recall in the top 1,000 test nodes | 0.080 ± 0.128 | **0.202 ± 0.135** | 4/5 (1 tie) |
| Test PR-AUC | 0.0058 ± 0.0070 | **0.0104 ± 0.0102** | 4/5 |
| Test ROC-AUC | 0.858 ± 0.046 | **0.880 ± 0.057** | 3/5 |

1. **Graph context gives a better model of benign behaviour.** GraphSAGE reaches a lower validation loss in
   every seed: neighbourhood information carries real behavioural signal.
2. **It surfaces attack artifacts at the top of the ranking.** Seven attack artifacts are in GraphSAGE's top
   1,000 in all five seeds; for the MLP, none are.
3. **Multi-seed evaluation is essential.** Seed 42 alone would have suggested an 18× PR-AUC gain; five paired
   seeds give the reliable picture.
4. **Calibration, not the encoder, is the bottleneck.** PIDSMaker's `max_val_loss` threshold is set by a single
   rare benign validation node in every run, which explains why threshold-based alerts are rare for both models.
5. **Takeaway.** A better benign model is not automatically a better threshold-based detector; robust
   calibration deserves the same attention as the encoder.

## Reproduce

**1. Install** (Python 3.9–3.12; CPU-only PyTorch, no GPU needed)

```bash
git clone https://github.com/Ahasirly/ENGR501_Provenance.git && cd ENGR501_Provenance
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**2. Regenerate the results and run the pipeline demo.** Open the notebook and choose *Run All*:

```bash
.venv/bin/jupyter lab notebooks/reproduce.ipynb
```

- **Part A** verifies the archived runs and regenerates every table, figure and number of the report.
- **Part B** runs the complete pipeline (data → features → graphs → training → threshold → evaluation →
  figures) on a small synthetic dataset.

**3. Reproduce the experiments on THEIA_E3** (notebook Part C)

1. Download PIDSMaker's `theia_e3.dump`, restore it into PostgreSQL, and take the Orthrus labels from the
   PIDSMaker repository ([`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md) §2).
2. In the notebook's *Settings* cell, set `PSQL` to a command that reaches the database and `ORTHRUS_GT_DIR`
   to the label folder.
3. Set `RUN_EXPORT = True` and `RUN_TRAINING = True`, and choose the seeds (`SEEDS = [42, 43, 44, 45, 46]` for the
   full study).
4. *Run All*. The notebook exports and validates the data, trains and evaluates both models, aggregates the
   results and compares every number with the report. To evaluate the trained models in `models/` instead of
   training, set `RUN_RESCORE = True`.

**Tests:** `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests`

**Configuration used for the reported results:** UBC ARC Sockeye, one CPU node per run (8 cores, Intel Xeon
Gold 6130), Python 3.9.25, PyTorch 2.5.1+cpu. The equivalent Slurm scripts are in [`cluster/`](cluster/README.md).

## Verified reproducibility

| Check | Result |
|---|---|
| Data export re-run from the database | 675/675 files bit-identical |
| All ten trained models re-evaluated | identical node scores, thresholds and metrics |
| Both seed-42 models retrained from scratch | bit-identical checkpoints, loss histories and scores |
| Notebook in a fresh clone and a new environment | every reported number reproduced (980/980); 43/43 tests pass |

Records: [`results/verification/`](results/verification/); method: [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md).

## Repository structure

```
notebooks/reproduce.ipynb   end-to-end reproduction pipeline
src/engr501/                project package
  data.py, features.py, models.py      data loading, node features, MLP and GraphSAGE
  experiment.py, metrics.py            training, threshold, evaluation
  export.py, validate.py               database export and validation
  archive.py, results.py               run archive, tables, figures and report numbers
  verify.py, compare.py, pipeline.py   reproduction checks and notebook steps
  synthetic.py, envcheck.py            synthetic demo data, environment check
configs/        experiment and export configurations
models/         ten trained checkpoints (two models × five seeds)
results/        per-run records, final tables and figures, diagnostics, verification records,
                and the development runs (smoke test, pilot, first seed)
cluster/        Slurm scripts for the same steps on an HPC cluster
tests/          unit and integration tests
docs/           experiment design, results, reproducibility, report provenance, project log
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

This project uses PIDSMaker's THEIA_E3 database dump, its Orthrus ground truth and its evaluation conventions
(<https://github.com/ubc-provenance/PIDSMaker>, Apache-2.0). It contains no PIDSMaker code.

1. T. Bilot, B. Jiang, and T. Pasquier, "PIDSMaker: Building and evaluating provenance-based intrusion detection
   systems," in *Proc. ACM SIGKDD Conference on Knowledge Discovery and Data Mining (KDD)*, 2026.
2. T. Bilot *et al.*, "Sometimes simpler is better: A comprehensive analysis of state-of-the-art provenance-based
   intrusion detection systems," in *Proc. USENIX Security Symposium (USENIX Security)*, 2025.
3. B. Jiang *et al.*, "ORTHRUS: Achieving high quality of attribution in provenance-based intrusion detection
   systems," in *Proc. USENIX Security Symposium (USENIX Security)*, 2025.
4. DARPA Information Innovation Office, "Transparent Computing Engagement 3 data release," 2018. [Online].
   Available: <https://github.com/darpa-i2o/Transparent-Computing>
5. W. L. Hamilton, R. Ying, and J. Leskovec, "Inductive representation learning on large graphs," in *Proc.
   Advances in Neural Information Processing Systems (NeurIPS)*, 2017.

The report contains the full bibliography.
