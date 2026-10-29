# Comparing MLP and GraphSAGE for Anomaly Detection in System Provenance Graphs

ENGR 501 Deep Learning, UBC Okanagan. Course project (self-defined, 40% of course grade).

> **Status: Phase 1, implementation preparation.** The instructor (Dr. Ling Bai) has approved
> the project. A read-only THEIA_E3 inspection job has been prepared but **not yet run**.
> No model code, environment or results exist yet.

## Research question

Does incorporating graph structural information improve anomaly detection performance
compared with using node features alone?

This is a controlled deep-learning comparison. It is not a production intrusion detection
system, and it is not a new security method. GraphSAGE is **not** assumed to outperform the
MLP. "No improvement" is a valid answer.

## Models

| Model | Input | Uses graph connectivity |
|---|---|---|
| MLP (baseline) | Node features | No |
| GraphSAGE | The same node features plus graph connectivity | Yes |

Both models use the same data, features, time-based split, training objective, training
procedure, anomaly scoring and evaluation protocol.

The training objective and loss are **not yet decided**. They will be chosen after we
inspect the real dataset (see [`docs/dataset_verification.md`](docs/dataset_verification.md)).

## Dataset

The dataset is DARPA Transparent Computing Engagement 3, **THEIA** (THEIA_E3).

- **Ready:** the PostgreSQL database dump. It has been verified on the research side and is
  not part of this repository.
- **Not yet verified:** graph features and the mapping from ground truth to graph nodes.

The coursework reads only a **small exported subset**: raw nodes, events and labels, plus a
manifest. A loader written in this repository reads that subset. The format is defined in
[`docs/data_interface.md`](docs/data_interface.md).

No dataset files are stored in this repository. A small synthetic provenance graph will be
used **only** to validate the pipeline.

## Documentation

| File | Contents |
|---|---|
| [`docs/proposal.md`](docs/proposal.md) | One-page project proposal (approved by the instructor) |
| [`docs/project_plan.md`](docs/project_plan.md) | Frozen scope, roadmap, constraints and decision log |
| [`docs/data_interface.md`](docs/data_interface.md) | Export format, subset strategy and leakage controls |
| [`docs/dataset_verification.md`](docs/dataset_verification.md) | Dataset properties to verify before choosing the objective |
| [`docs/inspection_plan.md`](docs/inspection_plan.md) | Read-only THEIA_E3 inspection: scope, exact commands, resources (not yet executed) |

## Planned repository layout

These directories are created as each phase begins. Large files never go into git.

```
configs/    experiment configs (YAML)
src/        package: data loading, featurisation, models, objectives, scoring, evaluation
scripts/    command-line entry points (train, evaluate, inspect, figures)
slurm/      Slurm batch scripts (compute nodes only)
tools/      read-only export/inspection scripts for THEIA_E3
tests/      unit tests (shapes, determinism, leakage checks)
docs/       project documentation
report/     technical report (two-column LaTeX)
results/    small summary tables and figures only
data/, runs/  symlinks to external storage (gitignored)
```

## Computing environment

The project runs on the UBC Sockeye HPC cluster with Slurm.

- Training and inspection run only as Slurm jobs, never on login nodes.
- The coursework environment is separate from the research (PIDSMaker) environment.
- Coursework use of the research group's allocation is confirmed. Coursework outputs go only
  under `/scratch/ALLOCATION/USERNAME/engr501/`.

## Reproduction

To be written once the pipeline exists. The aim is to go from a fresh clone, plus the export
manifest, to the reported tables using documented commands.

## Deliverables

- 4–6-page double-column technical report
- This repository, with a comprehensive README
- Results, plus trained models or reproduction instructions
- A 3-minute presentation video
