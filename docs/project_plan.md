# Project Plan (frozen scope)

The scope was frozen on 2026-10-28 (Data Integration Plan v3). The final instructor-confirmed implementation scope supersedes
earlier open design choices; workflow completeness takes priority over detection performance. Each change is recorded in the decision log below.

## Frozen scope
- **Research question:** does incorporating graph structure improve anomaly detection compared
  with using node features alone?
- **Models:** MLP (node features only) vs GraphSAGE (the same features plus connectivity).
  These are the only core models.
- **Controlled comparison:** both models share the same data, features, time-based split,
  objective, training procedure, scoring and evaluation. Capacity is comparable.
- **Dataset:** DARPA TC THEIA_E3, using an exported subset (see `data_interface.md`).
  Synthetic data is used only to validate the pipeline.
- **Core outputs:**
  - precision, recall, F1 and PR-AUC;
  - training and validation loss curves;
  - training time, memory and parameter count.
- **Final implementation:** fixed 15-minute windows, static hashed attributes, shared node incident-operation
  cross-entropy, max node incident-operation score, benign-validation calibration. See README.
- **Budget:** one fixed configuration, smoke run first; no extra datasets, models, extensive
  hyperparameter search or unnecessary ablations. Additional diversity queries are deferred.
- **No required outcome:** GraphSAGE is not assumed to win, on synthetic or real data.

## Constraints
- Do not modify, restore or query the research environment, PIDSMaker, or `~/research/`
  without explicit authorization.
- Use of `ALLOCATION` for coursework is approved (2026-10-29). Before each job that uses
  the research database or the allocation, show the exact commands and resources for review.
  Coursework outputs go only under `/scratch/ALLOCATION/USERNAME/engr501/`.
- Before any install or download, discuss the plan with the user first.
- Large files (data, checkpoints, environments) stay out of git and out of Home.

## Roadmap

| Phase | Target dates | Work | Gate |
|---|---|---|---|
| **0. Documentation and permissions** ✅ | Oct 28 – Oct 29 | Repo docs. Instructor approval (Dr. Ling Bai) **done**. Read access to the label files and the research inventory granted, for read-only reference. | **Done** (allocation use confirmed 2026-10-29) |
| **1A. Synthetic pipeline** (parallel) | Nov 5 – Nov 14 | Agree the install plan. Build a synthetic generator that emits the export format, so the same loader is used. Shared train/score/evaluate path for MLP and GraphSAGE. The selected node incident-operation objective. Shape, determinism and leakage tests. | End-to-end run; sanity checks are explainable |
| **1B. THEIA inspection and v1 export** (parallel, once authorized) | Nov 5 – Nov 14 | Read-only inspection (`inspection_plan.md`). Fill in `dataset_verification.md`. Write the export script and have the user run it. | **Gate (Nov 14):** valid real-data export and end-to-end smoke test; design is now fixed |
| **2. Core experiments** | Nov 15 – Nov 30 | Train both models with identical procedures and the fixed configuration; no extensive search | Core outputs for both models |
| **3. Deliverables** | Dec 1 – deadline (early–mid Dec) | Analysis, report, README reproduction section, video | A clone plus the export manifest reproduces the tables |

**Fallback:** if the export is not authorized in time, report the synthetic pipeline study and
label it clearly as validation only. Agree this scope with the instructor in advance.

## Methodological rules (agreed)
1. **Labels.** Follow the published PIDSMaker convention: orthrus ground truth, with every
   node not in the GT counted as negative over all test-date nodes. No project-specific
   label scheme. The non-exhaustive GT is reported as a limitation. See
   `dataset_verification.md` §6.
2. **Windows.** Fixed at 15 minutes. Preserve all selected-window events with multiplicity;
   graph adjacency uses unique neighbors. See `data_interface.md`.
3. **Thresholds and tuning.** Use benign validation data only. Score the test set once per
   final configuration.
4. **Graphs.** Build one graph per window. Use no graph-derived statistics in the base MLP
   features.

## Decision log
| Date | Decision | Reason |
|---|---|---|
| 2026-10-28 | Dataset changed from CADETS_E3 to THEIA_E3 | THEIA_E3 database already available and verified on the research side |
| 2026-10-28 | Coursework consumes raw exports through its own loader; no DB duplication | Independence from the research environment; reproducibility |
| 2026-10-28 | Three-way label scheme; context-preserving window selection | Methodological review by the user |
| 2026-10-29 | Instructor approval complete (Dr. Ling Bai); no further proposal round | Reported by the user |
| 2026-10-29 | Reuse the research-side THEIA_E3 inventory as a read-only reference, and do not re-query what it answered | Avoids duplicate work; the user allowed it |
| 2026-10-29 | Coursework uses DB fields only; raw-CDM-only fields (uid, prot, flags, rc) are out of scope | Frozen scope: the export is from the existing DB |
| 2026-10-29 | GT versions disagree strongly (orthrus 118, reapr 123, threatrace 25,358 unique UUIDs) | Labels are not exhaustive; recorded as a limitation |
| 2026-10-29 | Label policy follows the PIDSMaker convention (orthrus; non-GT = negative). This replaces the 2026-10-28 three-way scheme. | Use the published baseline instead of an ad-hoc scheme (user decision) |
| 2026-10-29 | Coursework use of `ALLOCATION` confirmed | User has permission |
| 2026-10-29 | Assess benign attribute/workload/neighborhood diversity before full training; retain THEIA_E3, MLP and GraphSAGE | Event volume alone does not establish behavioral coverage. THEIA_E5 is a possible future external-validation dataset only; no dataset or architecture is added. |
| 2026-10-29 | Final scope: prioritize complete deep-learning workflow; stop expanding diversity analysis and implement THEIA_E3 MLP vs GraphSAGE | Dr. Ling Bai confirmed workflow quality matters more than high detection scores. Features/objective fixed in README; real export and Slurm smoke prepared for review. This supersedes the diversity gate and earlier open objectives. |
