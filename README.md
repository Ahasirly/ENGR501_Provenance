# MLP vs GraphSAGE on THEIA_E3

ENGR 501 Deep Learning, UBC Okanagan. Dr. Ling Bai confirmed that workflow completeness
and quality are the priority; high detection performance is not required.

**Status (2026-11-15): real-data smoke test passed end to end.** The environment is installed and
the full suite passes 14/14 with no skips ([record](results/implementation_checks_2026-11-15.txt)).
Export 14044085 and smoke run 14044276 completed ([smoke summary](results/smoke_14044276/README.md)).
Smoke metrics are partial-subset engineering checks, not benchmark performance. Next: the
full-period export and 10-epoch core run. See the [development checkpoint](docs/PROGRESS.md) and
[formal report evidence index](docs/REPORT_EVIDENCE.md). Additional diversity queries are deferred, not a gate.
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

## Real-data smoke test: prepared, not submitted

The fixed selection in `configs/export_smoke.json` has **12 complete 15-minute windows**:
4 train (04-04 00:00–01:00 ET), 2 val (04-09 09:00–09:30), and 6 test
(04-10 14:30–15:00; 04-12 12:30–13:30). Existing inspection outputs confirm every window
is nonempty: **74,442 train / 9,428 val / 502,438 test events**, max 26,262 nodes/window.
This is an engineering smoke test. Its partial test-date population is not the full
PIDSMaker benchmark; coverage and positive counts are reported explicitly.

The isolated environment setup command is `bash scripts/setup_env.sh`. It is intended to create
`/scratch/ALLOCATION/USERNAME/engr501/envs/theia_cpu` using system Python 3.9 and installs
pinned CPU PyTorch 2.5.1 + NumPy 1.26.4 (and their dependencies), with caches on scratch and
an installed-package lock file. No research environment is activated or modified.
The unchanged setup and smoke sequence was approved on 2026-11-12. Setup was attempted but
failed before the scratch environment could be created; the temporary fallback also failed
to download packages. See [setup attempt record](results/setup_attempt_2026-11-12.txt).

Once execution resumes and environment setup succeeds, these are the prepared job commands:

```bash
REPO=/arc/home/USERNAME/coursework/ENGR501_Provenance
BASE=/scratch/ALLOCATION/USERNAME/engr501
mkdir -p "$BASE/logs"
cd "$BASE"
export_job=$(sbatch --parsable --export=ALL,REPO_COMMIT="$(git -C "$REPO" rev-parse HEAD)" "$REPO/slurm/export_smoke.sbatch")
sbatch --dependency="afterok:$export_job" --export=ALL,EXPORT_ROOT="$BASE/exports/theia_e3/smoke_$export_job" "$REPO/slurm/smoke.sbatch"
```

| Job | Resources | Action |
|---|---|---|
| `slurm/export_smoke.sbatch` | `ALLOCATION/skylake`, 1 node, 8 CPUs, 32 GB, 2 h | Use the existing unmodified helper to restore a disposable node-local DB; SELECT/COPY TO only; export the chosen windows/attributes; read Orthrus files; checksum and validate the export |
| `slurm/smoke.sbatch` | Same account/partition, 1 node, 4 CPUs, 16 GB, 1 h | Run checks, then train each model for 2 epochs and evaluate each once, CPU only |

DB queries have a 40-minute timeout each. No persistent research database or PIDSMaker
files are modified. SQL/Slurm execution against THEIA_E3 is still unverified. Both jobs
snapshot source inputs into coursework scratch. Failure stops the job; training refuses
execution outside Slurm. Nothing is pushed to GitHub.

## Outputs and reproduction

- Export: `engr501/exports/theia_e3/smoke_<jobid>/`: raw attributes, per-window operation
  triples with counts, windows, separate labels, exact SQL, config, hashes and manifest.
  See [data interface](docs/data_interface.md) for the CSV format.
- Run: `engr501/runs/smoke_<jobid>/`: source snapshot, package lock, checks, Slurm logs and `comparison.csv`;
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
