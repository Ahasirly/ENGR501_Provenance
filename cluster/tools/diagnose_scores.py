"""Post-hoc diagnostics for an evaluated run. Analysis only: changes no run artifact.

Re-scores val/test with the run's best.pt, using the same code path as evaluation, and
records for every node which incident event produced its max score: operation, role
(src/dst), window and partner node type. It also writes per-split operation-class counts
and checks that the recomputed node scores equal the saved `{val,test}_scores.csv`.
Labels are used only to tag rows in the outputs; nothing here feeds back into training,
checkpoint or threshold selection.

Usage (Slurm; needs torch): PYTHONPATH=src python cluster/tools/diagnose_scores.py --data EXPORT --run RUN/MODEL --out DIR
"""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import torch
from torch.nn.functional import cross_entropy

from engr501.data import Dataset, OPERATIONS, read_csv
from engr501.experiment import load_config, make_model, setup
from engr501.models import tensors


def scan(model, dataset, split, batch_size):
    best = {}  # uuid -> (score, op, role, window, partner_type, node_type)
    ops = Counter()
    events = 0
    with torch.no_grad():
        for window in dataset.iter_split(split):
            x, adjacency, edges = tensors(window, with_graph=model.architecture == 'graphsage')
            h = model.embed(x, adjacency)
            types = [n['node_type'] for n in window.nodes]
            for start in range(0, len(edges), batch_size):
                batch = edges[start:start + batch_size]
                src = cross_entropy(model.predict(h[batch[:, 0]]), batch[:, 2], reduction='none').tolist()
                dst = cross_entropy(model.predict(h[batch[:, 1]]), batch[:, 2], reduction='none').tolist()
                for (s, d, op, count), ls, ld in zip(batch.tolist(), src, dst):
                    ops[OPERATIONS[op]] += count
                    events += count
                    for node, partner, loss, role in ((s, d, ls, 'src'), (d, s, ld, 'dst')):
                        uuid = window.uuids[node]
                        if uuid not in best or loss > best[uuid][0]:
                            best[uuid] = (loss, OPERATIONS[op], role, window.window_id, types[partner], types[node])
    return best, ops, events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', required=True)
    parser.add_argument('--run', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--top', type=int, default=1000)
    args = parser.parse_args()
    run, out = Path(args.run), Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    config = load_config(run / 'config.json')
    setup(config)
    meta = json.loads((run / 'metadata.json').read_text())
    dataset = Dataset(args.data)
    if dataset.manifest_hash != meta['dataset_manifest_sha256']:
        raise ValueError('export differs from the run')
    model = make_model(meta['architecture'], config)
    model.load_state_dict(torch.load(run / 'best.pt', map_location='cpu', weights_only=True)['model'])
    model.eval()
    threshold = json.loads((run / 'threshold.json').read_text())['value']
    positives = {r['node_uuid'] for r in read_csv(dataset.root / 'labels.csv')}
    report = dict(run=str(run), threshold=threshold, splits={})
    for split in ('train', 'val', 'test'):
        best, ops, events = scan(model, dataset, split, config['edge_batch_size'])
        info = dict(nodes=len(best), events=events, operation_events={k: ops[k] for k in OPERATIONS})
        saved_path = run / f'{split}_scores.csv'
        if saved_path.exists():
            saved = {r['node_uuid']: float(r['score']) for r in read_csv(saved_path)}
            diff = max(abs(saved[u] - best[u][0]) for u in saved)
            info['max_abs_diff_vs_saved_scores'] = diff
            info['same_node_set_as_saved'] = set(saved) == set(best)
        ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
        top = ranked[:args.top]
        info[f'top{args.top}_by_max_operation'] = Counter(v[1] for _, v in top).most_common()
        info[f'top{args.top}_by_node_type'] = Counter(v[5] for _, v in top).most_common()
        info[f'top{args.top}_by_role_partner'] = Counter(f'{v[2]}<-{v[4]}' for _, v in top).most_common(12)
        info['all_nodes_by_max_operation'] = Counter(v[1] for v in best.values()).most_common()
        info['nodes_above_threshold'] = sum(v[0] > threshold for v in best.values())
        if split == 'test':
            pos = [(u, v) for u, v in best.items() if u in positives]
            info['positives_by_max_operation'] = Counter(v[1] for _, v in pos).most_common()
            info['positives_by_node_type'] = Counter(v[5] for _, v in pos).most_common()
            info['positives_by_role_partner'] = Counter(f'{v[2]}<-{v[4]}' for _, v in pos).most_common()
            # Rank-conditional view: among nodes scoring above each positive quantile, what dominates?
        report['splits'][split] = info
        if split in ('val', 'test'):
            rank = {u: i + 1 for i, (u, _) in enumerate(ranked)}
            rows = top + ([(u, best[u]) for u in positives if u in best and rank[u] > args.top] if split == 'test' else [])
            with (out / f'{split}_top_and_positive_nodes.csv').open('w', newline='') as handle:
                w = csv.writer(handle)
                w.writerow(['rank', 'node_uuid', 'score', 'max_operation', 'role', 'window_id', 'partner_type',
                            'node_type', 'is_positive', 'path', 'cmd', 'dst_addr', 'dst_port'])
                for u, v in rows:
                    n = dataset.nodes[u]
                    w.writerow([rank[u], u, f'{v[0]:.6f}', v[1], v[2], v[3], v[4], v[5],
                                int(u in positives) if split == 'test' else '', n.get('path', ''), n.get('cmd', ''),
                                n.get('dst_addr', ''), n.get('dst_port', '')])
    (out / 'diagnostics.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({s: {k: v for k, v in i.items() if not k.startswith('all_') and k != 'operation_events'}
                      for s, i in report['splits'].items()}, indent=1))


if __name__ == '__main__':
    main()
