# Seed replicates 42–46 (2026-11-16): same configuration, only the seed changes

> **Archive note (2026-11-19).** Written on 2026-11-16 from the original score CSVs. The per-run
> folders `core_s<seed>_<model>_<job>/` listed below now live, byte-identical, in
> [`results/runs/<model>_s<seed>/`](../runs/) together with checkpoints (`models/`) and lossless score
> archives. `aggregate/` is unchanged; workflow C (`scripts/reproduce_results.py`) reproduces its
> per-run values exactly (tested). Current summary: [docs/RESULTS.md](../../docs/RESULTS.md).

| Item | Value |
|---|---|
| Configs | `configs/core.json` (seed 42) and `configs/core_seed43..46.json` (committed in `aae62ca` before any test result was seen) |
| Code | Seed 42: commit `a8522df`. Seeds 43–46: commit `1b69cc2`, whose `src/` is identical to `a8522df` (that diff only adds configs, the pilot record and `scripts/aggregate_seeds.py`). `repo_status.txt` = 1 because `results/core_seed42/` was untracked at submission; no code was modified. |
| Export | `engr501/exports/theia_e3/core_14049209` (same for all runs) |
| Jobs (all COMPLETED, exit 0, 19/19 in-job tests OK) | MLP: 14049480 (s43), 14049481 (s44), 14049482 (s45), 14049483 (s46), 34–37 min each. GraphSAGE: 14049484–14049487, 44–46 min each. Seed 42: 14049272 / 14049273 (`../core_seed42/`). |
| Per-run records | `core_s<seed>_<model>_<jobid>/`: config, metadata, history, threshold, evaluation, environment lock, tests log, checkpoint/score hashes |
| Aggregates | `aggregate/seeds_summary.{md,json}` (`scripts/aggregate_seeds.py`), `aggregate/rank_metrics.{md,json}` (`scripts/rank_metrics.py`), `aggregate/threshold_sensitivity.{md,json}` (`scripts/threshold_sensitivity.py`) |

All numbers below are mean ± sample std [min, max] over 5 seeds; test set 701,313 nodes, 118 positives.

## Primary protocol (`max_val_loss`, strict >)

| Model | PR-AUC | F1 | Alerts | TP total over seeds | Best val loss |
|---|---|---|---|---|---|
| MLP | 0.0058 ± 0.0070 [0.0004, 0.0157] | 0.011 ± 0.025 [0, 0.056] | 21 ± 25 [1, 64] | 4 (all in seed 45) | 1.235 ± 0.055 [1.172, 1.291] |
| GraphSAGE | 0.0104 ± 0.0102 [0.0017, 0.0241] | 0 in every seed | 97 ± 89 [1, 211] | 0 | 1.004 ± 0.051 [0.937, 1.067] |

Per seed (PR-AUC, MLP / GraphSAGE): 42: 0.0013 / 0.0241; 43: 0.0004 / 0.0024; 44: 0.0108 / 0.0186;
45: 0.0157 / 0.0054; 46: 0.0006 / 0.0017. GraphSAGE has the higher PR-AUC in 4/5 paired seeds, but the
paired difference (+0.0047 ± 0.0120) is smaller than its spread. **Seed 42 was GraphSAGE's best seed on
every ranking measure**, so the single-seed comparison (PR-AUC 18× MLP) overstated the gap.

The only nonzero F1 is MLP seed 45: 24 alerts, 4 TP (the `/var/log/mail` implant file and three processes
executing it), 20 FP (mostly port-80 netflows from 128.55.12.110, plus `/dev/pts/2`).

**The threshold is always one benign validation node:** `/dev/pts/0` (`MODIFY_FILE_ATTRIBUTES`, see
`../core_seed42/diagnostics/`) in 6/10 runs (MLP 42, 43, 45, 46; GraphSAGE 42, 45), and a port-80 netflow
from 128.55.12.110 in the other 4. Thresholds range 16.6–28.2 and primary-protocol alert counts 1–211.

## Benign modelling (robust)

GraphSAGE has the lower best validation loss in **5/5** seeds; paired Δ = −0.230 ± 0.076 [−0.321, −0.131].
This is the only comparison whose sign does not change across seeds.

## Threshold-free ranking (secondary; `aggregate/rank_metrics.md`)

| Model | ROC-AUC | Median positive rank | Recall@1k | Recall@10k | Positives in top 1k in all 5 / any seed |
|---|---|---|---|---|---|
| MLP | 0.858 ± 0.046 [0.785, 0.893] | 81,545 [22,044, 146,076] | 0.080 [0.000, 0.305] | 0.186 [0.017, 0.432] | 0 / 40 |
| GraphSAGE | 0.880 ± 0.057 [0.794, 0.945] | 54,024 [2,001, 137,277] | 0.202 [0.085, 0.381] | 0.397 [0.144, 0.703] | 7 / 65 |

Paired by seed: GraphSAGE ROC-AUC higher in 3/5 (+0.062, +0.103, +0.025, −0.033, −0.045); median positive
rank better in 3/5; recall@1k higher in 4/5 and tied in 1 (seed 44, 0.305 each). The top of the ranking
favours GraphSAGE more consistently than the bulk does.

## Pre-specified benign-quantile grid (secondary; `aggregate/threshold_sensitivity.md`)

At q = 0.999, TP by seed (MLP / GraphSAGE): 9/32, 5/4, 3/32, 6/28, 3/27, so GraphSAGE has more TP in 4/5
seeds. But its alert count is unstable (526–40,969 vs MLP 718–27,576), and its F1 is higher in only
3/5 seeds (42: 0.093 vs 0.004; 43: 0.012 vs 0.0004; 44: 0.099 vs 0.007; 45: 0.008 vs 0.014; 46: 0.001 vs 0.002).
Quantile 0.999 was not used to select anything.

## Interpretation (for the report)

- Neighbourhood context consistently improves benign behaviour modelling (validation loss, 5/5).
- It tends to improve the top of the attack ranking (recall@1k 4/5 higher, 1 tie; 7 positives in GraphSAGE's
  top 1k in every seed vs 0 for MLP), but the PR-AUC/ROC-AUC advantage is **not robust** over 5 seeds.
- Under the PIDSMaker `max_val_loss` protocol neither model is a working detector (4 TP over 10 runs).
- Seed variance is of the same order as the model difference, which matches PIDSMaker's reported seed
  instability. Five seeds cannot establish a detection difference; they can establish the benign-loss
  difference and the calibration fragility.
- Observation only, not used for selection: across GraphSAGE seeds, best validation loss and PR-AUC
  have nearly the same ordering (Spearman 0.9, n = 5); for MLP the relation is weak (0.3).
