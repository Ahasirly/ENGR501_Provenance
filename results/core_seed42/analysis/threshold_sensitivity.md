# Threshold sensitivity (secondary analysis)

Primary protocol = quantile 1.0 (`max_val_loss`). Other rows: pre-specified benign-validation
quantiles; not used to select anything. Strict `score > threshold`.

| Model | Val quantile | Threshold | Alerts | TP | FP | Precision | Recall | F1 | Val alert rate |
|---|---|---|---|---|---|---|---|---|---|
| mlp | 1.0 | 17.3938 | 7 | 0 | 7 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| mlp | 0.999 | 9.4463 | 4,819 | 9 | 4,810 | 0.0019 | 0.0763 | 0.0036 | 0.0006 |
| mlp | 0.99 | 6.9639 | 44,159 | 34 | 44,125 | 0.0008 | 0.2881 | 0.0015 | 0.0088 |
| mlp | 0.95 | 5.2562 | 103,025 | 88 | 102,937 | 0.0009 | 0.7458 | 0.0017 | 0.0495 |
| graphsage | 1.0 | 21.3388 | 1 | 0 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| graphsage | 0.999 | 8.2483 | 574 | 32 | 542 | 0.0557 | 0.2712 | 0.0925 | 0.0010 |
| graphsage | 0.99 | 6.5539 | 7,611 | 81 | 7,530 | 0.0106 | 0.6864 | 0.0210 | 0.0100 |
| graphsage | 0.95 | 5.0021 | 41,065 | 92 | 40,973 | 0.0022 | 0.7797 | 0.0045 | 0.0500 |
