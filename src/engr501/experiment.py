"""One training/scoring/evaluation path for both architectures. CPU Slurm first."""
import argparse
import csv
import json
import math
import os
import random
import resource
import sys
import time
from pathlib import Path

from .data import Dataset, OPERATIONS, read_csv, sha256
from .features import INPUT_DIM, BLOCKS
from .metrics import binary_metrics, threshold_from_benign


def save_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n')


def source_hashes():
    root = Path(__file__).resolve().parents[2]
    return {str(p.relative_to(root)): sha256(p) for folder in ('src', 'scripts')
            for p in sorted((root / folder).rglob('*.py'))}


def setup(config):
    import torch
    random.seed(config['seed'])
    torch.manual_seed(config['seed'])
    torch.set_num_threads(config.get('threads', 2))
    torch.use_deterministic_algorithms(True)
    if config.get('device', 'cpu') != 'cpu':
        raise ValueError('v1 uses deterministic CPU training; request CPU Slurm nodes')
    return torch


def load_config(path):
    config = json.loads(Path(path).read_text())
    required = {'seed', 'epochs', 'hidden_dim', 'learning_rate', 'weight_decay', 'edge_batch_size',
                'threshold_method', 'device', 'threads'}
    if set(config) != required:
        raise ValueError(f'expected config fields: {sorted(required)}')
    if min(config[k] for k in ('epochs', 'hidden_dim', 'edge_batch_size', 'threads')) < 1:
        raise ValueError('invalid positive integer config')
    if config['threshold_method'] not in THRESHOLD_METHODS:
        raise ValueError(f'threshold_method must be one of {sorted(THRESHOLD_METHODS)}')
    if config['learning_rate'] <= 0 or config['weight_decay'] < 0:
        raise ValueError('invalid optimizer config')
    return config


# PIDSMaker `max_val_loss` with alpha=1.0: the largest benign-validation loss. Each node's
# score is the max of its incident losses, so this equals the largest validation node score.
THRESHOLD_METHODS = {'max_val_loss': 1.0}


def make_model(architecture, config):
    from .models import EventModel
    return EventModel(architecture, INPUT_DIM, config['hidden_dim'], len(OPERATIONS))


def pass_split(model, dataset, split, config, optimizer=None, collect_scores=False, progress=None):
    import torch
    from torch.nn.functional import cross_entropy
    from .models import tensors
    training = optimizer is not None
    if training and collect_scores:
        raise ValueError('scores are collected only in inference passes')
    model.train(training)
    total_loss, total_events, total_groups, n_windows, n_updates = 0.0, 0, 0, 0, 0
    scores = {}
    window_log = []
    batch_size = config['edge_batch_size']
    for window in dataset.iter_split(split):
        x, adjacency, edges = tensors(window, with_graph=model.architecture == 'graphsage')
        event_count = window.event_count
        window_loss = 0.0
        node_scores = torch.full((len(x),), -torch.inf) if collect_scores else None
        with torch.set_grad_enabled(training):
            h = None if training else model.embed(x, adjacency)
            # Contiguous, temporally ordered batches of `edge_batch_size` groups. Training makes
            # one Adam update per batch (PIDSMaker intra-graph edge batching); embeddings are
            # recomputed over the WHOLE window for each batch, so GraphSAGE still aggregates the
            # full in-window neighborhood. Inference embeds once and only chunks decoding.
            for start in range(0, len(edges), batch_size):
                batch = edges[start:start + batch_size]
                if training:
                    optimizer.zero_grad(set_to_none=True)
                    h = model.embed(x, adjacency)
                # Each node predicts its incident operation, using ONLY its embedding.
                # Even the MLP head never sees the partner's attributes or connectivity.
                source_losses = cross_entropy(model.predict(h[batch[:, 0]]), batch[:, 2], reduction='none')
                destination_losses = cross_entropy(model.predict(h[batch[:, 1]]), batch[:, 2], reduction='none')
                weighted_loss = ((source_losses + destination_losses) * 0.5 * batch[:, 3].float()).sum()
                if not torch.isfinite(weighted_loss):
                    raise RuntimeError(f'non-finite loss in {split}/{window.window_id}')
                window_loss += weighted_loss.detach().item()
                if training:
                    # Event-weighted mean within the batch.
                    (weighted_loss / batch[:, 3].sum()).backward()
                    optimizer.step()
                    n_updates += 1
                if collect_scores:
                    node_scores.scatter_reduce_(0, batch[:, 0], source_losses.detach(), reduce='amax', include_self=True)
                    node_scores.scatter_reduce_(0, batch[:, 1], destination_losses.detach(), reduce='amax', include_self=True)
        if collect_scores:
            for uuid, score in zip(window.uuids, node_scores.tolist()):
                if not math.isfinite(score):
                    raise RuntimeError('unscored node')
                scores[uuid] = max(scores.get(uuid, -math.inf), score)
        total_loss += window_loss
        total_events += event_count
        total_groups += len(edges)
        n_windows += 1
        window_log.append(dict(window_id=window.window_id, events=event_count,
                               groups=len(edges), nodes=len(window.nodes), loss=window_loss / event_count))
        if progress and n_windows % 50 == 0:
            print(f'{progress} {split} windows={n_windows} updates={n_updates} '
                  f'running_loss={total_loss / total_events:.6f} t={time.monotonic():.0f}', flush=True)
    if not n_windows:
        raise ValueError(f'no {split} windows in dataset')
    # Training loss is the running loss of each batch just before its own update.
    return dict(loss=total_loss / total_events, events=total_events, groups=total_groups,
                windows=n_windows, updates=n_updates, window_log=window_log), scores


def _save_atomic(torch, value, path):
    tmp = path.with_suffix('.tmp')
    torch.save(value, tmp)
    os.replace(tmp, path)


def train(args):
    # Full-size training belongs on a Slurm compute node. The CPU quick-start demo opts in
    # explicitly with ENGR501_ALLOW_LOCAL=1; the training computation is the same either way.
    if not os.environ.get('SLURM_JOB_ID') and os.environ.get('ENGR501_ALLOW_LOCAL') != '1':
        raise RuntimeError('Training must run on a Slurm compute node (slurm/train.sbatch), '
                           'or set ENGR501_ALLOW_LOCAL=1 for the small local demo')
    config = load_config(args.config)
    torch = setup(config)
    out = Path(args.out).resolve()
    dataset = Dataset(args.data)
    model = make_model(args.model, config)
    optimizer = torch.optim.Adam(model.parameters(), lr=config['learning_rate'], weight_decay=config['weight_decay'])
    if not args.resume:
        out.mkdir(parents=True, exist_ok=False)  # Never overwrite a run or test results.
        save_json(out / 'config.json', config)
        metadata = dict(architecture=args.model, dataset=str(dataset.root), dataset_manifest_sha256=dataset.manifest_hash,
                        source_sha256=source_hashes(), torch_version=torch.__version__, python=sys.version,
                        parameter_count=sum(p.numel() for p in model.parameters()), operations=OPERATIONS,
                        feature_blocks=BLOCKS, input_dim=INPUT_DIM, slurm_job_id=os.environ.get('SLURM_JOB_ID'),
                        command=sys.argv, objective='node_incident_operation_cross_entropy',
                        score='max_incident_node_operation_cross_entropy_across_split',
                        graph='binary_undirected_within_window_no_operation_inputs', segments=[])
        save_json(out / 'metadata.json', metadata)
        best, first_epoch, previous_seconds, records = math.inf, 1, 0.0, []
    else:
        # Continue an interrupted run from its last COMPLETED epoch. Training draws no random
        # numbers after initialization (no dropout or shuffling), so the continuation is the
        # same computation as an uninterrupted run.
        metadata = json.loads((out / 'metadata.json').read_text())
        if (json.loads((out / 'config.json').read_text()) != config or metadata['architecture'] != args.model
                or metadata['dataset_manifest_sha256'] != dataset.manifest_hash
                or metadata['source_sha256'] != source_hashes()):
            raise ValueError('resume requires identical config, model, export and source')
        if (out / 'evaluation.started').exists():
            raise ValueError('run already evaluated; refusing to resume training')
        last = torch.load(out / 'last.pt', map_location='cpu', weights_only=True)
        model.load_state_dict(last['model'])
        optimizer.load_state_dict(last['optimizer'])
        best, first_epoch, previous_seconds = last['best_val_loss'], last['epoch'] + 1, last['elapsed_seconds']
        # Drop any history line written after the last saved epoch.
        records = (out / 'history.jsonl').read_text().splitlines()[:last['epoch']]
        if len(records) != last['epoch']:
            raise ValueError('history shorter than last checkpoint')
    started = time.monotonic() - previous_seconds
    segment = dict(slurm_job_id=os.environ.get('SLURM_JOB_ID'), first_epoch=first_epoch)
    with (out / 'history.jsonl').open('w', buffering=1) as history:
        for line in records:
            history.write(line + '\n')
        for epoch in range(first_epoch, config['epochs'] + 1):
            train_stats, _ = pass_split(model, dataset, 'train', config, optimizer=optimizer,
                                        progress=f'{args.model} epoch={epoch}')
            val_stats, _ = pass_split(model, dataset, 'val', config)
            record = dict(epoch=epoch, train=train_stats, val=val_stats,
                          elapsed_seconds=time.monotonic() - started)
            history.write(json.dumps(record, allow_nan=False) + '\n')
            print(f"{args.model} epoch={epoch} updates={train_stats['updates']} "
                  f"train={train_stats['loss']:.6f} val={val_stats['loss']:.6f} "
                  f"elapsed={record['elapsed_seconds']:.0f}s", flush=True)
            if val_stats['loss'] < best:
                best = val_stats['loss']
                _save_atomic(torch, dict(model=model.state_dict(), optimizer=optimizer.state_dict(), epoch=epoch,
                                         val_loss=best, config=config, architecture=args.model,
                                         manifest_hash=dataset.manifest_hash), out / 'best.pt')
            _save_atomic(torch, dict(model=model.state_dict(), optimizer=optimizer.state_dict(), epoch=epoch,
                                     best_val_loss=best, elapsed_seconds=record['elapsed_seconds']), out / 'last.pt')
    segment.update(last_epoch=config['epochs'], peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    metadata.setdefault('segments', []).append(segment)
    metadata.update(training_wall_seconds=time.monotonic() - started,
                    peak_rss_kib=max(s['peak_rss_kib'] for s in metadata['segments']), best_val_loss=best,
                    checkpoint_sha256=sha256(out / 'best.pt'))
    save_json(out / 'metadata.json', metadata)


def evaluate(args):
    # Refuse accidental repeated test scoring in this run directory.
    out = Path(args.run).resolve()
    lock = out / 'evaluation.started'
    with lock.open('x') as handle:
        handle.write('Test evaluation started; remove only after diagnosing a failed run.\n')
    config = load_config(out / 'config.json')
    torch = setup(config)
    metadata = json.loads((out / 'metadata.json').read_text())
    dataset = Dataset(args.data)
    if dataset.manifest_hash != metadata['dataset_manifest_sha256']:
        raise ValueError('evaluation export differs from training export')
    if source_hashes() != metadata['source_sha256']:
        raise ValueError('source files changed since training')
    if sha256(out / 'best.pt') != metadata['checkpoint_sha256']:
        raise ValueError('checkpoint changed since training')
    checkpoint = torch.load(out / 'best.pt', map_location='cpu', weights_only=True)
    if (checkpoint['manifest_hash'] != dataset.manifest_hash or checkpoint['config'] != config
            or checkpoint['architecture'] != metadata['architecture']):
        raise ValueError('checkpoint configuration/data mismatch')
    model = make_model(metadata['architecture'], config)
    model.load_state_dict(checkpoint['model'])
    val_stats, val_scores = pass_split(model, dataset, 'val', config, collect_scores=True)
    alpha = THRESHOLD_METHODS[config['threshold_method']]
    threshold = alpha * threshold_from_benign(list(val_scores.values()), quantile=1.0)
    # Persist threshold BEFORE scoring test. No ground-truth calibration.
    save_json(out / 'threshold.json', dict(value=threshold, method=config['threshold_method'], alpha=alpha,
        reference='PIDSMaker evaluation.node_evaluation.threshold_method=max_val_loss',
        comparison='strict_greater_than', calibration='max_node_score_over_benign_val_windows',
        val_nodes=len(val_scores), val_alert_rate=sum(s > threshold for s in val_scores.values()) / len(val_scores)))
    test_stats, test_scores = pass_split(model, dataset, 'test', config, collect_scores=True)
    # Only evaluation touches the GT file.
    dataset._verify('labels.csv')
    ground_truth = read_csv(dataset.root / 'labels.csv')
    if any(r['label_source'] != 'orthrus' or r['label'] != 'malicious' for r in ground_truth):
        raise ValueError('expected malicious-only Orthrus labels')
    positives = {r['node_uuid'] for r in ground_truth}
    ordered = sorted(test_scores)
    metrics = binary_metrics([int(u in positives) for u in ordered], [test_scores[u] for u in ordered], threshold)
    metrics.update(threshold=threshold, best_epoch=checkpoint['epoch'], test=test_stats, val=val_stats,
                   export_kind=dataset.manifest.get('purpose'), gt_in_export_nodes=len(positives & set(dataset.nodes)),
                   gt_in_evaluated_test=len(positives & set(test_scores)),
                   gt_total=len(positives), dataset_manifest_sha256=dataset.manifest_hash)
    save_json(out / 'evaluation.json', metrics)
    for split, scores in [('val', val_scores), ('test', test_scores)]:
        with (out / f'{split}_scores.csv').open('w', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(['node_uuid', 'score', 'is_alert', 'label'])
            for uuid in sorted(scores):
                writer.writerow([uuid, scores[uuid], int(scores[uuid] > threshold),
                                 int(uuid in positives) if split == 'test' else ''])
    print(json.dumps({k: metrics[k] for k in ('precision', 'recall', 'f1', 'pr_auc', 'n_nodes', 'n_positive')}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    training = sub.add_parser('train')
    training.add_argument('--data', required=True)
    training.add_argument('--config', required=True)
    training.add_argument('--model', choices=['mlp', 'graphsage'], required=True)
    training.add_argument('--out', required=True)
    training.add_argument('--resume', action='store_true', help='continue OUT from its last.pt')
    evaluation = sub.add_parser('evaluate')
    evaluation.add_argument('--data', required=True)
    evaluation.add_argument('--run', required=True)
    args = parser.parse_args()
    {'train': train, 'evaluate': evaluate}[args.command](args)


if __name__ == '__main__':
    main()
