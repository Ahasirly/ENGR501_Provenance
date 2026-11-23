# Experiment design

This document fixes what was compared and how. It describes the frozen protocol of the archived
five-seed experiment; nothing here was changed after test results were seen. Results are in
[RESULTS.md](RESULTS.md); commands are in [REPRODUCIBILITY.md](REPRODUCIBILITY.md).

## Research question

Does in-window neighbourhood information (two-layer mean GraphSAGE) improve offline node-level
anomaly detection on the DARPA TC THEIA_E3 provenance graph, compared with an MLP that sees exactly
the same node attributes but no graph, when both are trained only on benign activity with the same
self-supervised objective and evaluated with the same PIDSMaker-style threshold?

The course instructor stated that workflow completeness and quality matter more than detection
performance; the design therefore isolates one variable (graph context) and reports negative
results as found.

## Task and data

| Item | Setting |
|---|---|
| Dataset | DARPA TC Engagement 3, THEIA host, PIDSMaker PostgreSQL dump `theia_e3.dump` (MD5 `ec1448a25269b0b903c1cfdf182c42c1`) |
| Labels | PIDSMaker Orthrus node ground truth `E3-THEIA`: `node_Firefox_Backdoor_Drakon_In_Memory.csv`, `node_Browser_Extension_Drakon_Dropper.csv` (hashes in `configs/orthrus_gt_theia_e3.sha256`); every evaluated test node in these files is positive, all others negative |
| Nodes | subjects (processes), files, netflows |
| Edges | events in PIDSMaker's stored information-flow direction, 15 operation types |
| Windows | aligned 15-minute windows (`timestamp_rec // 900 s`), America/New_York calendar |
| Train | 2018-04-03 to 04-05 (PIDSMaker's train range 04-02..04-08; only these days contain events) |
| Validation | 2018-04-09, benign: checkpoint selection and threshold calibration |
| Test | 2018-04-10, 04-12, 04-13 (04-11 unused, as in PIDSMaker) |
| Export | `configs/export_core.json`, job 14049209, manifest SHA-256 `7b7ed55d…db03e`; archived metadata in `results/export/core_14049209/` |

Within each window, events with the same (source, destination, operation) are grouped into one
row with its multiplicity and earliest timestamp. Because there is no dropout or event-level
randomness, the multiplicity-weighted loss over groups equals the per-event loss exactly, and so
do the node maximum scores.

## Models (identical except for graph access)

| | MLP | GraphSAGE |
|---|---|---|
| Input | 355-d node features (below) | same |
| Encoder | 2 × [Linear(·, 64) → ReLU] | 2 × [Linear_self(x) + Linear_neigh(mean of neighbours) → ReLU] |
| Graph | none | binary, undirected, within-window adjacency; no self loops; row-normalised mean; no operation types or multiplicities |
| Head | Linear(64, 64) → ReLU → Linear(64, 15) | identical |
| Parameters | 32,079 | 58,895 (extra neighbour weights; disclosed, not matched) |

**Features (shared, 355 dimensions, stateless).** Node-type one-hot (3) and four hashed
bag-of-token blocks: path (128), command line (128), remote address (64), remote port (32).
Tokens are case-preserving lexical tokens hashed with SHA-256 into the block, each block L2
normalised, missing values get an explicit token. No identifiers, timestamps, degrees, operations
or labels. Local addresses and ephemeral source ports are omitted. Nothing is fitted on any split,
so test data cannot leak into the encoding. These are the same attribute fields PIDSMaker uses for
Orthrus (subject path and command line, file path, netflow remote address and port), hashed instead
of embedded with word2vec.

## Objective, optimisation and scoring

- **Objective.** For each edge group, each endpoint predicts the operation type from its own
  embedding only (cross-entropy, 15 classes); the two endpoint losses are averaged and weighted by
  the group's event multiplicity. The head never sees the partner's attributes, so the MLP cannot
  use relational input; only GraphSAGE's encoder sees connectivity.
- **Batches.** Each window's groups are ordered by first event time (ties by key) and split into
  contiguous batches of 1,024 groups; one Adam update per batch with the event-weighted batch mean.
  Embeddings are recomputed over the whole window graph before each update, so GraphSAGE always
  aggregates the full in-window neighbourhood. 3,112 updates per epoch.
- **Optimiser.** Adam, learning rate 1e-3, weight decay 1e-5, 10 epochs, no dropout, no early
  stopping, hidden width 64, CPU with `torch.use_deterministic_algorithms(True)`, 8 threads.
- **Checkpoint.** The epoch with the lowest event-weighted benign validation loss (`best.pt`).
- **Node score.** The maximum incident-operation cross-entropy of the node over all windows of the split.
- **Threshold (primary).** PIDSMaker `max_val_loss`, alpha 1.0: the largest benign validation
  loss, which equals the maximum validation node score. It is computed and saved before any test
  window is scored. A node is an alert iff its score is **strictly greater** than the threshold.
- **Metrics (primary).** Precision, recall, F1, PR-AUC (average precision with tied scores
  grouped), confusion counts. With zero alerts precision is reported as 0.

## Seeds and configurations

| Seed | Config | Note |
|---|---|---|
| 42 | `configs/core.json` | primary run, fixed before the full-period test was scored |
| 43–46 | `configs/core_seed43.json` … `core_seed46.json` | identical except `seed`; committed in `aae62ca` before any test result was seen |

Ten runs in total (2 models × 5 seeds), one Slurm job each. No hyperparameter was tuned; no
configuration was chosen with test data; the smoke and pilot runs (`results/smoke_*`,
`results/pilot_*`) only checked the pipeline and runtime.

## Fairness of the comparison

Shared: export, windows, splits, features, hidden width and depth, prediction head, objective,
batching and update count, optimiser and its settings, seeds, epochs, checkpoint rule, scoring,
threshold rule, metrics, hardware type and software environment. Different: GraphSAGE's encoder
adds a neighbour linear map per layer and receives the window adjacency. GraphSAGE therefore also
has about 1.8× the parameters; the comparison is "standard GraphSAGE vs the same network without
neighbour aggregation", not a capacity-matched one.

## Secondary analyses (pre-specified, never used for selection)

- **Threshold-free ranking:** ROC-AUC (Mann–Whitney, ties ½), positive rank quantiles (ties take
  the best rank), recall within the top 100 / 1,000 / 10,000 test nodes, precision@1,000.
- **Benign-quantile threshold grid:** validation quantiles 0.999, 0.99, 0.95 in addition to the
  primary 1.0, with the same strict rule (`cluster/tools/threshold_sensitivity.py`, written before seed
  results were examined).
- **Calibration diagnostics:** which validation node sets the threshold, how far it lies above the
  second-highest validation score and the highest attack-node score; benign operation mix per split.
- **Aggregation:** mean, sample standard deviation, minimum and maximum over five seeds; paired
  per-seed GraphSAGE−MLP differences and win counts. With five seeds no significance test is
  claimed.

## Differences from PIDSMaker

PIDSMaker's Orthrus configuration (`config/orthrus.yml`, `orthrus_non_snooped.yml`, read at
PIDSMaker commit `438a05a7`) was the reference. This project deliberately differs as follows:

| Aspect | PIDSMaker Orthrus (non-snooped) | This project |
|---|---|---|
| Encoder | TGN memory + graph attention | MLP vs two-layer mean GraphSAGE, width 64 |
| Node features | word2vec on attribute tokens (trained on the train split) | stateless hashed tokens of the same fields |
| Objective | edge-type prediction from source and destination embeddings | each endpoint predicts the operation from its own embedding |
| Batching | 1,024 consecutive edges, a separate subgraph per batch | 1,024 time-ordered edge *groups*, embeddings over the full window |
| Duplicate edges | consecutive duplicates fused | all (src, dst, op) duplicates in a window grouped, multiplicity kept |
| Window | 15 min | 15 min |
| Regularisation / schedule | dropout 0.3, early stopping (patience 3), up to 12 epochs, lr 1e-4 | none, 10 epochs, lr 1e-3 |
| Threshold | `max_val_loss` | `max_val_loss` (same) |
| Post-processing | k-means on alerts disabled in the non-snooped variant | none |

Because one batch holds 1,024 groups that may contain many more events, there are fewer updates
per epoch than with PIDSMaker's edge batches on the same data.

## Offline full-window context (limitation)

Detection is **offline and window-level**. For every event in a 15-minute window, the encoder sees
the whole window graph, including edges that happen later in that window, and node scores are
maxima over all windows of the split. This matches PIDSMaker's window-batch evaluation setting but
it is **not online or causal streaming detection**; results must not be read as such.

## Other limitations

- One dataset (THEIA_E3), two attacks, 118 positive nodes: per-seed metrics are noisy.
- Five seeds show the size of seed variance but cannot establish small detection differences.
- Orthrus labels are not exhaustive; false positives are *apparent* false positives.
- Static final-state node attributes; historical attribute versions are not available.
- Long-lived entities later labelled malicious also appear in benign training windows; they are
  not filtered, to avoid using future ground truth.
- Hash collisions, unfamiliar strings and rare benign operations raise scores without any attack.
- Endpoint types constrain the operation, so a low loss alone does not imply attack sensitivity.
- Validation loss selects `best.pt`; it measures benign modelling, not detection.
- With 8 threads and Intel MKL in its default mode, retraining in a new process is usually, but not
  always, bit-identical (both seed-42 reruns were; a 1-epoch GraphSAGE pilot was not). Tiny
  floating-point differences can grow during training. See
  [REPRODUCIBILITY.md §7](REPRODUCIBILITY.md#7-determinism).
