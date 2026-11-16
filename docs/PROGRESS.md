# ENGR 501 development checkpoint

> **Overnight autonomous run, 2026-11-15/16 (user-authorized: Slurm jobs ≤ 6 h, ≤ 2 concurrent
> training jobs, no push).** Log, newest last:
>
> 1. *Audit* of the batching/threshold implementation: no correctness bug found (details in
>    [REPORT_DRAFT.md](REPORT_DRAFT.md) §4 and the morning report).
> 2. *Export restructured* (`ee6b55a`): one scan per contiguous range plus a byte-exact `split`
>    into the unchanged per-window CSV schema; `slurm/export_smoke.sbatch` → `slurm/export.sbatch`.
>    Equivalence job **14049208** reproduced all 15 files of export 14044085 bit-for-bit in
>    5.5 min instead of 16.5 ([record](../results/export_equivalence_14049208.txt)).
> 3. *Full-period export* **14049209** (`configs/export_core.json`, 672 windows, 13.8 min):
>    train 18,602,775 events / 3,093,894 groups / 203 non-empty windows; val 712,059 / 216,461 / 39;
>    test 17,554,093 / 3,805,943 / 211; 1,066,774 nodes; 118 Orthrus nodes. Per-day totals match
>    `dataset_verification.md` exactly. Path: `engr501/exports/theia_e3/core_14049209/`.
> 4. *Pilot* (`configs/pilot.json` = core with 1 epoch, training + validation only, no test
>    access): jobs **14049240** (MLP) and **14049241** (GraphSAGE) failed at once with
>    `git: command not found` (compute nodes have no git); fixed in `b01811c` (the submitter passes
>    REPO_COMMIT/REPO_DIRTY); empty run dirs kept. Reruns **14049245/14049246** OK: 3,112 updates/epoch,
>    146 s (MLP) / 159 s (GraphSAGE) per epoch, about 1.2 GB RSS
>    ([record](../results/pilot_14049245_14049246/README.md)). Exact `--resume` added in `a8522df`.
> 5. *Core run, seed 42*, 10 epochs, commit `a8522df`: **14049272** (MLP, 37 min), **14049273** (GraphSAGE,
>    42 min). F1 0 for both at `max_val_loss`; PR-AUC 0.0013 vs 0.0241
>    ([record](../results/core_seed42/README.md)).
> 6. *Diagnostics* **14049488** (13 min, analysis only): the threshold is set by one benign val node
>    (`/dev/pts/0`, `MODIFY_FILE_ATTRIBUTES`); recomputed scores equal the saved ones exactly.
> 7. *Seed replicates 43–46* (configs committed in `aae62ca` before test results; code `1b69cc2`, `src/`
>    identical to `a8522df`): MLP **14049480–14049483**, GraphSAGE **14049484–14049487**, two afterany
>    chains (≤ 2 concurrent), all COMPLETED with 19/19 in-job tests. Result: GraphSAGE has the lower val
>    loss in 5/5 seeds; detection ranking is seed-unstable (PR-AUC higher in 4/5, ROC-AUC in 3/5); seed
>    42 was GraphSAGE's best seed. At `max_val_loss`, 4 TP in total over 10 runs (all MLP seed 45)
>    ([record](../results/core_seeds/README.md)). Added `scripts/rank_metrics.py` (threshold-free,
>    reads saved scores).
> 8. *Docs*: REPORT_DRAFT §5.4/Discussion/Limitations filled from the seed results; README,
>    REPORT_EVIDENCE updated. **All planned experiments are complete.** No jobs are running.
>    Next: write the formal report from `REPORT_DRAFT.md`. Optional, not started: more seeds;
>    diagnostics for seeds 43–46.

> **Update, 2026-11-15:** Execution resumed. Scratch is writable again and package indexes
> resolve. `bash scripts/setup_env.sh` succeeded at commit `051df41`: the coursework env
> `engr501/envs/theia_cpu` has torch 2.5.1+cpu and numpy 1.26.4 (lock in the env). With it,
> the full suite passed **14/14 with no skips**
> ([record](../results/implementation_checks_2026-11-15.txt)). Scratch small-file metadata was
> very slow that day (about 1-7 s per file create); large-file throughput was normal.
> Real-data export job **14044085** completed in 16.5 min: 74,442 / 9,428 / 502,438
> train/val/test events as expected, dump MD5 matched, 15/15 checksums verified.
> Smoke job **14044276** completed in 15.7 min: tests 14/14 in-job, both models trained
> 2 epochs, evaluated once, `comparison.csv` written. Summary and caveats:
> [results/smoke_14044276/README.md](../results/smoke_14044276/README.md). The smoke models
> received only 8 updates each and the threshold rests on 117 val nodes, so these metrics
> are engineering checks only. **Steps 1-7 of the resume sequence below are done.**
>
> **Method change after PIDSMaker review (user decision, 2026-11-15).** Reviewing PIDSMaker's
> `orthrus*.yml`, `default.yml` and `training_loop.py`: it splits each window into contiguous
> 1,024-edge batches with one optimizer step each, and thresholds at `max_val_loss`. The user
> approved (a) per-batch updates and (b) the PIDSMaker threshold. Implemented: time-ordered
> groups, 1,024-group update batches (`edge_batch_size`), `threshold_method: max_val_loss`
> replacing `threshold_quantile: 0.99` in both configs. 17/17 tests pass (3 new). Smoke run
> 14044276 used the OLD method (per-window updates, 99th percentile); rerun the smoke test with the
> new code before the full-period run. **Done:** smoke rerun 14044448 passed with the new method
> ([summary](../results/smoke_14044448/README.md)); 17/17 tests in-job. Next: full-period export
> and 10-epoch core run, pending a decision on export query structure. Kept from our design rather than PIDSMaker: 10 epochs without
> early stopping, no dropout, no test scoring during training, and no word2vec or clustering.

> **Update, 2026-11-12:** The user approved resuming the prepared setup/export/smoke
> sequence. Setup stopped on read-only coursework scratch; a temporary-venv attempt
> also failed because package indexes could not be resolved. No PyTorch/NumPy was
> installed, no new model tests completed, and no jobs/training started. The user then
> requested an archive review for the formal report. See [report evidence index](REPORT_EVIDENCE.md)
> and [setup attempt record](../results/setup_attempt_2026-11-12.txt). The original
> 2026-10-29 checkpoint below remains the historical implementation state. Before any
> future execution, recheck scratch/network access; approval for the unchanged smoke
> sequence was already given on 2026-11-12, so do not request that same approval again.

**Status: paused at the user's request, 2026-10-29.** Implementation is saved, but no
real-data export, package installation, training or new Slurm submission has been performed.
No detection performance has been measured. Resume only when explicitly requested.
This file is the starting point for the next development session; README describes the
implemented experiment. The local checkpoint commit can be identified with `git log -1`.

## Objective and fixed scope

Compare MLP with GraphSAGE for node anomaly detection on **THEIA_E3 only**. Dr. Ling Bai
confirmed that completeness and quality of the deep learning workflow matter more than
high detection performance. A negative result is acceptable.

- Two models, fixed 15-minute windows, benign-period training.
- Identical features, splits, shared learning objective, optimizer/configuration, scoring
  and evaluation protocol. Only GraphSAGE uses neighborhood connectivity.
- Primary labels follow PIDSMaker Orthrus: GT membership is positive; other evaluated
  test nodes are negative. No filtering of benign training activity using future GT.
- Precision, Recall, F1 and PR-AUC (tie-grouped average precision).
- No new datasets/models, extensive hyperparameter search or unnecessary ablations.
- Additional diversity queries are deferred and are **not** a prerequisite for training.
  Their prepared scripts are retained for context, not scheduled for execution.
- THEIA_E5 is outside the current project; at most a future external-validation option.

## Completed implementation

| Files | Current behavior |
|---|---|
| `src/engr501/data.py` | CSV export loader; file checksums; aligned/nonoverlapping windows; fixed ET calendar split; operation/multiplicity/endpoint checks; one-window loading and local indices; no label-file reads |
| `src/engr501/features.py` | Deterministic, stateless feature encoding shared by both models |
| `src/engr501/models.py` | Two-layer MLP and mean GraphSAGE; shared node prediction head; binary, undirected, unique-neighbor adjacency for GraphSAGE only |
| `src/engr501/experiment.py` | Shared training, benign-validation checkpoint selection, anomaly scoring, calibration and evaluation CLI; training refuses execution outside Slurm |
| `src/engr501/metrics.py` | Dependency-free threshold calculation and binary metrics, including tied-score AP and explicit no-positive handling |
| `tools/export_theia/export.py` | Generates read-only SQL and finalizes a hashed CSV export; preserves repeated-event counts; validates exported data; separate Orthrus label file |
| `scripts/compare_runs.py` | Produces comparison CSV after checking model assignments, shared config/code/data and evaluation population |
| `configs/` | Fixed two-epoch smoke config, ten-epoch core config, and explicit real smoke-window selection |
| `slurm/` | Prepared read-only real-data export job and two-model smoke job; source snapshots, logs and environment lock capture |
| `scripts/setup_env.sh`, `requirements-cpu.txt` | Prepared isolated coursework CPU environment setup; not executed |
| `tests/` | Small synthetic fixtures and checks; no synthetic detection results are presented as real results |

Training saves config, source/data hashes, metadata, per-window/epoch loss history, best
checkpoint (including optimizer state), training wall time and peak process RSS.
Evaluation saves the threshold before scoring test, then node scores, metrics and coverage
counts. Existing run directories cannot be overwritten. A second evaluation in the same
run directory is refused via `evaluation.started`; investigate failures before removing
that marker. Code/data/checkpoint changes between training and evaluation are rejected.

## Current features, objective and scoring

**355 feature dimensions:** node-type one-hot (3), path tokens (128 hash bins), command
tokens (128), remote address (64), remote port (32). Case-preserving lexical token sets
use deterministic SHA-256 hashing, with L2 normalization per field and explicit missing
tokens. Local addresses and ephemeral source ports are omitted. UUIDs, indices, timestamps,
labels, operation types and graph statistics are not inputs. No vocabulary/scaler is fit
to validation or test data.

**Shared objective:** predict each node's incident operation type from its own embedding.
Both models have two 64-wide encoder layers and an identical `64 → 64 → 15` prediction
head. For an event, compute operation cross-entropy independently at each endpoint, average
the two losses, and weight by event multiplicity. Neither prediction head receives the
partner's features. *(Changed 2026-11-15, see top update.)* Adam makes one update per
contiguous, time-ordered batch of 1,024 groups (PIDSMaker intra-window edge batching), with
whole-window embeddings recomputed per batch. Reported split loss is event-weighted.
Best checkpoint is chosen by benign-validation loss. Seed is 42; no dropout or search.

**GraphSAGE graph:** binary, undirected, within one window, no self loops, mean aggregation
of unique neighbors. Event types and multiplicities never enter message passing. MLP
does not construct/use adjacency. Expected parameter counts at width 64 are 32,079 (MLP)
and 58,895 (GraphSAGE); actual runtime counts will be recorded. Width/depth are shared,
but parameter counts are not identical.

**Node score:** maximum of that node's own incident-operation cross-entropies over all
evaluated windows in the split. Repeated `(src,dst,operation)` triples are compressed with
counts; without dropout this preserves the loss and maximum scores. *(Changed 2026-11-15.)*
Threshold is PIDSMaker `max_val_loss` (alpha 1.0): the maximum benign-validation node score;
alerts use strict `>`.
Ground truth is opened only in evaluation, after calibration/test scoring, not training.

## Existing evidence and test status

- Initial THEIA inspection job **13772638** completed previously: all 26 queries succeeded.
  Small aggregate CSVs are already tracked under `results/inspection/13772638/`.
- Latest saved lightweight suite: **14 tests total, 11 passed, 3 skipped**. The record is
  `results/implementation_checks.txt`; these are synthetic unit checks, not real training.
- Passing checks: feature rules and normalization; identity/time/ephemeral-port exclusion;
  checksums and calendar/event-time guards; labels excluded from loading; generated export
  SELECT semantics on an in-memory SQLite fixture; export finalization; thresholds,
  tied-score AP and no-positive populations.
- Skipped because PyTorch is absent: connectivity isolation/graph input rules; finite
  gradients and checkpoint round trip; multiplicity-weighted loss and node max scoring.
- Python/config parsing, individual shell syntax checks and `git diff --check` passed
  during implementation. This checkpoint preserves the recorded results; no training
  or environment changes were made to obtain them.
- SQLite checks do **not** validate PostgreSQL COPY/SET, the real export or Slurm execution.

## Known limitations and unresolved execution issues

1. System Python 3.9 lacks PyTorch/NumPy. Model forward/backward, sparse operations,
   chunked training and real checkpoint/evaluation execution remain unverified.
2. No real coursework export exists yet. SQL execution, helper integration, actual job
   runtime/memory and real-data end-to-end correctness need the reviewed smoke jobs.
3. Static attributes give the MLP the same embedding for the same encoded attributes
   across windows. Scores can change with observed operation targets, but the MLP cannot
   observe changed partners/neighborhoods. GraphSAGE sees local in-window context only.
4. Hash collisions, unfamiliar strings, operation imbalance and rare benign operations
   can cause errors unrelated to attacks. Benign event volume does not establish broad
   behavioral coverage. Do not infer that THEIA_E3 is unusable.
5. The DB has static final-state attributes with no historical versions; temporal feature
   availability cannot be independently established. Long-lived GT entities also occur in
   benign training periods; retain and disclose this rather than using future GT to filter.
6. Orthrus labels are not exhaustive. False-positive rates are apparent rates under that
   convention. No-positive subsets have null Recall/F1/PR-AUC. Calibration-set alert rates
   are descriptive, not independent generalization evidence.
7. The smoke subset is not the full benchmark. Inference uses all unlabeled edges inside
   each window (offline rather than causal streaming). Final evaluation must cover all
   active windows on the agreed test dates. Larger-run resources remain undecided pending
   smoke measurements; no full-scale export config/job is ready.

## Pending environment and jobs

All coursework artifacts belong under `/scratch/ALLOCATION/USERNAME/engr501/`.
Do not modify the separate research/PIDSMaker environment or push to GitHub. The existing
research `pg_env.sh` helper is used unmodified for a disposable node-local DB, not a
persistent research database. Package setup and substantial jobs still need user review;
the pause request is not approval to execute them.

| Item | Prepared action / resources |
|---|---|
| Environment | System Python venv at `engr501/envs/theia_cpu`; CPU PyTorch `2.5.1+cpu`, NumPy `1.26.4` and dependencies; pip cache and installed-package lock on scratch; downloads/install not yet performed |
| `slurm/export_smoke.sbatch` | `ALLOCATION`, `skylake`, 1 node, 8 CPUs, 32 GB, 2 h; disposable restore, read-only SELECT/COPY TO, Orthrus read, CSV hashes and loader validation |
| `slurm/smoke.sbatch` | Same account/partition, 1 node, 4 CPUs, 16 GB, 1 h; require dependencies, run all tests, train each model for two epochs, evaluate once per model, create comparison CSV |

`configs/export_smoke.json` selects 12 complete windows: four train on 04-04 00:00–01:00 ET,
two val on 04-09 09:00–09:30, and six test on 04-10 14:30–15:00 and 04-12 12:30–13:30.
Existing inspection CSVs give expected totals **74,442 train / 9,428 val / 502,438 test**
events (586,308 total), with at most 26,262 nodes/window. These are input counts, not model
results. Query timeout is 40 minutes per statement. No jobs are queued by these documents.

## Exact resume sequence

1. Explicitly resume the project and read this checkpoint. The following is safe and
   read-only; it does not authorize or execute installs/jobs:

   ```bash
   cd /arc/home/USERNAME/coursework/ENGR501_Provenance
   git status --short
   git log -1 --oneline
   cat docs/PROGRESS.md
   ```

2. Review environment setup and the two job definitions with the user. Do not restart
   dataset analysis, introduce models/data, or automatically submit anything.
3. **Only after setup is approved**, run `bash scripts/setup_env.sh` from this repo.
   Confirm PyTorch/NumPy imports and retain the environment lock. If setup fails, report
   the concrete dependency/network issue; do not alter the research environment.
4. **Only after export-job approval**, submit from coursework scratch:

   ```bash
   REPO=/arc/home/USERNAME/coursework/ENGR501_Provenance
   BASE=/scratch/ALLOCATION/USERNAME/engr501
   mkdir -p "$BASE/logs"
   cd "$BASE"
   EXPORT_JOB_ID=$(sbatch --parsable --export=ALL,REPO="$REPO",REPO_COMMIT="$(git -C "$REPO" rev-parse HEAD)" "$REPO/slurm/export_smoke.sbatch")
   echo "$EXPORT_JOB_ID"
   ```

5. Wait for successful export completion. Check its Slurm log, `manifest.json` and
   `validated.json` in `$BASE/exports/theia_e3/smoke_$EXPORT_JOB_ID/`; require the expected
   split counts above and valid checksums. Keep the job ID/path for the next command.
6. **Only after smoke-job approval and successful setup/export**, submit:

   ```bash
   EXPORT_ROOT="$BASE/exports/theia_e3/smoke_$EXPORT_JOB_ID"
   sbatch --export=ALL,REPO="$REPO",EXPORT_ROOT="$EXPORT_ROOT" "$REPO/slurm/smoke.sbatch"
   ```

7. Inspect `engr501/runs/smoke_<jobid>/`: require all 14 tests to pass without dependency
   skips, finite two-epoch histories and both models' `best.pt`, `threshold.json`, score
   CSVs, `evaluation.json`, metadata/configs and `comparison.csv`. Preserve source snapshots,
   environment lock and logs. Report partial-population metrics as smoke checks only.
8. Once smoke succeeds, propose the bounded full-period export and fixed core run for
   resource review. Use the existing ten-epoch config; final test dates are 04-10, 04-12
   and 04-13. Do not tune on smoke test detection scores, push, or scale without approval.

## Git checkpoint hygiene

Reviewed `.gitignore`: raw data/exports, environments, runs, checkpoints, common archive
formats, credentials, logs and Python caches are excluded; no changes were needed.
Candidate changes were small source/config/docs/test files and the unit-check text record;
no raw dataset, credential, model checkpoint or large generated artifact was selected.
Existing tracked inspection CSVs are small aggregate summaries, not raw datasets.
The commit is local only. Its message describes project changes without attribution
trailers or tool/assistant references. After this checkpoint, stop work and remain paused.
