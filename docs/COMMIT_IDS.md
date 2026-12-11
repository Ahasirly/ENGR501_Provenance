# Commit IDs and redactions before publication

On 2026-11-25, before the first push, the history was rewritten with `git filter-branch`. Every commit
kept its message and dates, but the following were changed:

1. **Author.** The author and committer became `Luke`, with no e-mail address.
2. **Report and slides.** `report/` and `presentation/` were removed from every commit; they are submitted
   separately.
3. **Cluster account names.** The cluster allocation and the user name were replaced by the words
   `ALLOCATION` and `USERNAME` in every text file, for example `/scratch/ALLOCATION/USERNAME/engr501/...`.
4. **Hashes.** Where a SHA-256 of an edited file is recorded in another file, it was replaced by the hash
   of the edited file. This affects the `files` lists in `results/runs/*/run.json`,
   `run_json_sha256` in `results/final/provenance.json`, `results/diagnostics/operation_mix.json` and
   `results/export/core_14049209/export_inputs.sha256`.

The archive integrity checks therefore pass on the published files. Only paths changed: no number,
score, checkpoint, config or source file. Notebook Part A on the redacted repository regenerates all 980
numbers with 0 differences, and the tables, figures and `provenance.json` byte-identical.

Commit IDs are computed from this metadata and content, so every ID changed. Records and docs written
before the rewrite cite the **original** IDs:

- `results/runs/*/run.json` and `results/runs/*/repo_commit.txt`
- `results/final/provenance.json`
- the export manifests
- `results/verification/`
- the docs

Use this table to find a cited commit in the published history.

| Original ID | Published ID | Subject |
|---|---|---|
| `87087bc` | `9357058` | Set up ENGR 501 project docs and THEIA_E3 inspection job |
| `5b7c851` | `85aece3` | Add THEIA_E3 inspection results from job 13772638 |
| `46d5a82` | `f3c2ab3` | Add follow-up inspection job: per-node orthrus activity and repeated edges |
| `5062278` | `6d65377` | Checkpoint THEIA_E3 MLP and GraphSAGE implementation |
| `051df41` | `dfc5e04` | Record 2026-11-12 setup attempt and report evidence index |
| `0cc63df` | `6b51e32` | Record coursework environment, real-data export 14044085 and smoke run 14044276 |
| `7918181` | `10e7746` | Adopt PIDSMaker edge-batch updates and max_val_loss threshold |
| `9500840` | `5041360` | Record smoke rerun 14044448 with PIDSMaker-aligned training |
| `ee6b55a` | `d174118` | Export by contiguous range queries split into per-window CSVs; add full-period export config |
| `8553c15` | `1da6ae8` | Add per-model training job, pilot config and stdlib run analysis/plots |
| `f69be0a` | `6974aa7` | Record export equivalence check 14049208 and start report draft |
| `b01811c` | `18bb81c` | train.sbatch: take commit from submitter (no git on compute nodes); log overnight progress |
| `a8522df` | `5f6d894` | Exact resume from last completed epoch with regression test; per-50-window progress; README job docs |
| `aae62ca` | `a7a9262` | Record full-period pilot; fix seed-replicate configs (43-46) before any test results |
| `1b69cc2` | `cbadf8e` | Add seed aggregation script |
| `18cbe83` | `1890729` | Core seed-42 results (jobs 14049272/14049273), analysis, threshold sensitivity and score diagnostics tooling |
| `2fa7d8d` | `58fa29f` | Seed-42 core results write-up and score diagnostics (job 14049488) |
| `177e8b3` | `142e9d8` | Report draft: dataset stats, results and discussion for seed 42; evidence index |
| `4888d92` | `0143dd3` | Fix wording of positive max-operation statement |
| `e5dd7a0` | `4c3d5dd` | Seed replicates 42-46: results, aggregates, rank metrics, report draft 5.4 and discussion |
| `1ff8863` | `f539782` | Reproducibility tooling: run archive with checkpoints and lossless scores, path-configurable Slurm jobs, full-reproducti |
| `208787b` | `fc92e74` | Driver: submit Slurm jobs from the campaign state directory |
| `294a091` | `222100c` | Results-only workflow, final tables/figures/numbers, quick start, validation and environment tooling, tests, docs (in pr |
| `34b06a0` | `e611605` | Report and slide sources, results documentation, PostgreSQL helper template, probe job fix |
| `01bece0` | `10d5d84` | Report PDF, presentation materials, verification evidence (export, rescore, seed-42 retraining, determinism probe), docu |
| `1b9f008` | `ebfc666` | Slides PDF, validator float64 row sums, ignore NFS temp files |
| `5ba14d2` | `2d0a313` | Final verification records: clean-clone quick start with tests, export validation; checklist complete |
| `e560220` | `2327b05` | Notebook-based reproduction pipeline: package modules for export/validation/archive/results/verification, notebooks/repr |
| `51b2ae2` | `93dbd9c` | Record fresh-clone verification of the notebook pipeline; progress log |
| `9807ff7` | `a1b4e72` | Set repository URL (github.com/Ahasirly/ENGR501_Provenance) in report and README; rebuild report PDF |
