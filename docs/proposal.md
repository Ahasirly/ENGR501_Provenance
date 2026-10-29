# Project Proposal

> **Status:** discussed with and supported by the instructor, Dr. Ling Bai. Approval is
> complete; no further proposal round is needed. This file is kept as the record of the
> approved scope.
>
> **Later refinement (2026-10-29):** the label policy now follows the published PIDSMaker
> convention (orthrus GT; non-GT nodes are negatives) instead of the three-way scheme
> described below. See `project_plan.md` (decision log).

**Title:** Comparing MLP and GraphSAGE for Anomaly Detection in System Provenance Graphs
**Student:** [Name, student number] | ENGR 501 Deep Learning, UBC Okanagan

## Motivation
Provenance graphs model system activity: processes, files and network flows are the nodes,
and the system events that connect them are the edges. Graph neural networks are widely used
to detect attacks in these graphs. It is often unclear, though, whether the gains come from
graph structure or from node attributes. This project isolates that question in a controlled
deep-learning comparison.

## Research question
Does incorporating graph structural information improve anomaly detection compared with
using node features alone?

## Approach
- **Model A (MLP):** node features only.
- **Model B (GraphSAGE):** the same features, plus aggregation over each node's neighbourhood.
- **Controlled variables:** both models use the same data, features, time-based split,
  training objective, training procedure, anomaly scoring and evaluation. Their depth and
  width are comparable.
- **Benign-trained anomaly detection:**
  - Models are trained on benign periods.
  - Anomaly scores come from prediction error on held-out periods.
- **Candidate objectives,** to be finalised after inspecting the data:
  - masked attribute prediction;
  - feature reconstruction;
  - node-attribute prediction.

## Data

**Dataset:** DARPA Transparent Computing Engagement 3, THEIA.

**Already available:**
- A verified PostgreSQL database with about 44.4M events.
- About 794K file nodes, 278K process (subject) nodes and 186K netflow nodes.

**Still to be verified:**
- Node attributes.
- How time is organised in the data.
- How ground-truth annotations map to graph nodes.
- Whether the labels are exhaustive.

**How labels will be handled.** Entities are split into three groups: known malicious, known
benign, and unknown. A node absent from the attack list is not assumed to be benign unless
the labels are shown to be exhaustive.

**Subset used.** A small, documented subset of time windows covering benign periods and
attack periods. Windows are sized so they keep enough graph context for anomaly detection.
The subset is exported as raw nodes, events and labels, with a reproducibility manifest.

**Synthetic data** is used only to validate the pipeline.

## Evaluation
- **Detection metrics:** precision, recall, F1 and PR-AUC on attack-containing windows.
  - The threshold is chosen from benign validation windows only.
  - The evaluation population (how unknown entities are treated) is stated explicitly.
- **Training behaviour:** training and validation loss curves.
- **Computational cost:** training time and memory.
- **Analysis:** why the models differ, or why they don't. GraphSAGE is not assumed to win.
  "No improvement" is a valid finding.

## Scope
- **In:** a controlled, reproducible comparison of two architectures on a THEIA_E3 subset.
- **Out:**
  - a complete intrusion-detection system;
  - novel security methods;
  - state-of-the-art claims;
  - heterogeneous or temporal GNNs.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| Label granularity, mapping, or exhaustiveness uncertain | Inspect early; three-way labels; coarser evaluation unit if needed |
| Sparse node attributes | Choose objective only after inspection |
| Few attack entities | Multiple seeds; explicit limitations |
| Temporal leakage | Time-window splits with buffers; per-window graphs |

## Relation to research
The dataset is shared with my research. The coursework code, environment and data loader are
kept separate. Any data exported from the research side is documented and disclosed.

## Timeline
| Period | Milestone |
|---|---|
| Early Nov | Approval; data inspection |
| Mid Nov | Objective finalised; synthetic pipeline working |
| Late Nov | Experiments |
| Early–mid Dec | 4–6-page report, GitHub repo with README, 3-minute video |

## Open items
- Final rubric and report template: still to be clarified.
