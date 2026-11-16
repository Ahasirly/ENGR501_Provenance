# ENGR 501 report draft material: MLP vs GraphSAGE on THEIA_E3

Working draft for the formal report, not the report itself. All planned experiments are complete; every number comes from a saved artifact
named next to it. Write the final Methods from this file, the README and the code, not
from the original proposal.

## 1. Methodology

### 1.1 Task

Offline node-level anomaly detection on provenance graphs. A model is trained only on
benign-period activity to predict, for every event, the operation type (15 classes, fixed
from the schema) from the embedding of each endpoint node. At test time a node's
anomaly score is its largest prediction error. Nodes in the Orthrus ground truth are
positives and all other evaluated test nodes are negatives (PIDSMaker convention).

The detection is **offline and window-level**. Within each 15-minute window the full
window graph (including edges that occur after a given event) is available to the encoder.
This is the same window-batch setting PIDSMaker uses for evaluation; it is not online or
causal detection, and the report must not describe it as such.

### 1.2 Graph construction

- Database: PIDSMaker THEIA_E3 PostgreSQL dump (MD5 `ec1448a25269b0b903c1cfdf182c42c1`),
  restored read-only into a disposable node-local database for each export job.
- Nodes: subjects (processes), files and netflows. Edges: events, direction as stored by
  PIDSMaker (information flow).
- Windows: aligned 15-minute windows (`timestamp_rec // 900 s`).
- Within each window, events with identical `(src, dst, operation)` are compressed into one
  group carrying its multiplicity `count` and earliest timestamp. Because the model has no
  dropout and no randomness at the event level, the multiplicity-weighted loss over groups
  equals the per-event loss exactly, and so do node max scores.

### 1.3 Node features (shared by both models; 355 dimensions)

Node type one-hot (3) plus four field-separated hashed bag-of-token blocks: path (128),
command line (128), remote address (64) and remote port (32). Tokens are case-preserving
lexical tokens, hashed deterministically with SHA-256; each block is L2-normalized; missing
values get an explicit token. The encoding is stateless: nothing is fitted on any split.
There are no identifiers, timestamps, degrees, operation types or labels in the inputs.
This uses the same attribute fields as PIDSMaker's Orthrus node labels
(`subject: type, path, cmd_line; file: type, path; netflow: type, remote_ip, remote_port`)
but replaces word2vec with hashing, so no embedding is trained on any split.

### 1.4 Models

| | MLP | GraphSAGE |
|---|---|---|
| Encoder | 2 × [Linear(·, 64) → ReLU] | 2 × [self Linear(·, 64) + neighbor Linear(mean of neighbors) → ReLU] |
| Graph input | none | binary, undirected, within-window adjacency, no self loops, row-normalized mean |
| Prediction head | Linear(64, 64) → ReLU → Linear(64, 15) | identical |
| Parameters | 32,079 | 58,895 |

Operation types and multiplicities never enter message passing. The head sees only the
node's own embedding, never the partner's. The only difference between the two models is
therefore whether the encoder can aggregate in-window neighbor features. GraphSAGE has
more parameters because of its neighbor weights; this is disclosed, not matched.

### 1.5 Objective and optimization

For each group, cross-entropy of the operation is computed independently at the source and
destination embeddings and averaged; groups are weighted by multiplicity. Adam (lr 1e-3,
weight decay 1e-5), seed 42, 10 epochs, no dropout, no early stopping.

**Batching (aligned with PIDSMaker after review, commit `7918181`).** Within each window,
groups are ordered by first event time and split into contiguous batches of 1,024 groups.
Each batch makes one Adam update with the event-weighted mean loss of that batch, the
counterpart of PIDSMaker's `intra_graph_batching.edges.intra_graph_batch_size: 1024`.
Unlike PIDSMaker, which builds a separate small graph per batch, embeddings are recomputed
over the **whole window graph** before each batch's update. This keeps GraphSAGE's
neighborhood the full window rather than the batch.

Windows are visited in time order every epoch for both models. The checkpoint with the
lowest event-weighted benign-validation loss is kept.

### 1.6 Scoring, calibration and metrics

- Node score: the maximum, over all evaluated windows of the split, of the node's own
  incident-operation cross-entropies (as source or destination).
- Threshold: PIDSMaker `max_val_loss` with alpha 1.0, i.e. the largest benign-validation
  loss, which equals the maximum validation node score. It is computed and saved before
  any test window is scored. Alert iff score > threshold (strict, as in PIDSMaker).
- Metrics: Precision, Recall, F1 and PR-AUC (average precision with tied scores grouped),
  plus confusion counts. With zero alerts, precision is reported as 0.0. The ground-truth file is
  opened only inside evaluation, after the threshold is frozen.
- Test labels are never used for training, checkpoint selection, threshold selection or
  any configuration choice. All configurations were fixed before any full-period test score
  was computed.

## 2. Experimental setup

| Split | Dates (ET) | Notes |
|---|---|---|
| Train | 04-03 to 04-05 | PIDSMaker train dates are 04-02 to 04-08; only 04-03 to 04-05 contain events |
| Validation | 04-09 | Benign; used for checkpoint selection and threshold |
| Test | 04-10, 04-12, 04-13 | Attacks: Firefox_Backdoor_Drakon_In_Memory (04-10), Browser_Extension_Drakon_Dropper (04-12); 04-13 holds a failed, unlabelled attempt |
| Unused | 04-11 | As in PIDSMaker |

Full calendar days are exported (`configs/export_core.json`, 672 windows); windows without
events are kept as header-only files and skipped. Ground truth: PIDSMaker Orthrus
`E3-THEIA` node files for the two attacks listed (118 unique nodes in the smoke check).

Compute: UBC ARC Sockeye `skylake` CPU nodes, PyTorch 2.5.1+cpu, NumPy 1.26.4, Python 3.9,
deterministic algorithms enabled; one Slurm job per model.

Full-period export (job 14049209; 1,066,774 node records):

| Split | Non-empty windows | Events | Groups | Evaluated nodes | Positives |
|---|---|---|---|---|---|
| Train | 203 | 18,602,775 | 3,093,894 | 414,143 | not used |
| Val | 39 | 712,059 | 216,461 | 34,510 | 0 (benign) |
| Test | 211 | 17,554,093 | 3,805,943 | 701,313 | 118 (base rate 0.000168) |

Per-day event totals match the earlier independent inspection exactly. Largest window:
2,504,860 events (04-10 14:15 ET). Operation classes are highly imbalanced and shift between
days, e.g. `READ_SOCKET_PARAMS` is 19.8 % of train events but 0.9 % of val/test, `UNLINK` 0.96 % of
train but 0.0015 % of val, and `MODIFY_FILE_ATTRIBUTES` is essentially absent from train
(full table: `results/core_seed42/diagnostics/*/diagnostics.json`).

## 3. Differences from PIDSMaker (state these explicitly)

| Aspect | PIDSMaker Orthrus (non-snooped, tuned THEIA_E3) | This project |
|---|---|---|
| Encoder | TGN + graph attention | MLP vs mean GraphSAGE (2 layers, width 64) |
| Node features | word2vec on attribute tokens | stateless hashed tokens of the same fields |
| Objective | edge-type prediction from src/dst embeddings | each endpoint predicts the operation from its own embedding |
| Batch | 1,024 consecutive edges, separate subgraph per batch | 1,024 time-ordered groups, embeddings over full window |
| Duplicate edges | consecutive duplicates fused | all `(src,dst,op)` duplicates in a window grouped, multiplicity kept |
| Window | 15 min (tuned config: 5 min) | 15 min |
| Regularization | dropout 0.3, early stopping (patience 3), 12 epochs | none, 10 epochs |
| Threshold | `max_val_loss` | `max_val_loss` (same) |
| Post-processing | k-means on top alerts (disabled in non-snooped) | none |

The grouped-edge batching means that one 1,024-group batch may correspond to many more
than 1,024 raw events, so we perform fewer updates per epoch than PIDSMaker on the same data.

## 4. Implementation validation

- 19 unit tests cover feature rules, checksums and calendar
  splits, label isolation, multiplicity-weighted loss and node max scores, GraphSAGE-only
  connectivity, time ordering of groups, one optimizer update per batch, `max_val_loss`
  configuration, exact resume after interruption, tie-aware metrics, and the SQL export path
  plus byte-exact range splitting on a SQLite fixture. All pass in every Slurm job.
- The range-query exporter reproduced the original per-window export bit for bit (15/15
  files, job 14049208). A diagnostics re-scoring reproduced every saved node score exactly.
- Real-data smoke runs 14044276 (old method) and 14044448 (current method) completed end to
  end on a 12-window subset; see `results/smoke_*/README.md`. They validate the pipeline
  only.

## 5. Results

### 5.1 Training (seed 42, 10 epochs, 31,120 updates per model)

| Model | Params | Final train loss | Best val loss (epoch) | Train time | Peak RSS |
|---|---|---|---|---|---|
| MLP | 32,079 | 1.182 | 1.258 (10) | 26.6 min | 1.18 GiB |
| GraphSAGE | 58,895 | 0.725 | 0.937 (8) | 32.8 min | 1.28 GiB |

Uniform guessing gives 2.708. GraphSAGE predicts benign incident operations much better
(validation loss −26 %), so neighborhood context carries real information about behavior.
Figure: `results/core_seed42/analysis/loss_curves.svg`.

### 5.2 Detection under the pre-specified protocol

| Model | Threshold | Alerts | TP | FP | Precision | Recall | F1 | PR-AUC |
|---|---|---|---|---|---|---|---|---|
| MLP | 17.394 | 7 | 0 | 7 | 0 | 0 | 0 | 0.0013 |
| GraphSAGE | 21.339 | 1 | 0 | 1 | 0 | 0 | 0 | 0.0241 |

Threshold-free ranking (same runs): median positive rank 73,821 (MLP) vs 1,996 (GraphSAGE)
of 701,313 nodes; precision@1000 0.004 vs 0.045; PR-AUC is 8× vs 143× the base rate.
Figures: `analysis/pr_curves.svg`, `analysis/score_hist_{mlp,graphsage}.svg`.

### 5.3 Secondary: benign-quantile threshold sensitivity

At the 99.9th benign-validation percentile, GraphSAGE raises 574 alerts with 32 TP (precision
0.056, recall 0.27, F1 0.093) and MLP raises 4,819 alerts with 9 TP (F1 0.004). At the 99th percentile:
GraphSAGE 81 TP / 7,530 FP, MLP 34 TP / 44,125 FP. The grid was fixed in advance and is not used
for selection.

### 5.4 Seed replicates (seeds 42–46, same configuration; `results/core_seeds/README.md`)

Configs for seeds 43–46 were committed before any test result was seen; only the seed changes.
Values are mean ± sample std [min, max] over 5 seeds.

| Model | Best val loss | PR-AUC | ROC-AUC | Recall@1k | TP at `max_val_loss` (all seeds) |
|---|---|---|---|---|---|
| MLP | 1.235 ± 0.055 [1.172, 1.291] | 0.0058 ± 0.0070 [0.0004, 0.0157] | 0.858 ± 0.046 | 0.080 [0.000, 0.305] | 4 (seed 45 only) |
| GraphSAGE | 1.004 ± 0.051 [0.937, 1.067] | 0.0104 ± 0.0102 [0.0017, 0.0241] | 0.880 ± 0.057 | 0.202 [0.085, 0.381] | 0 |

Paired by seed (GraphSAGE vs MLP): lower validation loss in 5/5 (Δ −0.23 ± 0.08); higher PR-AUC in
4/5 (Δ +0.005 ± 0.012); higher ROC-AUC in 3/5; higher recall@1k in 4/5, tied in 1. Seed 42 was GraphSAGE's
best seed on every ranking measure. At `max_val_loss`, F1 is 0 in 9/10 runs; MLP seed 45 raises 24 alerts
with 4 TP (the `/var/log/mail` implant file and three processes executing it). In every run the
threshold is a single benign validation node (`/dev/pts/0` in 6/10, a port-80 netflow in 4/10);
thresholds range 16.6–28.2 and alert counts 1–211. Tables: `results/core_seeds/aggregate/`.

## 6. Discussion

**Does neighborhood information help?** For modelling benign behavior, yes, robustly: GraphSAGE's
validation loss is lower in all five seeds (about −19 % on average). For ranking attack nodes the evidence
is directional but not robust. The seed-42 run suggested a large advantage (PR-AUC about 18× MLP's, median
positive rank about 37× better), but seed 42 turned out to be GraphSAGE's best seed. Over five seeds GraphSAGE
has higher PR-AUC in 4/5 and higher ROC-AUC in only 3/5, and the mean differences are smaller than the
seed-to-seed spread. The most consistent detection-side signal is at the very top of the ranking: GraphSAGE
places more positives in its top 1,000 nodes in 4/5 seeds (one tie), and 7 positives are in its top 1,000 in
every seed (MLP: none). Both models share features, objective, data, optimizer, batching and scoring, so the
differences come from the encoder's access to in-window neighbors (plus its extra neighbor weights; parameter
counts differ about 1.8×). The honest conclusion is that a better benign model did not reliably become a
better detector in this setup, and that five seeds are enough to show this instability but not to
settle a detection difference. This matches PIDSMaker's report of substantial seed sensitivity.

**Why the PIDSMaker threshold yields zero detections.** `max_val_loss` sets the threshold at the
single most surprising benign validation event. Here that is one `MODIFY_FILE_ATTRIBUTES` event on
`/dev/pts/0`, an operation absent from training, so its cross-entropy (17–21) exceeds every attack
node's score (max 15.9 / 14.8). The max rule is very sensitive to one-off rare benign
operations, and with day-level shifts in the operation mix (e.g. `READ_SOCKET_PARAMS` 19.8 % → 0.9 %), validation
contains such events. The top false positives on test have the same character (man-db cache
`UNLINK` bursts), a known source of false positives for provenance IDS. The seed replicates confirm this pattern: in all 10
runs the threshold is one benign validation node (`/dev/pts/0` in 6, a port-80 netflow in 4), and the
threshold moves between 16.6 and 28.2 with the seed alone. This is a calibration
failure, not an absence of signal: the highest-ranked true positives are genuine attack artifacts
(`/var/log/mail` executed, Firefox native-messaging `gtcache` / `passwordfile.dat` writes,
connections to `141.43.176.203`).

**Why MLP ranks worse.** Without neighbors, the MLP embedding is a function of static attributes
only, so every node with the same path/command tokens gets the same predicted operation
distribution in every window. For GraphSAGE, 65 of the 118 positives get their maximum score from a
subject's `SENDTO` toward a netflow: the context makes network sends from these processes look unusual.
The MLP's positives score mostly via `CLONE`, which is also a common benign source of high scores.

**What not to claim.** The task is offline, full-window detection; results do not transfer to
causal streaming detection. Results come from one dataset; five seeds show a robust benign-loss difference but not a robust detection difference; Orthrus labels
are not exhaustive (false positives are apparent false positives); and the alternative
thresholds are a sensitivity analysis, not a tuned detector.

## 7. Limitations

- Offline full-window context (Section 1.1); not a causal streaming detector.
- Five seeds per model. Detection metrics vary across seeds as much as between models, which is
  consistent with PIDSMaker's reported seed instability; more seeds would be needed to test a detection
  difference.
- Evaluation uses `best.pt` (lowest validation loss). Validation loss is a benign-modelling criterion
  and only loosely tracks detection quality (observed rank agreement across seeds: GraphSAGE 0.9, MLP 0.3;
  n = 5, not used for selection).
- Static final-state node attributes; historical attribute versions are not available.
- Orthrus labels are not exhaustive; false positives are apparent false positives.
- Long-lived entities later labelled malicious also occur in benign training data and are
  not filtered, to avoid using future ground truth.
- Hash collisions, unfamiliar strings and rare benign operations can raise scores without
  any attack.
- GraphSAGE has about 1.8 times the MLP's parameters.
- The incident-operation objective is constrained by endpoint types, so a low loss does
  not by itself imply attack sensitivity.
