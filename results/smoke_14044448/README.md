# Real-data smoke rerun 14044448 (2026-11-15): PIDSMaker-aligned method

**Engineering check on a partial subset. These are not benchmark results and must not be
used for tuning or reported as final performance.**

| Item | Value |
|---|---|
| Code | commit `7918181`: 1,024-group time-ordered update batches; `max_val_loss` threshold |
| Export | same as run 14044276: job 14044085 (`engr501/exports/theia_e3/smoke_14044085/`) |
| Job | `skylake`, 4 CPUs; 5 min 55 s wall total; exit 0:0; tests 17/17 in-job |

| Model | Updates/epoch | Train loss e1 → e2 | Val loss e1 → e2 | Threshold | TP | FP | Precision | Recall | PR-AUC |
|---|---|---|---|---|---|---|---|---|---|
| MLP | 8 | 2.682 → 2.623 | 2.598 → 2.511 | 2.791 | 24 | 1,552 | 0.015 | 0.203 | 0.017 |
| GraphSAGE | 8 | 2.613 → 2.532 | 2.517 → 2.375 | 2.888 | 0 | 0 | — (no alerts; recorded as 0.0) | 0.000 | 0.023 |

Test population: 46,687 nodes, 118 Orthrus positives (base rate 0.0025). Parameters 32,079 / 58,895.

## Interpretation

- The new code path runs end to end on real data: per-batch updates, `max_val_loss` calibration
  (validation alert rate 0 by construction) and evaluation.
- The 4 smoke train windows hold 6,748 groups, so 1,024-group batches give only 2 updates per
  window, 8 per epoch. The models are still barely trained, though both validation losses fell
  further than in run 14044276 (MLP 2.511 vs 2.581; GraphSAGE 2.375 vs 2.479).
- Detection numbers here carry no information about MLP versus GraphSAGE.
- Training wall time (4.4 s / 1.0 s) is far below run 14044276 (51 s / 26 s). The earlier
  run probably also measured slow scratch I/O; treat these timings as rough.
