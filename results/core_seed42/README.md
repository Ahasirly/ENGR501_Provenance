# Full-period core run, seed 42 (2026-11-16): primary pre-specified experiment

> **Archive note (2026-11-19).** This is the historical single-seed write-up from 2026-11-16. The
> per-model records formerly in `mlp/` and `graphsage/` here are now in
> [`results/runs/mlp_s42/`](../runs/mlp_s42/run.json) and [`results/runs/graphsage_s42/`](../runs/graphsage_s42/run.json)
> (byte-identical copies, plus checkpoints in `models/` and lossless score archives). The five-seed
> results in [docs/RESULTS.md](../../docs/RESULTS.md) supersede the single-seed interpretation below;
> seed 42 turned out to be GraphSAGE's best seed. `analysis/`, `diagnostics/` and `comparison.csv` are unchanged.

| Item | MLP | GraphSAGE |
|---|---|---|
| Slurm job | 14049272 (37 min) | 14049273 (42 min) |
| Run dir | `engr501/runs/core_mlp_14049272/mlp` | `engr501/runs/core_graphsage_14049273/graphsage` |
| Code / config | commit `a8522df`, `configs/core.json` (10 epochs, seed 42, lr 1e-3, wd 1e-5, batch 1,024 groups, `max_val_loss`) | same |
| Export | `engr501/exports/theia_e3/core_14049209` (job 14049209) | same |
| In-job tests | 19/19 OK | 19/19 OK |
| Parameters | 32,079 | 58,895 |
| Updates | 3,112 / epoch, 31,120 total | 3,112 / epoch, 31,120 total |
| Training wall time | 1,596 s | 1,967 s |
| Peak RSS | 1.18 GiB | 1.28 GiB |
| Best epoch (val loss) | 10 (val 1.2580) | 8 (val 0.9372) |
| Final train loss | 1.1822 | 0.7250 |

Data: train 18.60M events / 3.09M groups (203 windows); val 0.71M / 0.22M (39);
test 17.55M / 3.81M (211). Evaluated test nodes 701,313, of which 118 are Orthrus positives
(base rate 0.000168); validation nodes 34,510.

## Primary results (pre-specified protocol: `max_val_loss`, strict >)

| Model | Threshold | Alerts | TP | FP | Precision | Recall | F1 | PR-AUC |
|---|---|---|---|---|---|---|---|---|
| MLP | 17.394 | 7 | 0 | 7 | 0 | 0 | 0 | 0.0013 |
| GraphSAGE | 21.339 | 1 | 0 | 1 | 0 | 0 | 0 | **0.0241** |

Neither model detects any attack node at the PIDSMaker threshold. Ranking quality differs
strongly: GraphSAGE's PR-AUC is 143× the base rate (MLP: 8×). Median positive rank is 1,996 of
701,313 for GraphSAGE (top 0.28 %) vs 73,821 for MLP (top 10.5 %). Precision@1000 is 0.045 vs 0.004.
See `analysis/summary.md`, `analysis/pr_curves.svg`, `analysis/score_hist_*.svg` and
`analysis/loss_curves.svg`.

## Why recall is zero (diagnostics job 14049488, `diagnostics/`)

- For **both** models, the threshold is the score of a single benign validation node: `/dev/pts/0`
  as the target of `EVENT_MODIFY_FILE_ATTRIBUTES`, an operation that is effectively absent from
  training (0.0000 % of train events, 0.0025 % of val). The model has never seen the class, so its
  cross-entropy is extreme (17.4 / 21.3). The next-highest validation scores are 15.0 (MLP) and 13.0
  (GraphSAGE), but the max rule uses only the extreme value.
- The highest positive scores are 15.9 (MLP) and 14.8 (GraphSAGE), both below the threshold.
- Benign validation and test top scores are dominated by rare operations: `CLONE` and `EXECUTE`
  (val), and `UNLINK` / `WRITE` / `WRITE_SOCKET_PARAMS` (test, e.g. man-db cache cleanup under
  `/var/cache/man`).
- There is a strong **benign distribution shift across days**: `READ_SOCKET_PARAMS` is 19.8 % of
  training events but 0.9 % of val/test; `UNLINK` is 0.96 % of train but 0.0015 % of val.
- Recomputed node scores equal the saved ones exactly (max abs diff 0.0, same node sets): the
  evaluation is reproducible.
- Positives are 96 subjects, 11 files, 11 netflows. GraphSAGE's max for 65 positives comes from
  a subject's `SENDTO` toward a netflow; MLP's most common positive max is `CLONE` (45). The top-ranked
  positives are attack artifacts: `/var/log/mail` executed (rank 32 GraphSAGE / 39 MLP),
  `/etc/firefox/native-messaging-hosts/gtcache`, `passwordfile.dat`, and connections to `141.43.176.203`.

## Secondary: threshold sensitivity (pre-specified benign-val quantiles; `analysis/threshold_sensitivity.md`)

| Model | q | Alerts | TP | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| MLP | 0.999 | 4,819 | 9 | 0.0019 | 0.076 | 0.0036 |
| GraphSAGE | 0.999 | 574 | 32 | 0.0557 | 0.271 | 0.0925 |
| MLP | 0.99 | 44,159 | 34 | 0.0008 | 0.288 | 0.0015 |
| GraphSAGE | 0.99 | 7,611 | 81 | 0.0106 | 0.686 | 0.0210 |

These alternatives were not used to select anything, and they are not the primary result. At
every quantile GraphSAGE has more TP and fewer FP than MLP.

## Training behavior

MLP: train loss flattens at about 1.18 from epoch 3, while validation keeps falling (1.485 → 1.258);
the decrease is spread over many validation windows. GraphSAGE: train 0.971 → 0.725; validation is
non-monotone (min 0.937 at epoch 8, 1.002 at epoch 10). Both losses are finite and far below the
uniform 2.708. Validation loss above train loss for both models fits the day-level distribution shift.

Checkpoint hashes: `*/external_artifacts.sha256`. Seed replicates 43-46 are reported separately.
