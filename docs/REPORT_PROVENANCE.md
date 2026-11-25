# Provenance of every reported number

The report (`report/main.tex`) and the slides (`presentation/slides.tex`; both not yet published in this
repository) contain **no typed result
numbers**. Each result is a macro `\res{key}` defined in `results/final/numbers.tex`, which
`engr501.results.generate` (notebook Part A) generates together with `results/final/numbers.json` (the same keys, raw
values). An unknown key stops the LaTeX build. The chain for any number is:

```
\res{key} ─ results/final/numbers.json[key]
          ─ src/engr501/results.py (SHA-256 in results/final/provenance.json)
          ─ results/runs/<model>_s<seed>/  (files verified against run.json SHA-256 list)
               run.json: Slurm job, source commit, config SHA-256, checkpoint SHA-256,
                         export manifest SHA-256, original score-file SHA-256
          ─ export job 14049209 (results/export/core_14049209/manifest.json, SHA-256 7b7ed55d…)
          ─ PIDSMaker theia_e3.dump (MD5 ec1448a2…) + Orthrus labels (configs/orthrus_gt_theia_e3.sha256)
```

## Runs

Commit IDs below are the original ones; their IDs in the published history are listed in
[`COMMIT_IDS.md`](COMMIT_IDS.md).

| Run | Slurm job | Commit | Config | Checkpoint |
|---|---|---|---|---|
| `mlp_s42` | 14049272 | `a8522df` | `configs/core.json` | `models/mlp_s42/best.pt` |
| `graphsage_s42` | 14049273 | `a8522df` | `configs/core.json` | `models/graphsage_s42/best.pt` |
| `mlp_s43` … `mlp_s46` | 14049480 … 14049483 | `1b69cc2` | `configs/core_seed43..46.json` | `models/mlp_s4x/best.pt` |
| `graphsage_s43` … `graphsage_s46` | 14049484 … 14049487 | `1b69cc2` | same | `models/graphsage_s4x/best.pt` |

All ten use export job 14049209 and environment torch 2.5.1+cpu / numpy 1.26.4 / Python 3.9.25.

## Report elements

| Element | Keys / source |
|---|---|
| Abstract, Introduction | `paired.best_val_loss.wins`, `paired.seeds`, `graphsage.mean.pr_auc`, `mlp.mean.pr_auc`, `runs.zero_f1`, `runs.total` |
| Table I (data) | `data.{train,val,test}.{windows,events,groups}`, `data.{val,test}.nodes`, `data.test.positives` (from `evaluation.json` and `history.jsonl`); `data.export_nodes`, `data.export_windows`, `data.empty_windows` (archived export manifest, accepted only if its SHA-256 equals the runs' manifest hash) |
| Methods: parameters, updates | `mlp.parameters`, `graphsage.parameters` (`metadata.json`), `mlp.s42.updates_per_epoch` (`history.jsonl`) |
| Methods: hyperparameters, split dates, feature sizes | `configs/core.json`, `configs/export_core.json`, `src/engr501/features.py`, `src/engr501/models.py`, `src/engr501/data.py` |
| Methods: dump MD5 | `results/export/core_14049209/manifest.json` → `dump_md5` |
| Fig. 1 (architecture) | drawn in `report/figures/architecture.tex` from `src/engr501/models.py` |
| §V-A text, Fig. 2 | `*.mean/std.best_val_loss`, `paired.best_val_loss.*`, `data.uniform_loss`; figure `fig_loss_curves.pdf` from every `history.jsonl` |
| §V-B text, Table II | `*.s{42..46}.{threshold,alerts,tp,f1,pr_auc,roc_auc}`, `runs.*`, `mlp.s45.*`; each run's primary metrics are recomputed from its archived scores and must equal its `evaluation.json` exactly. "Implant file `/var/log/mail` and three processes executing it": `results/diagnostics/threshold_nodes.json` → `runs.mlp_s45.test_alerts` |
| §V-C text, Table III, Fig. 3 | `paired.{pr_auc,roc_auc,recall_at_1000}.*`, `*.mean/std.*`, `stability.*` (`results/diagnostics/positive_ranks.json`, cross-checked against the archived scores), `s42.ratio_pr_auc`, `graphsage.best_seed.*`, `*.{min,max}.{distinct_positive_scores,largest_positive_tie}`; attack artifact names: `positive_ranks.json` → `nodes` |
| §V-D text, Fig. 4 | `threshold_node.*.runs` (`threshold_nodes.json`, written by `cluster/tools/node_context.py` from the original score CSVs and `nodes.csv`, source hashes recorded), `mix.*.share` (`results/diagnostics/operation_mix.json` ← diagnostics job 14049488), `runs.max_positive_below_threshold`. Event-level statement for seed 42: `results/core_seed42/diagnostics/{mlp,graphsage}/val_top_and_positive_nodes.csv` (rank 1 = `/dev/pts/0`, `EVENT_MODIFY_FILE_ATTRIBUTES`). `/dev/pts/0` validation events: export `events/*.csv` (query in `docs/REPRODUCIBILITY.md` §6) |
| §V-D quantile grid, Fig. 5 | `paired.q0.999.*`, `*.q0.999.{mean,min,max}.*`; table `results/final/tables/threshold_sensitivity.*` |
| §V-E (discussion) | `*.spearman_valloss_prauc` |
| §VI reproducibility claims | `results/verification/export_reproduction_14119891.json` (675/675 identical), `results/verification/rescore_14119886.json` (all ten runs identical), `results/verification/rerun_{mlp,graphsage}_s42_*.json` (bit-identical retraining) |
| Related work, PIDSMaker settings | `report/references.bib`; PIDSMaker `config/orthrus.yml`, `orthrus_non_snooped.yml` at commit `438a05a7` |

## Slides and narration

The slides use the same macros and figures. `presentation/SCRIPT.md` lists the key behind every spoken
number. Rounded spoken values ("about 17 to 28", "twenty percent") are roundings of those keys.

## Regenerating

```bash
# notebook Part A, or: PYTHONPATH=src python -m engr501.results --compare results/final/numbers.json
report/build.sh                     # report and slides PDFs
```
