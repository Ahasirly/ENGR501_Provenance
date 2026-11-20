"""Validate an export (synthetic or THEIA_E3) and summarise its features and graphs.

Checks, in order (any failure exits 1):
  schema    manifest fields; exact CSV headers of nodes/windows/events/labels; every listed file
            hashed and present; no unlisted CSVs
  windows   aligned 15-minute windows inside the frozen calendar split (engr501.data.Dataset)
  events    timestamps inside their window, known operations, positive multiplicities, no
            dangling endpoints; grouped (src, dst, operation) totals equal the raw counts
  features  355-dimensional, finite, deterministic (encoded twice), one node-type bit set
  graphs    (with PyTorch) per-window feature matrix, binary undirected row-normalised adjacency
            without self loops, edge tensor [src, dst, operation, multiplicity]
  labels    schema, malicious-only Orthrus rows (read only here, never by training)
Usage: python scripts/validate_export.py --data DIR [--max-windows N] [--out report.json]
"""
import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from engr501.data import OPERATIONS, Dataset, read_csv, sha256  # noqa: E402
from engr501.features import INPUT_DIM, KINDS, encode  # noqa: E402

HEADERS = {'nodes.csv': ['node_uuid', 'node_type', 'path', 'cmd', 'src_addr', 'src_port', 'dst_addr', 'dst_port'],
           'windows.csv': ['window_id', 't_start', 't_end', 'split'],
           'labels.csv': ['node_uuid', 'label', 'label_source', 'attack_id']}
EVENT_HEADER = ['src_uuid', 'dst_uuid', 'event_type', 'timestamp', 'count']


def header(path):
    with Path(path).open(newline='') as handle:
        return next(csv.reader(handle))


def validate(root, max_windows=None):
    root = Path(root)
    report = dict(export=str(root.resolve()), checks={})
    dataset = Dataset(root)  # manifest, nodes/windows hashes, window alignment and split
    manifest = dataset.manifest
    report['manifest_sha256'] = dataset.manifest_hash
    report['purpose'] = manifest.get('purpose')
    report['synthetic'] = bool(manifest.get('synthetic'))
    for name, cols in HEADERS.items():
        if header(root / name) != cols:
            raise ValueError(f'{name}: header {header(root / name)} != {cols}')
    listed = set(manifest['sha256'])
    on_disk = {str(p.relative_to(root)) for p in root.rglob('*.csv') if 'raw' not in p.parts}
    if on_disk - listed or listed - on_disk:
        raise ValueError(f'unlisted or missing CSVs: {sorted(on_disk ^ listed)[:5]}')
    for rel in sorted(listed):
        if sha256(root / rel) != manifest['sha256'][rel]:
            raise ValueError(f'checksum mismatch: {rel}')
        if rel.startswith('events/') and header(root / rel) != EVENT_HEADER:
            raise ValueError(f'{rel}: unexpected header')
    report['checks']['schema_and_hashes'] = f'{len(listed)} files'
    report['checks']['windows'] = f'{len(dataset.windows)} windows, aligned, inside the calendar split'
    splits = {}
    feature_checks = 0
    graph = dict(checked_windows=0, max_row_sum_error=0.0, self_loops=0)
    try:
        import torch
        from engr501.models import tensors
    except ImportError:
        torch = None
    for split in ('train', 'val', 'test'):
        s = dict(windows=0, events=0, groups=0, nodes=set(), operations=Counter())
        for window in dataset.iter_split(split):  # checks timestamps, operations, counts, endpoints
            raw = sum(int(r['count']) for r in read_csv(root / f'events/{window.window_id}.csv'))
            if raw != window.event_count:
                raise ValueError(f'multiplicity lost in window {window.window_id}')
            s['windows'] += 1
            s['events'] += window.event_count
            s['groups'] += len(window.edges)
            s['nodes'].update(window.uuids)
            for _, _, op, count in window.edges:
                s['operations'][OPERATIONS[op]] += count
            if max_windows is None or graph['checked_windows'] < max_windows:
                for node in window.nodes:
                    v = encode(node)
                    if len(v) != INPUT_DIM or v != encode(node) or not all(math.isfinite(x) for x in v):
                        raise ValueError('feature vector not 355-dimensional, finite and deterministic')
                    if sum(v[:len(KINDS)]) != 1.0:
                        raise ValueError('node-type one-hot broken')
                    feature_checks += 1
                if torch is not None:
                    x, adjacency, edges = tensors(window, with_graph=True)
                    a = adjacency.coalesce()
                    i = a.indices()
                    graph['self_loops'] += int((i[0] == i[1]).sum())
                    rows = torch.zeros(len(x), dtype=torch.float64).index_add_(0, i[0], a.values().double())  # float64 sum
                    nonzero = rows[rows > 0]
                    if len(nonzero):
                        graph['max_row_sum_error'] = max(graph['max_row_sum_error'], float((nonzero - 1).abs().max()))
                    if tuple(x.shape) != (len(window.nodes), INPUT_DIM) or tuple(edges.shape) != (len(window.edges), 4):
                        raise ValueError('unexpected tensor shapes')
                graph['checked_windows'] += 1
        s['nodes'] = len(s['nodes'])
        s['operations'] = dict(s['operations'].most_common())
        splits[split] = s
    if graph['self_loops'] or graph['max_row_sum_error'] > 1e-6:
        raise ValueError(f'adjacency is not loop-free and row-normalised: {graph}')
    report['checks']['events'] = 'timestamps in window, known operations, multiplicities preserved, no dangling endpoints'
    report['checks']['features'] = f'{feature_checks} node encodings: {INPUT_DIM}-dim, finite, deterministic'
    report['checks']['graphs'] = (f"{graph['checked_windows']} windows: loop-free, row-normalised"
                                  if torch is not None else 'skipped (PyTorch not installed)')
    dataset._verify('labels.csv')
    labels = read_csv(root / 'labels.csv')
    if any(r['label'] != 'malicious' or r['label_source'] != 'orthrus' for r in labels):
        raise ValueError('labels.csv must contain malicious Orthrus rows only')
    report['checks']['labels'] = f'{len(labels)} malicious node labels (evaluation only)'
    report['splits'] = splits
    report['nodes_in_export'] = len(dataset.nodes)
    report['positives'] = len({r['node_uuid'] for r in labels})
    report['ok'] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', required=True)
    parser.add_argument('--max-windows', type=int, help='limit feature/graph checks to N windows (large exports)')
    parser.add_argument('--out')
    args = parser.parse_args()
    try:
        report = validate(args.data, args.max_windows)
    except (ValueError, KeyError, FileNotFoundError) as error:
        print(f'INVALID EXPORT: {error}', file=sys.stderr)
        sys.exit(1)
    text = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
