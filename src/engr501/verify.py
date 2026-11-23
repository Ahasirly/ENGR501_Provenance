"""Re-score archived checkpoints with the current code and compare with the archived results.

For each archived run (ARCHIVE/runs/<run_id>/run.json): verify the checkpoint SHA-256, load it
with the archived config, score validation and test through `experiment.pass_split` (the code
path of `experiment evaluate`), recompute the max_val_loss threshold and the metrics, and
compare against the archive: the complete sorted score arrays (exact float equality), the
threshold, TP/FP/precision/recall/F1/PR-AUC. Nothing is written into run directories; the
only output is a JSON report. Needs the export the runs were trained on (manifest hash check).
Usage: verify_archive(...) or python -m engr501.verify --data EXPORT --archive results --models-dir models --out report.json
"""
import argparse
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np

from .archive import read_npy_gz
from .data import Dataset, read_csv, sha256
from .experiment import THRESHOLD_METHODS, load_config, make_model, pass_split, setup
from .metrics import binary_metrics, threshold_from_benign

KEYS = ('tp', 'fp', 'fn', 'tn', 'precision', 'recall', 'f1', 'pr_auc', 'n_nodes', 'n_positive')


def verify(run_dir, models_dir, dataset, positives, threads):
    info = json.loads((run_dir / 'run.json').read_text())
    config = load_config(run_dir / 'config.json')
    config['threads'] = threads
    torch = setup(config)
    checkpoint_path = Path(models_dir) / info['run_id'] / 'best.pt'
    result = dict(run_id=info['run_id'], checkpoint=str(checkpoint_path))
    if sha256(checkpoint_path) != info['checkpoint_sha256']:
        return dict(result, ok=False, error='checkpoint sha256 mismatch')
    if dataset.manifest_hash != info['dataset_manifest_sha256']:
        return dict(result, ok=False, error='export manifest differs from the one used for training')
    checkpoint = torch.load(checkpoint_path, map_location='cpu', weights_only=True)
    model = make_model(info['model'], config)
    model.load_state_dict(checkpoint['model'])
    model.eval()
    t0 = time.monotonic()
    _, val = pass_split(model, dataset, 'val', config, collect_scores=True)
    _, test = pass_split(model, dataset, 'test', config, collect_scores=True)
    threshold = THRESHOLD_METHODS[config['threshold_method']] * threshold_from_benign(list(val.values()), quantile=1.0)
    ordered = sorted(test)
    metrics = binary_metrics([int(u in positives) for u in ordered], [test[u] for u in ordered], threshold)
    # Archived compact scores are sorted descending with ties in UUID order: rebuild the same way.
    def sorted_desc(scores):
        keys = sorted(scores)
        values = np.array([scores[k] for k in keys], dtype=np.float32)
        order = np.argsort(-values, kind='stable')
        return values[order], [keys[i] for i in order]
    val_now, _ = sorted_desc(val)
    test_now, test_keys = sorted_desc(test)
    labels_now = np.array([int(k in positives) for k in test_keys], dtype=np.uint8)
    archived = {n: read_npy_gz(run_dir / 'scores' / f'{n}.npy.gz') for n in ('val_score', 'test_score', 'test_label')}
    saved_eval = json.loads((run_dir / 'evaluation.json').read_text())
    saved_threshold = json.loads((run_dir / 'threshold.json').read_text())['value']
    checks = dict(
        val_scores_identical=bool(np.array_equal(val_now, archived['val_score'])),
        test_scores_identical=bool(np.array_equal(test_now, archived['test_score'])),
        test_labels_identical=bool(np.array_equal(labels_now, archived['test_label'])),
        threshold_identical=threshold == saved_threshold,
        metrics_identical={k: metrics[k] == saved_eval[k] for k in KEYS},
        best_epoch_identical=checkpoint['epoch'] == saved_eval['best_epoch'])
    max_diff = float(np.max(np.abs(test_now.astype(np.float64) - archived['test_score']))) \
        if len(test_now) == len(archived['test_score']) else None
    ok = all(v for k, v in checks.items() if k != 'metrics_identical') and all(checks['metrics_identical'].values())
    return dict(result, ok=ok, checks=checks, max_abs_test_score_diff=max_diff, threshold=threshold,
                metrics={k: metrics[k] for k in KEYS}, seconds=time.monotonic() - t0)


def verify_archive(data, archive, models_dir, runs=None, threads=8, out=None, log=print):
    """Re-score archived checkpoints on export `data`; returns the report (report['all_ok'])."""
    dataset = Dataset(data)
    dataset._verify('labels.csv')
    positives = {r['node_uuid'] for r in read_csv(dataset.root / 'labels.csv')}
    run_dirs = sorted(p.parent for p in Path(archive).glob('runs/*/run.json'))
    if runs:
        run_dirs = [d for d in run_dirs if d.name in set(runs)]
    if not run_dirs:
        raise ValueError('no archived runs found')
    report = dict(export=str(dataset.root), export_manifest_sha256=dataset.manifest_hash, host=platform.node(), runs=[])
    for run_dir in run_dirs:
        r = verify(run_dir, models_dir, dataset, positives, threads)
        log(json.dumps({k: r.get(k) for k in ('run_id', 'ok', 'max_abs_test_score_diff', 'error', 'seconds')}))
        report['runs'].append(r)
    report['all_ok'] = all(r['ok'] for r in report['runs'])
    if out:
        Path(out).write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', required=True)
    parser.add_argument('--archive', required=True)
    parser.add_argument('--models-dir', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--threads', type=int, default=8)
    parser.add_argument('--runs', nargs='*', help='run ids (default: all archived runs)')
    args = parser.parse_args()
    report = verify_archive(args.data, args.archive, args.models_dir, args.runs, args.threads, args.out)
    print('ALL OK' if report['all_ok'] else 'MISMATCHES FOUND')
    sys.exit(0 if report['all_ok'] else 1)


if __name__ == '__main__':
    main()
