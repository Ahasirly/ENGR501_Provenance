# THEIA_E3 Read-Only Inspection Plan

> **Status: EXECUTED.** Job 13772638 COMPLETED in 15 min 27 s; all queries returned exit
> code 0. Results are in `data_inspection.md`.
>
> Pre-run notes:
>
> - Allocation use is confirmed (2026-10-29).
> - A concurrency-safety review of `pg_env.sh` and `inspect_theia.sbatch` passed: the job
>   cannot collide with research jobs using THEIA_E3 at the same time.
> - Submit with `--time=03:00:00`, from a shell with no conda environment active.

## Scope

- Many checklist items were already answered by the research-side inventory, so they are
  **not** re-queried. See `dataset_verification.md`, which tags them [R].
- This job covers only the items marked ⏳ there:
  - node-table uniqueness;
  - netflow attributes;
  - the edge-type matrix;
  - events per hour;
  - ground-truth (GT) to database matching and GT event timing;
  - node overlap between splits;
  - window size and window context.

## Safeguards

- **Database:** a throw-away copy, restored on the node's local disk.
  - The research-side `pg_env.sh` does the restore and is **used unmodified**.
  - The `.dump` file is mounted read-only, and the copy is deleted when the job exits.
  - `pg_up` runs `ANALYZE`, but only on this temporary copy.
- **Queries:**
  - Every session sets `default_transaction_read_only = on` and `statement_timeout = 40min`.
  - All queries are `SELECT` only. There is no DDL and no temp tables.
  - The GT UUIDs are passed in as an inline `VALUES` list.
- **Outputs:** aggregate CSVs only (counts, buckets, percentiles, top-20 values). No bulk raw
  rows are exported.
- **Ground truth:** read in place from `PIDSMaker/Ground_Truth/`, never copied into the repo.

## Files (`tools/inspect_theia/`)

| File | Purpose |
|---|---|
| `inspect_theia.sbatch` | The job: restore → queries → manifest → cleanup |
| `make_gt_cte.py` | Builds the `gt(version, attack, uuid)` CTE from orthrus, reapr and threatrace (Python stdlib only; dry-run gives 25,600 rows) |
| `sql/00_header.sql` | Read-only session settings, prepended to every query |
| `sql/01_node_tables.sql` | Rows vs. unique UUIDs vs. unique hashes per node table |
| `sql/02_netflow_attrs.sql`, `sql/03_netflow_top_values.sql` | Netflow missing-value rate, cardinality, top-20 values |
| `sql/04_edge_type_matrix.sql` | operation × (src type, dst type), and dangling endpoints |
| `sql/05_events_per_hour.sql` | Events per ET hour |
| `sql/10_gt_match.sql` | How many GT UUIDs exist in each node table, per version and attack |
| `sql/11_gt_events_15min.sql` | Events touching GT nodes, per 15-min bucket |
| `sql/21_split_overlap.sql` | Nodes shared across the train / val / test / unused date splits |
| `sql/20_window_sizes.sql` | Per-window event and node counts (15 / 60 / 240 min; 04-04, 04-09, 04-10, 04-12) |
| `sql/22_window_context.sql` | Windows per node, and share of its daily activity in its busiest window (04-04, 04-10) |

## Exact commands (to run from a login node after authorization)

```bash
mkdir -p /scratch/ALLOCATION/USERNAME/engr501/logs
# Sockeye refuses submissions from /arc/home: submit from scratch
cd /scratch/ALLOCATION/USERNAME/engr501
sbatch --time=03:00:00 /arc/home/USERNAME/coursework/ENGR501_Provenance/tools/inspect_theia/inspect_theia.sbatch
```

## Resources

| Resource | Request | Basis |
|---|---|---|
| Account / partition | `ALLOCATION` / `skylake` (CPU only, no GPU) | Same as the research `test_db.sbatch` |
| CPUs / memory | 8 / 32 GB | The research restore took 114 s with 8 CPUs and 32 GB |
| Wall time | 3 h (`--time` override; the script header says 2 h) | About 2 min restore plus about 25 queries, 18 of them full scans of the 11 GB `event_table` (no timestamp index); not yet measured |
| Node-local disk | About 23 GB, temporary | Research measurement: 12 GB database plus WAL |
| Scratch output | A few MB of CSVs, in `/scratch/ALLOCATION/USERNAME/engr501/inspection/<jobid>/` | |
| Log | `/scratch/ALLOCATION/USERNAME/engr501/logs/inspect_theia.<jobid>.log` | |

Compute nodes can only write to scratch. After the job, the small CSVs are copied into
`results/inspection/` on the login node, and findings go into `docs/data_inspection.md`.

**Known risk:** the SQL has not been tested against the database. A failing query writes a
`.err` file and the job continues to the next one. `status.txt` records the exit code, row
count and run time of every query.

## Out of scope

- Feature construction.
- PIDSMaker graph extraction.
- Exporting raw data.
- Training.
- Raw CDM fields.

## Focused benign-diversity follow-up (deferred, not executed)

This earlier proposal is deferred by the final scope; it is not a pre-training requirement.
The next reviewed jobs are the real-data export and model smoke test documented in README. Existing evidence,
metric definitions and interpretation are in `data_inspection.md` §Benign-diversity
assessment. It uses train/benign-val only; no new dataset, model, feature construction or
raw export. Earlier queries `30`/`32`/`33` remain separate; this job does not rerun GT checks.

Files: `inspect_diversity.sbatch`, shared SQL prefix `39_diversity_base.sql`, attribute
query `40_diversity_attributes.sql`, behavior query `41_diversity_behavior.sql`, shared
suffix `49_diversity_metrics.sql`. Each assembled statement is SELECT-only, with read-only
sessions and a 40-minute statement timeout. The batch script snapshots/hashes executed
SQL, records failures and metadata, and invokes the existing unmodified disposable-DB
helper. No installs/downloads are required. No job has been submitted for this check.

Exact proposed submission commands (for review before running):

```bash
mkdir -p /scratch/ALLOCATION/USERNAME/engr501/logs
cd /scratch/ALLOCATION/USERNAME/engr501
REPO=/arc/home/USERNAME/coursework/ENGR501_Provenance
sbatch --export=ALL,REPO_COMMIT="$(git -C "$REPO" rev-parse HEAD)" "$REPO/tools/inspect_theia/inspect_diversity.sbatch"
```

Resources: `ALLOCATION`, `skylake`, one node, 8 CPUs, 32 GB RAM, 2 hours, no GPU.
Two aggregate queries each scan/group train+val events. Existing restore measured ~90 s;
query runtimes are unmeasured. `work_mem=128MB` and at most 2 parallel workers per gather
bound individual operations, not total memory. Materialized CTEs/sorts may spill to
node-local temporary disk in addition to the ~23 GB restore footprint; peak is unknown.
Respect timeout/failure evidence before resizing; do not change the window length to fit.
Outputs: scratch `engr501/inspection/<jobid>/` aggregate CSVs, errors, status, manifest,
input SQL snapshots/hashes and batch script. Copy only small summaries back to the repo.

Validation so far is local/static only; SQL has not been executed against PostgreSQL.
Successful database execution and sane denominators are required before any new metric
is reported as a measurement. Review both `.err` files and `status.txt`, then compare
split totals to `05_events_per_hour.csv` (18,602,775 train; 712,059 val events). A failed
or empty query is missing evidence, not evidence of low diversity.
