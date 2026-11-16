# Formal report evidence index

## Current evidence (2026-11-16, overnight run). This section supersedes the older lists below.

| Report content | Source | Status |
|---|---|---|
| Methods, setup, PIDSMaker differences, results, discussion, limitations (draft text) | [REPORT_DRAFT.md](REPORT_DRAFT.md) | Complete draft; all sections filled from saved results |
| Full-period dataset export | job 14049209, `engr501/exports/theia_e3/core_14049209/`; stats in [PROGRESS](PROGRESS.md) and [core results](../results/core_seed42/README.md) | Validated; per-day totals match the inspection |
| Export equivalence (new range-query exporter vs original) | [export_equivalence_14049208.txt](../results/export_equivalence_14049208.txt) | 15/15 files bit-identical |
| Pilot (runtime/memory, no test access) | [results/pilot_14049245_14049246/](../results/pilot_14049245_14049246/README.md) | Completed |
| **Primary results**, seed 42, 10 epochs, full period | [results/core_seed42/README.md](../results/core_seed42/README.md), `analysis/` (tables, SVG loss/PR/score plots), `comparison.csv` | Completed: F1 0 for both at `max_val_loss`; PR-AUC 0.0013 (MLP) vs 0.0241 (GraphSAGE) |
| Why the threshold yields no alerts | `results/core_seed42/diagnostics/` (job 14049488) | Single unseen-operation validation event sets the threshold; scores re-verified exactly |
| Threshold sensitivity (secondary, pre-specified quantiles) | `results/core_seed42/analysis/threshold_sensitivity.md` | Completed; secondary only |
| Seed replicates 42–46 (primary + ranking + quantile grid) | [results/core_seeds/README.md](../results/core_seeds/README.md), `aggregate/` | Completed: val loss lower for GraphSAGE 5/5; PR-AUC higher 4/5, ROC-AUC 3/5; seed 42 was GraphSAGE's best seed |
| Implementation validation | `tests/` (19 tests), in-job test logs under each run dir | All pass in the coursework env |
| Smoke runs (pipeline validation only) | `results/smoke_14044276/`, `results/smoke_14044448/` | Not results |

Not yet available: the final formal report text and figures in report format, a confirmed
rubric/template, bibliography. Everything below this section is the historical 2026-11-12 index.

Archive reviewed on **2026-11-12**. Course repository:
`/arc/home/USERNAME/coursework/ENGR501_Provenance/`.
The implemented workflow and its existing evidence are archived here. This index is not
the final report and does not imply that real-data training has succeeded.

## Available material

| Report content | Archived source | Evidence status |
|---|---|---|
| Motivation and research question | [Proposal](proposal.md), [scope and decisions](project_plan.md), [README](../README.md) | Recorded. Instructor guidance is recorded from the user's account; original correspondence/rubric is not archived here. |
| Dataset description, schema, time split, labels | [Dataset verification](dataset_verification.md), [data inspection](data_inspection.md) | Initial inspection completed; distinguishes database availability, calendar coverage and non-exhaustive Orthrus labels. |
| Data inspection measurements | [Inspection outputs](../results/inspection/13772638/), especially `status.txt`, `manifest.txt`, `PROVENANCE.md` and the 26 CSVs | Real aggregate measurements from completed job 13772638. The manifest's `uncommitted` value is explained/corrected by the provenance record; executed code was commit `87087bc`. |
| Reproducible inspection procedure | [Inspection plan](inspection_plan.md), `tools/inspect_theia/` | Initial job executed; follow-up/diversity SQL is prepared only and must not be described as measured evidence. |
| Export and data preprocessing | [Data interface](data_interface.md), [export code](../tools/export_theia/export.py), [smoke window selection](../configs/export_smoke.json) | Implemented; generated SELECT semantics tested on synthetic SQLite data. Real PostgreSQL export remains unexecuted. |
| Feature encoding | [Feature code](../src/engr501/features.py), README | Implemented 355-dimensional encoding: type, hashed paths/commands, remote address/port; stateless and shared. |
| Models | [Model code](../src/engr501/models.py) | MLP and mean GraphSAGE implemented. PyTorch execution still unverified; parameter counts in README are expected counts, not measured run outputs. |
| Objective, training, scoring and calibration | [Experiment code](../src/engr501/experiment.py), [metrics](../src/engr501/metrics.py), README | Node incident-operation prediction, multiplicity-weighted cross-entropy, node max scoring and benign-validation calibration implemented. No real training yet. |
| Experimental configuration and resources | [Smoke config](../configs/smoke.json), [core config](../configs/core.json), `slurm/`, `requirements-cpu.txt` | Fixed configs and job scripts available. Smoke uses two epochs; core config is ten epochs. Jobs have not been submitted. |
| Implementation validation | [Saved checks](../results/implementation_checks.txt), `tests/` | Latest recorded suite: 11 passed, 3 PyTorch tests skipped. Synthetic fixtures are software validation, not detection experiments. |
| Environment/setup progress | [Setup attempt record](../results/setup_attempt_2026-11-12.txt) | Scratch write failed; temporary-environment download failed due to DNS/network access. No PyTorch/NumPy installed and no model checks newly completed. |
| Limitations and interpretation | README, [verification](dataset_verification.md), [progress](PROGRESS.md) | Static attributes, hashing collisions, operation imbalance, non-exhaustive GT, training/test entity overlap, offline windows and unequal parameter counts documented. Limited benign diversity remains a limitation/hypothesis, not a finding that the dataset is unusable. |
| Development history and reproduction | Local Git history; [progress checkpoint](PROGRESS.md) | Implementation checkpoint `5062278eed31a3a9205750d4bc8c8caa01873be4`; exact resume instructions and artifact locations recorded. |

The current implementation predicts each node's incident operation using only its own
embedding. Only GraphSAGE receives neighborhood adjacency. Earlier proposal candidates
and the historical three-way label scheme are superseded; write the final Methods section
from README, current code/configs and the implemented data interface, not the old proposal
in isolation.

> **Update, 2026-11-15:** A validated real-data *smoke* export (job 14044085), 14/14 PyTorch
> tests, both models' checkpoints, measured parameter counts (32,079 / 58,895), training time,
> peak memory, per-epoch losses, thresholds and a smoke comparison table now exist:
> [smoke summary](../results/smoke_14044276/README.md) and
> [environment check record](../results/implementation_checks_2026-11-15.txt). These cover the
> 12-window subset only and can support a Methods/validation section. They cannot be used as Results:
> the list below still applies to the full-period experiment.

## Material not yet available

- A validated real-data coursework export and its final manifest/file hashes.
- Successful PyTorch model tests, training checkpoints, actual runtime parameter counts,
  recorded training time/memory, per-epoch train/validation losses and plotted curves.
- Real node scores, calibrated thresholds, Precision/Recall/F1/PR-AUC, confusion counts,
  coverage counts and the two-model comparison table.
- Full-period experiment outputs beyond the selected smoke subset. Future smoke numbers
  must be labelled as partial-population engineering checks, not final benchmark results.
- A completed formal report, report figures, bibliography/source-paper archive and a
  confirmed final report template/rubric. Earlier proposal notes mention a 4–6-page
  double-column report; treat that as the recorded expectation until the final assignment
  requirements are available. Student name/number in the proposal remain placeholders.

Introduction, dataset description, implemented methods, validation status and limitations
already have source material. Empirical Results, model-comparison Discussion and conclusions
about detection quality must wait for actual experiments. Do not infer improved detection,
successful end-to-end execution or broad benign generalization from implemented code,
event counts or synthetic checks.

## External artifacts and storage boundaries

- Original THEIA dump, research inventory and PIDSMaker/Orthrus source files intentionally
  remain outside this course repo. Their paths and dataset dump MD5 are recorded in
  inspection/verification/provenance documents; they are not duplicated into Home or Git.
- Coursework scratch currently contains the original inspection job directory and its
  Slurm log: `/scratch/ALLOCATION/USERNAME/engr501/inspection/13772638/` and
  `logs/inspect_theia.13772638.log`. Small report-relevant summaries are already copied
  into this repo. The original log is external; not all raw job stderr/generated inputs
  were copied, as documented in `PROVENANCE.md`.
- Future datasets, environments, checkpoints, scores and training logs belong in coursework
  scratch. Copy only small evidence summaries, figures and experiment references into the
  repo after successful runs. `.gitignore` excludes the large/runtime/credential artifacts.
- The temporary empty environment created on 2026-11-12 is not durable evidence or a usable
  training environment. The failure record is archived here instead.

No new data query, package installation, Slurm submission, training or GitHub push was
performed for this archive review. Source implementation was unchanged.
