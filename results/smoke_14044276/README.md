# Real-data smoke run 14044276 (2026-11-15)

**Engineering check on a partial subset. These are not benchmark results and must not be
used for tuning or reported as final performance.**

> Superseded method: this run used the original one-update-per-window training and the
> 99th-percentile threshold. Both were replaced on 2026-11-15 by PIDSMaker-style 1,024-group
> update batches and the `max_val_loss` threshold (see `docs/PROGRESS.md`).

| Item | Value |
|---|---|
| Code | commit `051df41` (snapshot in `engr501/runs/smoke_14044276/code/`) |
| Export | job 14044085, `engr501/exports/theia_e3/smoke_14044085/`; dump MD5 `ec1448a25269b0b903c1cfdf182c42c1`; 15/15 SHA-256 checks re-verified |
| Windows | 12 × 15 min: 4 train (74,442 events), 2 val (9,428), 6 test (502,438); 48,107 nodes |
| Environment | torch 2.5.1+cpu, numpy 1.26.4 (`environment.lock.txt`) |
| Job | `skylake` node se020, 4 CPUs; 15 min 39 s wall total; exit 0:0 |
| Tests in job | 14/14 passed, no skips |

## Run outputs (smoke config: 2 epochs, seed 42, width 64)

| Model | Params | Train wall (s) | Peak RSS (MiB) | Train loss e1 → e2 | Val loss e1 → e2 | Threshold |
|---|---|---|---|---|---|---|
| MLP | 32,079 | 51.0 | 266 | 2.691 → 2.651 | 2.631 → 2.581 | 2.823 |
| GraphSAGE | 58,895 | 26.5 | 268 | 2.623 → 2.575 | 2.552 → 2.479 | 2.800 |

Test population: 46,687 nodes, 118 Orthrus positives (all 118 GT nodes present).

| Model | TP | FP | FN | Precision | Recall | F1 | PR-AUC | Apparent FPR |
|---|---|---|---|---|---|---|---|---|
| MLP | 66 | 3,334 | 52 | 0.019 | 0.559 | 0.038 | 0.030 | 0.0716 |
| GraphSAGE | 0 | 2 | 118 | 0.000 | 0.000 | 0.000 | 0.032 | 0.00004 |

Positive base rate is 118 / 46,687 = 0.0025.

## What this run shows, and what it does not

- The end-to-end workflow now runs on real data: export, loading, feature encoding, both
  models, training, checkpoint selection, calibration, evaluation and comparison all completed
  with consistency checks.
- The models are almost untrained: 4 train windows × 2 epochs = **8 Adam updates** each. Losses
  remain near the uniform 15-class value ln(15) = 2.708. The detection numbers therefore say
  nothing about MLP versus GraphSAGE.
- The calibration set has only 117 benign-validation nodes, so the 99th-percentile threshold
  rests on one or two nodes (`val_alert_rate` 1/117). This instability explains why the two models'
  alert counts differ so much (3,400 vs 2). The full validation period is needed before alert-based
  metrics are meaningful; PR-AUC does not depend on the threshold.
- Training wall time and memory are small; full-period resources should be sized from these.

Checkpoints and score CSVs stay in scratch; their hashes are in `external_artifacts.sha256`.
