"""Archive one evaluated run: small records, verified checkpoint, lossless compact scores.

Input: a Slurm run directory JOB_ROOT written by slurm/train.sbatch (JOB_ROOT/<model>/ holds
config/metadata/history/threshold/evaluation, best.pt and {val,test}_scores.csv).
Output (all derived, deterministic bytes):
  <archive>/runs/<run_id>/      config.json metadata.json history.jsonl threshold.json
                                evaluation.json environment.lock.txt tests.log repo_commit.txt
                                repo_status.txt batch_script.sh external_artifacts.sha256 run.json
  <archive>/runs/<run_id>/scores/{val,test}_score.npy.gz  float32, sorted by descending score
                                (stable; ties keep node-UUID order), test_label.npy.gz uint8 aligned
  <models>/<run_id>/best.pt     copied only after its SHA-256 matches metadata.checkpoint_sha256
The score files drop node UUIDs; they are LOSSLESS for every score-based metric because
the saved scores are float32 values (checked exactly here). Usage:
  python scripts/collect_run.py --job-root RUNS/core_s43_mlp_14049480 --model mlp \
      --archive results --models models [--run-id mlp_s43]
"""
import argparse
import csv
import gzip
import io
import json
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from engr501.data import sha256  # noqa: E402

RECORDS = ('config.json', 'metadata.json', 'history.jsonl', 'threshold.json', 'evaluation.json')
JOB_FILES = ('environment.lock.txt', 'tests.log', 'repo_commit.txt', 'repo_status.txt', 'batch_script.sh', 'node.txt')


def write_npy_gz(path, array):
    """gzip(.npy) with mtime=0 and no file name, so equal arrays give equal bytes."""
    buffer = io.BytesIO()
    np.lib.format.write_array(buffer, np.ascontiguousarray(array), allow_pickle=False)
    with path.open('wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=9) as gz:
        gz.write(buffer.getvalue())


def read_npy_gz(path):
    with gzip.open(path, 'rb') as gz:
        return np.lib.format.read_array(io.BytesIO(gz.read()), allow_pickle=False)


def load_scores(path, labelled):
    scores, labels = [], []
    with Path(path).open(newline='') as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ['node_uuid', 'score', 'is_alert', 'label']:
            raise ValueError(f'unexpected score columns in {path}')
        uuids = []
        for row in reader:
            uuids.append(row['node_uuid'])
            scores.append(float(row['score']))
            if labelled:
                labels.append(int(row['label']))
    if uuids != sorted(uuids) or len(set(uuids)) != len(uuids):
        raise ValueError(f'{path}: expected unique node UUIDs in sorted order')
    s64 = np.array(scores, dtype=np.float64)
    s32 = s64.astype(np.float32)
    if not np.array_equal(s32.astype(np.float64), s64) or not np.isfinite(s64).all():
        raise ValueError(f'{path}: scores are not exactly representable as float32')
    order = np.argsort(-s32, kind='stable')
    return s32[order], (np.array(labels, dtype=np.uint8)[order] if labelled else None)


def collect(job_root, model, archive, models_dir, run_id=None):
    job_root, run = Path(job_root), Path(job_root) / model
    for name in RECORDS + ('best.pt', 'val_scores.csv', 'test_scores.csv'):
        if not (run / name).exists():
            raise FileNotFoundError(f'{run / name} (run not evaluated?)')
    config = json.loads((run / 'config.json').read_text())
    meta = json.loads((run / 'metadata.json').read_text())
    evaluation = json.loads((run / 'evaluation.json').read_text())
    if meta['architecture'] != model:
        raise ValueError(f'{run}: metadata architecture {meta["architecture"]} != {model}')
    if sha256(run / 'best.pt') != meta['checkpoint_sha256']:
        raise ValueError(f'{run}: best.pt does not match metadata.checkpoint_sha256')
    run_id = run_id or f"{model}_s{config['seed']}"
    dest = Path(archive) / 'runs' / run_id
    if dest.exists():
        raise FileExistsError(f'{dest} exists; refusing to overwrite an archived run')
    (dest / 'scores').mkdir(parents=True)
    for name in RECORDS:
        shutil.copyfile(run / name, dest / name)
    copied_job_files = [n for n in JOB_FILES if (job_root / n).exists()]
    for name in copied_job_files:
        shutil.copyfile(job_root / name, dest / name)
    external = {f'{model}/{n}': sha256(run / n) for n in ('best.pt', 'last.pt', 'test_scores.csv', 'val_scores.csv')
                if (run / n).exists()}
    (dest / 'external_artifacts.sha256').write_text(''.join(f'{h}  {n}\n' for n, h in external.items()))
    val, _ = load_scores(run / 'val_scores.csv', False)
    test, labels = load_scores(run / 'test_scores.csv', True)
    if int(labels.sum()) != evaluation['n_positive'] or len(test) != evaluation['n_nodes']:
        raise ValueError(f'{run}: score files disagree with evaluation.json')
    write_npy_gz(dest / 'scores/val_score.npy.gz', val)
    write_npy_gz(dest / 'scores/test_score.npy.gz', test)
    write_npy_gz(dest / 'scores/test_label.npy.gz', labels)
    checkpoint = None
    if models_dir:
        checkpoint = Path(models_dir) / run_id / 'best.pt'
        checkpoint.parent.mkdir(parents=True, exist_ok=False)
        shutil.copyfile(run / 'best.pt', checkpoint)
        if sha256(checkpoint) != meta['checkpoint_sha256']:
            raise ValueError('checkpoint copy corrupted')
    commit = (job_root / 'repo_commit.txt').read_text().strip() if (job_root / 'repo_commit.txt').exists() else None
    dirty = (job_root / 'repo_status.txt').read_text().strip() if (job_root / 'repo_status.txt').exists() else None
    files = sorted(p for p in dest.rglob('*') if p.is_file() and p.name != 'run.json')
    info = dict(run_id=run_id, model=model, seed=config['seed'], slurm_job_id=meta.get('slurm_job_id'),
                original_job_root=str(job_root.resolve()), repo_commit=commit, repo_dirty_lines=dirty,
                dataset_manifest_sha256=meta['dataset_manifest_sha256'], config_sha256=sha256(run / 'config.json'),
                checkpoint_sha256=meta['checkpoint_sha256'],
                checkpoint_path=str(Path('models') / run_id / 'best.pt') if checkpoint else None,
                scores=dict(format='gzip(.npy), float32 descending (stable, ties in node-UUID order); labels uint8 aligned',
                            n_val=int(len(val)), n_test=int(len(test)), n_test_positive=int(labels.sum()),
                            source_sha256={'val_scores.csv': external[f'{model}/val_scores.csv'],
                                           'test_scores.csv': external[f'{model}/test_scores.csv']}),
                files_sha256={str(p.relative_to(dest)): sha256(p) for p in files})
    (dest / 'run.json').write_text(json.dumps(info, indent=2, sort_keys=True) + '\n')
    print(f'archived {run_id}: {dest} ({len(files)} files)')
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--job-root', required=True)
    parser.add_argument('--model', required=True, choices=['mlp', 'graphsage'])
    parser.add_argument('--archive', required=True, help='archive root; writes runs/<run_id>/')
    parser.add_argument('--models', help='also copy best.pt to MODELS/<run_id>/best.pt')
    parser.add_argument('--run-id')
    args = parser.parse_args()
    collect(args.job_root, args.model, args.archive, args.models, args.run_id)


if __name__ == '__main__':
    main()
