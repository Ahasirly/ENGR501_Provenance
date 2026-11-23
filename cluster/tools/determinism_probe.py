"""Diagnostic: is training bit-reproducible across processes, thread counts and MKL modes?

Trains one model (seed and settings from configs/core.json) on the first N non-empty training
windows through the same `pass_split` code path as the real experiment, then records
per-window losses and a SHA-256 of the final weights. `--compare DIR` groups the JSON files of
cluster/probe.sbatch by setting and reports which ones are identical. Diagnostic only: it does
not touch any run directory, test window or label.
Usage: determinism_probe.py --data EXPORT [--model graphsage] [--windows 6] [--threads 8] --out F.json
       determinism_probe.py --compare DIR
"""
import argparse
import hashlib
import json
import os
from pathlib import Path


def probe(args):
    from engr501.data import Dataset
    from engr501.experiment import load_config, make_model, pass_split, setup
    config = load_config(Path(__file__).resolve().parents[2] / 'configs' / 'core.json')
    config['threads'] = args.threads
    torch = setup(config)
    dataset = Dataset(args.data)
    kept, n = [], 0
    for record in dataset.windows:  # keep the first N windows that have events (train only)
        if record['split'] == 'train' and n < args.windows:
            if dataset.manifest['event_counts'].get(f"events/{record['window_id']}.csv", 1):
                kept.append(record)
                n += 1
    dataset.windows = kept
    model = make_model(args.model, config)
    optimizer = torch.optim.Adam(model.parameters(), lr=config['learning_rate'], weight_decay=config['weight_decay'])
    stats, _ = pass_split(model, dataset, 'train', config, optimizer=optimizer)
    digest = hashlib.sha256()
    for name, tensor in sorted(model.state_dict().items()):
        digest.update(name.encode() + tensor.detach().contiguous().numpy().tobytes())
    result = dict(model=args.model, threads=args.threads, mkl_cbwr=os.environ.get('MKL_CBWR'),
                  torch=torch.__version__, windows=[w['window_id'] for w in stats['window_log']],
                  window_losses=[w['loss'] for w in stats['window_log']], updates=stats['updates'],
                  weights_sha256=digest.hexdigest(), parallel_info=torch.__config__.parallel_info())
    Path(args.out).write_text(json.dumps(result, indent=1) + '\n')
    print(args.out, result['weights_sha256'][:16], result['window_losses'][-1])


def compare(folder):
    runs = {p.stem: json.loads(p.read_text()) for p in sorted(Path(folder).glob('*.json'))}
    groups = {}
    for name, r in runs.items():
        groups.setdefault(name.rsplit('_', 1)[0], []).append((name, r))
    lines = []
    for group, members in sorted(groups.items()):
        hashes = {r['weights_sha256'] for _, r in members}
        lines.append(f"{group}: {len(members)} processes, {'IDENTICAL' if len(hashes) == 1 else 'DIFFERENT'} weights")
        ref = members[0][1]['window_losses']
        for name, r in members[1:]:
            diff = [i for i, (a, b) in enumerate(zip(ref, r['window_losses'])) if a != b]
            if diff:
                i = diff[0]
                lines.append(f"  {name}: first differing window index {i}: {ref[i]!r} vs {r['window_losses'][i]!r}")
    for model in sorted({r['model'] for r in runs.values()}):
        hashes = {g: members[0][1]['weights_sha256'] for g, members in groups.items() if members[0][1]['model'] == model}
        lines.append(f"{model}: distinct weight hashes across settings = {len(set(hashes.values()))} ({', '.join(sorted(hashes))})")
    print('\n'.join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data')
    parser.add_argument('--model', default=os.environ.get('PROBE_MODEL', 'graphsage'), choices=['mlp', 'graphsage'])
    parser.add_argument('--windows', type=int, default=6)
    parser.add_argument('--threads', type=int, default=8)
    parser.add_argument('--out')
    parser.add_argument('--compare')
    args = parser.parse_args()
    if args.compare:
        compare(args.compare)
    elif args.data and args.out:
        probe(args)
    else:
        parser.error('need --data and --out, or --compare')


if __name__ == '__main__':
    main()
