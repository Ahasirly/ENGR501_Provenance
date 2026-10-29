"""Combine the two completed runs; refuse comparisons with different inputs/configs."""
import argparse
import csv
import json
from pathlib import Path


def compare(mlp, graphsage, destination):
    rows = []
    shared = None
    for architecture, folder in [('mlp', mlp), ('graphsage', graphsage)]:
        root = Path(folder)
        metadata = json.loads((root / 'metadata.json').read_text())
        config = json.loads((root / 'config.json').read_text())
        metrics = json.loads((root / 'evaluation.json').read_text())
        identity = (config, metadata['dataset_manifest_sha256'], metadata['source_sha256'],
                    metrics['n_nodes'], metrics['n_positive'])
        if metadata['architecture'] != architecture or (shared is not None and shared != identity):
            raise ValueError('runs differ in architecture assignment, data, code, config or evaluation population')
        shared = identity
        row = {key: metrics[key] for key in ['precision', 'recall', 'f1', 'pr_auc',
            'apparent_false_positive_rate', 'n_nodes', 'n_positive']}
        row.update(model=architecture, export_kind=metrics['export_kind'])
        row.update({key: metadata[key] for key in ['parameter_count', 'training_wall_seconds',
                                                   'peak_rss_kib', 'best_val_loss']})
        rows.append(row)
    with Path(destination).open('x', newline='') as handle:
        writer = csv.DictWriter(handle, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'Comparison saved: {destination}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mlp', required=True)
    parser.add_argument('--graphsage', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    compare(args.mlp, args.graphsage, args.out)
