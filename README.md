# MLP vs GraphSAGE on THEIA_E3

ENGR 501 Deep Learning, UBC Okanagan. Dr. Ling Bai confirmed that workflow completeness
and quality are the priority; high detection performance is not required.

**Status (2026-11-16): all planned experiments are complete.** Full-period export (job 14049209),
10-epoch core runs for both models over five seeds (42–46), and post-hoc diagnostics are done; 19/19
tests pass in every job. Summary: GraphSAGE models benign behavior better in every seed (lower
validation loss), but its detection advantage is seed-unstable, and under the PIDSMaker `max_val_loss`
threshold neither model is a working detector (4 TP over 10 runs). See
[seed-42 results](results/core_seed42/README.md), [seed replicates](results/core_seeds/README.md),
[report draft](docs/REPORT_DRAFT.md), [development log](docs/PROGRESS.md) and
[report evidence index](docs/REPORT_EVIDENCE.md). The setup is offline, full-window detection, not causal
streaming detection.
THEIA_E3 only, two models only, 15-minute windows, no hyperparameter search or ablations.

## Implemented comparison

- **Features (355 dimensions):** node-type one-hot (3); path tokens (128 hash bins), command
  tokens (128), remote address (64), remote port (32). SHA-256 hashing is deterministic;
  each field block is L2-normalized. Case is preserved; missing values have explicit tokens.
  No UUID, index, timestamp, degree, operation or label features. Local addresses/ephemeral
  source ports are omitted. The encoding is stateless: no test vocabulary/statistics are fitted.
- **MLP:** two 64-wide ReLU layers. **GraphSAGE:** two 64-wide mean-aggregation layers,
  each combining a self linear map and neighbor linear map, followed by ReLU. Its adjacency
  is binary, undirected, within one window, without self loops; no operation labels or
  event multiplicities enter message passing. Only GraphSAGE constructs/uses adjacency.
- **Shared objective:** predict each node's incident operation type from its own embedding using identical
  `Linear(64,64) → ReLU → Linear(64,15)` heads and cross-entropy. The 15 operation classes
  are fixed from the verified schema, not fitted to test labels. Each event supplies one
  incident-operation target to each endpoint. The event loss averages the two endpoint
  cross-entropies. Neither head sees the partner's attributes; only GraphSAGE sees graph
  connectivity. This avoids both a trivial static-attribute copy task and a relational
  input to the MLP. Both architectures learn the same benign operation distribution.
- **Training:** benign-period windows only; Adam, identical seed/data order/configuration,
  PIDSMaker-style intra-window edge batching: each window's groups are ordered by first event time
  and split into contiguous batches of 1,024; **one update per batch** with event-weighted loss
  inside the batch. Embeddings are recomputed over the whole window for each batch, so GraphSAGE
  still aggregates the full in-window neighborhood. Repeated `(src,dst,operation)` rows retain
  their event counts: compression preserves the objective and maximum score exactly because
  there is no dropout. Reported training loss is the running per-batch loss, event-weighted
  across windows. Best checkpoint is selected by benign-validation loss.
- **Scoring:** node-specific cross-entropy per incident operation; node score is the maximum such loss
  over all evaluated windows in its split. Threshold follows PIDSMaker `max_val_loss` (alpha 1.0):
  the largest benign-validation loss, i.e. the maximum validation node score; an alert requires
  score **strictly greater**, as in PIDSMaker.
  Threshold selection happens before test scoring, with the same rule for both models.
- **Evaluation:** Orthrus membership is positive; all other evaluated test nodes are
  negative. Report Precision, Recall, F1 and PR-AUC, defined as tie-grouped average precision.
  No-positive subsets produce null Recall/F1/PR-AUC, not invented zeros. Scores and counts
  are saved. No test labels enter training or checkpoint/threshold selection.

Same features, windows, splits, hidden width/depth, decoder, objective, optimizer and
protocol; standard GraphSAGE adds neighbor weights. At width 64, MLP has **32,079** parameters
and GraphSAGE **58,895**; this capacity difference is disclosed rather than claiming exact
parameter matching. Actual counts, training wall time and process peak RSS are recorded.

## Limitations to state in the report

Static-only MLP embeddings are invariant for the same attributes across windows. The shared
node head can still produce different scores for different observed operation targets;
it cannot infer unobserved context changes or identify a changed partner from its inputs. GraphSAGE can respond to different neighbors,
but two layers see only local context inside each 15-minute window. Message passing uses
all unlabeled edges in that window: this is offline window inference, not causal streaming.

Rare benign operations, unfamiliar attributes and hashing collisions can produce errors
unrelated to attacks. Endpoint types constrain operation choice, so low loss alone is not
evidence of attack detection. Static final-state attributes lack historical versions;
feature availability at each event cannot be independently established from this export.
Training contains some long-lived entities later listed in Orthrus: retain their benign-day
activity without filtering by future GT. Orthrus is not exhaustive. These limitations and
limited benign behavioral coverage constrain conclusions; they do not make the dataset
unusable. No further diversity investigation is required before implementation/training.

## Lightweight checks (no training, no installs)

```bash
cd /arc/home/USERNAME/coursework/ENGR501_Provenance
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
for script in slurm/*.sbatch scripts/*.sh; do bash -n "$script" || break; done
```

The stdlib tests cover feature rules, checksums, time leakage, multiplicity-preserving
export SELECT semantics on a tiny SQLite fixture, labels excluded from the loader,
thresholds and tie-aware PR-AUC. Three PyTorch tests cover connectivity isolation,
finite gradients/checkpoint round trips, and node max scores/weighted loss. They skip if
PyTorch is absent; the Slurm smoke job explicitly requires PyTorch and runs them first.
SQLite checks do not validate PostgreSQL COPY/SET or the research-side helper.

## Real-data jobs

The environment (`bash scripts/setup_env.sh`, done 2026-11-15) lives at
`/scratch/ALLOCATION/USERNAME/engr501/envs/theia_cpu`: system Python 3.9, CPU PyTorch
2.5.1 and NumPy 1.26.4 with a lock file. No research environment is activated or modified.

| Config | Windows | Use |
|---|---|---|
| `configs/export_smoke.json` | 12 (4 train 04-04 00:00–01:00, 2 val 04-09 09:00–09:30, 6 test 04-10 14:30–15:00 / 04-12 12:30–13:30) | Engineering smoke test only |
| `configs/export_core.json` | 672 full calendar days: train 04-03..04-05, val 04-09, test 04-10, 04-12, 04-13 | Full-period experiment |

```bash
REPO=/arc/home/USERNAME/coursework/ENGR501_Provenance
BASE=/scratch/ALLOCATION/USERNAME/engr501
C=$(git -C "$REPO" rev-parse HEAD); D=$(git -C "$REPO" status --porcelain | wc -l)
cd "$BASE"   # compute nodes have no git: the commit is passed in
EXPORT=$(sbatch --parsable --export=ALL,REPO=$REPO,REPO_COMMIT=$C,EXPORT_CONFIG=configs/export_core.json,EXPORT_NAME=core "$REPO/slurm/export.sbatch")
# after the export validates (exports/theia_e3/core_$EXPORT/validated.json):
for m in mlp graphsage; do
  sbatch --export=ALL,REPO=$REPO,REPO_COMMIT=$C,REPO_DIRTY=$D,EXPORT_ROOT=$BASE/exports/theia_e3/core_$EXPORT,MODEL=$m,CONFIG=configs/core.json,RUN_NAME=core_$m,EVALUATE=1 "$REPO/slurm/train.sbatch"
done
```

| Job | Resources | Action |
|---|---|---|
| `slurm/export.sbatch` | `ALLOCATION/skylake`, 8 CPUs, 48 GB, 4 h | Restore a disposable node-local DB with the unmodified `pg_env.sh` helper; read-only SELECT/COPY TO, one scan per contiguous range; byte-exact split into per-window CSVs; Orthrus labels in a separate file; checksums, manifest and loader validation |
| `slurm/train.sbatch` | same partition, 8 CPUs, 48 GB, ≤ 6 h | One model per job: run all tests, train, then (EVALUATE=1) one test evaluation |
| `slurm/smoke.sbatch` | 4 CPUs, 16 GB, 1 h | Both models on the smoke export, 2 epochs each, plus `comparison.csv` |

DB queries have a 40-minute timeout each. No persistent research database or PIDSMaker
files are modified. Jobs snapshot their source inputs into coursework scratch; training
refuses execution outside Slurm. Nothing is pushed to GitHub. Executed jobs and results
are logged in [PROGRESS](docs/PROGRESS.md).

## Outputs and reproduction

- Export: `engr501/exports/theia_e3/<name>_<jobid>/`: raw attributes, per-window operation
  triples with counts, windows, separate labels, exact SQL, config, hashes and manifest.
  See [data interface](docs/data_interface.md) for the CSV format.
- Run: `engr501/runs/<run_name>_<jobid>/`: source snapshot, package lock, checks and Slurm logs (`comparison.csv` from the smoke job or `scripts/compare_runs.py`);
  each model gets `config.json`, `metadata.json`, `history.jsonl`, `best.pt`, `threshold.json`,
  `val_scores.csv`, `test_scores.csv`, and `evaluation.json`. Per-window train/val losses,
  events/groups/node counts are in history; those values support loss-curve plotting later.
- A fresh run from the frozen source, recorded environment and hashed export uses the
  `train`/`evaluate` commands shown in `slurm/smoke.sbatch`. Existing run directories cannot
  be overwritten. Evaluation verifies code/data/checkpoint consistency and refuses a
  second test evaluation in the same run directory.

After the real-data smoke test passes, expand the export to the agreed train/val periods
and **all active windows on test dates 04-10, 04-12, 04-13**. `configs/core.json` provides
one fixed 10-epoch configuration; review scaling resources after smoke measurements.
Do not tune on smoke test detection metrics or claim smoke results as final performance.

Approved proposal/history: [proposal](docs/proposal.md), [project scope](docs/project_plan.md).
Existing dataset evidence: [inspection](docs/data_inspection.md),
[verification](docs/dataset_verification.md). THEIA_E5 is outside the current project.
