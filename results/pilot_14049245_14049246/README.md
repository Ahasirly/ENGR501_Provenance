# Full-period pilot (2026-11-16): jobs 14049245 (MLP) and 14049246 (GraphSAGE)

`configs/pilot.json` = `configs/core.json` with 1 epoch. Training and validation only: the
pilot never opened test windows or labels (`EVALUATE=0`). Purpose: runtime/memory/update
measurement before the 10-epoch runs. Code snapshot `b01811c`, export `core_14049209`.

| Model | Updates/epoch | Train loss | Val loss | Epoch time incl. val | Job wall | Peak RSS |
|---|---|---|---|---|---|---|
| MLP | 3,112 | 1.3771 | 1.4851 | 146 s | 8 min 24 s | 1.2 GB |
| GraphSAGE | 3,112 | 0.9717 | 1.3235 | 159 s | 8 min 20 s | 1.2 GB |

Largest train window: 49,090 groups, 11,067 nodes. Uniform-guess loss over 15 classes is 2.708.
Conclusion: 10 epochs ≈ 25–30 min per model, far inside the 6 h cap; core runs launched
(14049272 MLP, 14049273 GraphSAGE). Earlier attempts 14049240/14049241 failed at start-up because
compute nodes have no `git` (fixed in `b01811c`; their empty run dirs are kept).
