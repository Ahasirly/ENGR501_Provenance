# Commit IDs

Before publication, the history of this repository was rewritten with `git filter-branch`. The author was set
to `Luke`, commit messages were shortened, cluster account names were replaced by `ALLOCATION` and `USERNAME`,
and files that are not part of the public repository were removed. Where a SHA-256 of an edited file is
recorded in another file, it was updated, so the archive integrity checks pass. Apart from these
replacements, no number, score, checkpoint, configuration or code changed.

Commit IDs are computed from this content, so every ID changed. The run records written during the experiments
(`results/runs/*/run.json`, `results/final/provenance.json`, the export manifests, `results/verification/`)
cite the **original** IDs. This table maps them to the commits in this history.

| Original ID | Commit in this history | Subject |
|---|---|---|
| `87087bc` | `ee0bb2b` | Project setup and THEIA_E3 inspection job |
| `5b7c851` | `e36004e` | Add inspection results |
| `46d5a82` | `ddf1e6f` | Add follow-up inspection job |
| `5062278` | `0d13b9f` | Implement MLP and GraphSAGE models |
| `051df41` | `bfc4102` | Record environment setup |
| `0cc63df` | `be3cfaf` | Add data export and smoke run |
| `7918181` | `98c8992` | Adopt PIDSMaker batching and threshold |
| `9500840` | `7021b92` | Add smoke rerun |
| `ee6b55a` | `1b27d93` | Improve data export |
| `8553c15` | `327587f` | Add training job and analysis tools |
| `f69be0a` | `27d86b2` | Add export equivalence check |
| `b01811c` | `629f214` | Update training job |
| `a8522df` | `66c9610` | Add exact training resume |
| `aae62ca` | `b6b1700` | Add pilot run and seed configs |
| `1b69cc2` | `652fdd5` | Add seed aggregation |
| `18cbe83` | `a88fb97` | Add seed-42 results |
| `2fa7d8d` | `6648a63` | Add score diagnostics |
| `177e8b3` | `53dfda8` | Update docs |
| `4888d92` | `0c06833` | Update docs |
| `e5dd7a0` | `68c4120` | Add five-seed results |
| `1ff8863` | `085b886` | Add reproducibility tooling |
| `208787b` | `019de0b` | Update Slurm driver |
| `294a091` | `a54d26f` | Add results workflow and tests |
| `34b06a0` | `87a7531` | Add results documentation |
| `01bece0` | `8d28286` | Add verification records |
| `1b9f008` | `f0728a9` | Fix export validator |
| `5ba14d2` | `8a2a415` | Add final verification records |
| `e560220` | `63ca0db` | Add notebook reproduction pipeline |
| `51b2ae2` | `5c08234` | Update docs |
| `9807ff7` | `9f269e4` | Update README |
