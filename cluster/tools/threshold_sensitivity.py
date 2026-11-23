"""Secondary analysis: alert metrics under fixed benign-validation quantile thresholds.

The primary protocol is PIDSMaker `max_val_loss` (quantile 1.0). The other quantiles are a
pre-specified sensitivity grid (0.999, 0.99, 0.95), computed from benign validation scores only
and reported for every model; none is selected using test results. Reads the saved score CSVs.
Usage: python3 cluster/tools/threshold_sensitivity.py --run mlp=RUN/mlp --run graphsage=RUN/graphsage --out DIR
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from engr501.metrics import binary_metrics, threshold_from_benign  # noqa: E402

QUANTILES = (1.0, 0.999, 0.99, 0.95)


def scores(path, labelled):
    with Path(path).open(newline='') as handle:
        rows = list(csv.DictReader(handle))
    return [(float(r['score']), int(r['label']) if labelled else None) for r in rows]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='append', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    result = {}
    lines = ['# Threshold sensitivity (secondary analysis)', '',
             'Primary protocol = quantile 1.0 (`max_val_loss`). Other rows: pre-specified benign-validation',
             'quantiles; not used to select anything. Strict `score > threshold`.', '',
             '| Model | Val quantile | Threshold | Alerts | TP | FP | Precision | Recall | F1 | Val alert rate |',
             '|---|---|---|---|---|---|---|---|---|---|']
    for item in args.run:
        name, run = item.split('=', 1)
        val = [s for s, _ in scores(Path(run) / 'val_scores.csv', False)]
        test = scores(Path(run) / 'test_scores.csv', True)
        labels, values = [y for _, y in test], [s for s, _ in test]
        result[name] = []
        for q in QUANTILES:
            t = threshold_from_benign(val, quantile=q)
            m = binary_metrics(labels, values, t)
            m.update(quantile=q, threshold=t, alerts=m['tp'] + m['fp'], val_alert_rate=sum(v > t for v in val) / len(val))
            result[name].append(m)
            lines.append(f"| {name} | {q} | {t:.4f} | {m['alerts']:,} | {m['tp']} | {m['fp']:,} | {m['precision']:.4f} | "
                         f"{m['recall']:.4f} | {m['f1']:.4f} | {m['val_alert_rate']:.4f} |")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'threshold_sensitivity.json').write_text(json.dumps(result, indent=2) + '\n')
    (out / 'threshold_sensitivity.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
