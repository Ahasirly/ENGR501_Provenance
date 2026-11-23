# How the reported runs were executed (author's cluster setup, for reference)

**You do not need this folder to reproduce the project.** The reproduction pipeline is
[`notebooks/reproduce.ipynb`](../notebooks/reproduce.ipynb), which runs on an ordinary CPU machine. This folder
records how the author ran the same steps as batch jobs on the UBC ARC Sockeye cluster: the exact Slurm scripts,
the compute configuration, and the job IDs behind every reported number. The jobs call the same functions as
the notebook.

## Compute configuration used

| Item | Setting |
|---|---|
| Cluster | UBC Advanced Research Computing, Sockeye; partition `skylake` |
| Per job | 1 node, 1 task, 8 CPU cores (Intel Xeon Gold 6130), 48 GB requested; no GPU |
| Measured peak memory | MLP 1.2 GiB, GraphSAGE 1.3 GiB |
| OS / Python | Rocky Linux 9, CPython 3.9.25 |
| Packages | `torch==2.5.1+cpu`, `numpy==1.26.4` ([`requirements-cpu.txt`](../requirements-cpu.txt); per-job `pip freeze` in `results/runs/*/environment.lock.txt`) |
| Determinism settings | `torch.use_deterministic_algorithms(True)`, fixed seeds, `PYTHONHASHSEED=42`, `OMP_NUM_THREADS=MKL_NUM_THREADS=8` |
| Database | PostgreSQL 17 in an Apptainer container on node-local disk, restored from PIDSMaker's `theia_e3.dump` (MD5 `ec1448a25269b0b903c1cfdf182c42c1`) for each export job |

| Job type | Measured time |
|---|---|
| Export (restore 110 s, five queries 264 s, split 106 s, finalize/validate 144 s) | 10.7–13.8 min |
| MLP: in-job tests + 10 epochs + evaluation | 34–37 min (training 25.0–26.6 min) |
| GraphSAGE: same | 44–46 min (training 32.8–36.4 min) |
| Re-scoring all ten archived models | 31.7 min |

## Notebook step ↔ Slurm script

| Notebook step | Script | Jobs behind the reported results |
|---|---|---|
| C.2 export | [`export.sbatch`](export.sbatch) → `python -m engr501.export prepare/split/finalize` | 14049209 (archived export); 14119891 (re-run, 675/675 files identical) |
| C.3 train + evaluate | [`train.sbatch`](train.sbatch) → in-job tests, `python -m engr501.experiment train`, `evaluate` (one model and seed per job) | seed 42: 14049272 (MLP), 14049273 (GraphSAGE); seeds 43–46: 14049480–83 (MLP), 14049484–87 (GraphSAGE); seed-42 re-run 14119884/5 (bit-identical) |
| C.4 evaluate archived models | [`rescore.sbatch`](rescore.sbatch) → `python -m engr501.verify` | 14119886 (all ten identical) |
| C.5 archive + tables/figures | `python -m engr501.archive`, `python -m engr501.results` (login node) | — |
| (orchestration) | [`run_on_slurm.sh`](run_on_slurm.sh): stages `check, snapshot, export, train, wait, status, verify-export, collect, results, rescore, probe`, `--dry-run`; the source is frozen with `git archive` and jobs run that snapshot | verification campaigns of 2026-11-19 |
| diagnostics (analysis only) | [`diagnose.sbatch`](diagnose.sbatch) → `tools/diagnose_scores.py` | 14049488 |
| determinism probe | [`probe.sbatch`](probe.sbatch) → `tools/determinism_probe.py` | 14120506 |
| historical smoke test | [`smoke.sbatch`](smoke.sbatch) | 14044276, 14044448 |

`tools/` also holds the analysis scripts run on 2026-11-16 (`analyze_runs.py`, `aggregate_seeds.py`,
`rank_metrics.py`, `threshold_sensitivity.py`, `compare_runs.py`) and `node_context.py`. The latter wrote
`results/diagnostics/` from the original score CSVs.

## Using these scripts on a Slurm cluster

```bash
cp cluster/site.env.example cluster/site.env     # paths, Slurm account, dump, labels, database helper
cluster/run_on_slurm.sh --help
cluster/run_on_slurm.sh --dry-run all           # prints every sbatch command, submits nothing
cluster/run_on_slurm.sh submit                  # export + 10 jobs (two chains, at most 2 jobs at once)
cluster/run_on_slurm.sh wait,verify-export,collect,results
```

The export job expects a shell helper that defines `pg_up`, `pg_tool` and `pg_down` for a job-local PostgreSQL
server ([`pgdb/README.md`](pgdb/README.md)). Sockeye-specific notes: jobs cannot be submitted from `/arc/home`
(the driver submits from its state directory on scratch), and compute nodes have no `git` (the commit is passed
in from the submitting shell).
