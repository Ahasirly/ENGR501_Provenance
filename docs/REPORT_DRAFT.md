# ENGR 501 report draft material: MLP vs GraphSAGE on THEIA_E3

Working draft for the formal report, not the report itself. Sections marked
**[PENDING]** wait for experiments; every number elsewhere comes from a saved artifact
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

**[PENDING]** full-period dataset statistics (windows, events, groups, nodes, positives per split).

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

- 17 unit tests (+1 export test added later) cover feature rules, checksums and calendar
  splits, label isolation, multiplicity-weighted loss and node max scores, GraphSAGE-only
  connectivity, time ordering of groups, one optimizer update per batch, `max_val_loss`
  configuration, tie-aware metrics and the SQL export path on a SQLite fixture.
- Real-data smoke runs 14044276 (old method) and 14044448 (current method) completed end to
  end on a 12-window subset; see `results/smoke_*/README.md`. They validate the pipeline
  only.

## 5. Results **[PENDING]**

## 6. Discussion **[PENDING]**

## 7. Limitations

- Offline full-window context (Section 1.1); not a causal streaming detector.
- One seed per model (unless seed replicates are reported); PIDSMaker reports substantial
  seed instability for PIDS models.
- Static final-state node attributes; historical attribute versions are not available.
- Orthrus labels are not exhaustive; false positives are apparent false positives.
- Long-lived entities later labelled malicious also occur in benign training data and are
  not filtered, to avoid using future ground truth.
- Hash collisions, unfamiliar strings and rare benign operations can raise scores without
  any attack.
- GraphSAGE has about 1.8 times the MLP's parameters.
- The incident-operation objective is constrained by endpoint types, so a low loss does
  not by itself imply attack sensitivity.
