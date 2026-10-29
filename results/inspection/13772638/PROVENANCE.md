# Provenance of job 13772638

`manifest.txt` is the file the job wrote, unchanged. Its `repo_commit: uncommitted` is wrong:
git is not available on the compute node, so the fallback value was printed. The commit was
reconstructed afterwards, on the login node (2026-10-29), as follows.

| Check | Result |
|---|---|
| Commit `87087bc` time vs. job times (`sacct`) | Commit 10:31:46; submitted 10:36:26; started 10:36:29; ended 10:51:56 (PDT) |
| Batch script stored by Slurm (`sacct -j 13772638 -B`) vs. `git show 87087bc:tools/inspect_theia/inspect_theia.sbatch` | Byte-identical |
| `make_gt_cte.py` and every `sql/*.sql` in the working tree vs. `87087bc` | Identical SHA-256; last modified 10:13–10:14, before the commit |
| `gt_cte.sql` written by the job vs. `make_gt_cte.py` re-run on the same `Ground_Truth/` | Byte-identical (SHA-256 `851b39a4…0ac8d4`) |

Conclusion: the job executed the scripts of commit `87087bc`. The only later change to
`inspect_theia.sbatch` is a comment (submission instructions), made 10:36:39, after
submission.

Follow-up jobs (`inspect_followup.sbatch`) record the commit passed at submit time and the
SHA-256 of every input file, so this reconstruction is not needed for them.

Not copied into the repo: `gt_cte.sql` (regenerable) and the `.err` files (Apptainer INFO
lines only).
