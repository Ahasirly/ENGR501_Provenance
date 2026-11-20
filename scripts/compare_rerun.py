"""Compare a retrained run with its archived counterpart (bit-level reproduction check).

Compares: every epoch and every per-window loss in history.jsonl (wall-clock fields ignored),
the best checkpoint SHA-256, the SHA-256 of the val/test score CSVs, the threshold and all
primary metrics. Exit 0 only if everything is identical.
Usage: compare_rerun.py --job-root RUNS/core_s42_mlp_<job> --model mlp [--archive results] [--out F.json]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from engr501.data import sha256  # noqa: E402

KEYS = ('threshold', 'tp', 'fp', 'fn', 'tn', 'precision', 'recall', 'f1', 'pr_auc', 'best_epoch', 'n_nodes', 'n_positive')


def history(path):
    return [{k: v for k, v in json.loads(l).items() if k != 'elapsed_seconds'} for l in Path(path).read_text().splitlines() if l]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-root', required=True)
    parser.add_argument('--model', required=True, choices=['mlp', 'graphsage'])
    parser.add_argument('--archive', default=str(Path(__file__).resolve().parents[1] / 'results'))
    parser.add_argument('--out')
    args = parser.parse_args()
    run = Path(args.job_root) / args.model
    seed = json.loads((run / 'config.json').read_text())['seed']
    ref = Path(args.archive) / 'runs' / f'{args.model}_s{seed}'
    info = json.loads((ref / 'run.json').read_text())
    new_meta = json.loads((run / 'metadata.json').read_text())
    new_eval, old_eval = (json.loads((d / 'evaluation.json').read_text()) for d in (run, ref))
    hn, ho = history(run / 'history.jsonl'), history(ref / 'history.jsonl')
    first_diff = next((i + 1 for i, (a, b) in enumerate(zip(hn, ho)) if a != b), None)
    report = dict(run=str(run), reference=str(ref), seed=seed, model=args.model,
                  reference_slurm_job=info['slurm_job_id'], rerun_slurm_job=new_meta.get('slurm_job_id'),
                  rerun_commit=(Path(args.job_root) / 'repo_commit.txt').read_text().strip()
                  if (Path(args.job_root) / 'repo_commit.txt').exists() else None,
                  reference_commit=info['repo_commit'],
                  same_export=new_meta['dataset_manifest_sha256'] == info['dataset_manifest_sha256'],
                  history_identical=hn == ho, epochs=len(hn), first_differing_epoch=first_diff,
                  checkpoint_identical=new_meta['checkpoint_sha256'] == info['checkpoint_sha256'],
                  val_scores_identical=sha256(run / 'val_scores.csv') == info['scores']['source_sha256']['val_scores.csv'],
                  test_scores_identical=sha256(run / 'test_scores.csv') == info['scores']['source_sha256']['test_scores.csv'],
                  metrics_identical={k: new_eval[k] == old_eval[k] for k in KEYS},
                  training_wall_seconds=dict(reference=json.loads((ref / 'metadata.json').read_text())['training_wall_seconds'],
                                             rerun=new_meta['training_wall_seconds']))
    report['bit_identical'] = (report['history_identical'] and report['checkpoint_identical'] and report['same_export']
                               and report['val_scores_identical'] and report['test_scores_identical']
                               and all(report['metrics_identical'].values()))
    text = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(text + '\n')
    print(text)
    sys.exit(0 if report['bit_identical'] else 1)


if __name__ == '__main__':
    main()
