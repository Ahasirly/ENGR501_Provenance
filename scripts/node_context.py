"""Node-level context for the archived runs (needs the original score CSVs and the export).

The compact score archive drops node UUIDs, so statements about WHICH nodes set a threshold or
raised an alert need the original artifacts. This script reads, for each archived run, the
original val/test score CSVs (verified against run.json source hashes) and the export's
nodes.csv, and writes two small derived files used by reproduce_results.py and the report:
  threshold_nodes.json  top-3 benign validation nodes per run (the first one sets max_val_loss)
                        and every primary-protocol test alert with its label and attributes
  operation_mix.json    benign operation shares per split, from diagnostics job 14049488
Usage: node_context.py --archive results --export EXPORT_DIR --diagnostics-json \
           results/core_seed42/diagnostics/mlp/diagnostics.json --out results/diagnostics
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from engr501.data import OPERATIONS, sha256  # noqa: E402


def kind(node):
    if node['node_type'] == 'file' and node['path'] == '/dev/pts/0':
        return 'dev_pts0'
    if node['node_type'] == 'netflow' and node['dst_port'] == '80':
        return 'netflow_port80'
    return 'other'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--archive', required=True)
    parser.add_argument('--export', required=True)
    parser.add_argument('--diagnostics-json', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    export = Path(args.export)
    manifest_sha = sha256(export / 'manifest.json')
    attrs = {}
    with (export / 'nodes.csv').open(newline='') as handle:
        for row in csv.DictReader(handle):
            attrs[row['node_uuid']] = {k: row[k] for k in ('node_type', 'path', 'cmd', 'dst_addr', 'dst_port')}
    result = dict(export_manifest_sha256=manifest_sha, runs={})
    ranks = {}
    for info_path in sorted(Path(args.archive).glob('runs/*/run.json')):
        info = json.loads(info_path.read_text())
        if info['dataset_manifest_sha256'] != manifest_sha:
            raise ValueError(f'{info["run_id"]}: run used a different export')
        model_dir = Path(info['original_job_root']) / info['model']
        sources = {}
        for name in ('val_scores.csv', 'test_scores.csv'):
            digest = sha256(model_dir / name)
            if digest != info['scores']['source_sha256'][name]:
                raise ValueError(f'{model_dir / name} differs from the archived source hash')
            sources[name] = digest
        threshold = json.loads((info_path.parent / 'threshold.json').read_text())['value']
        with (model_dir / 'val_scores.csv').open(newline='') as handle:
            val = sorted(((float(r['score']), r['node_uuid']) for r in csv.DictReader(handle)), reverse=True)[:3]
        alerts, all_scores, positives = [], [], {}
        with (model_dir / 'test_scores.csv').open(newline='') as handle:
            for r in csv.DictReader(handle):
                score = float(r['score'])
                all_scores.append(score)
                if r['label'] == '1':
                    positives[r['node_uuid']] = score
                if score > threshold:
                    alerts.append(dict(node_uuid=r['node_uuid'], score=score, label=int(r['label']),
                                       **attrs[r['node_uuid']]))
        # Rank 1 = highest score; ties take the best rank (1 + number of strictly higher scores).
        desc = sorted(all_scores, reverse=True)
        import bisect
        neg = [-x for x in desc]
        ranks[info['run_id']] = {u: bisect.bisect_left(neg, -sc) + 1 for u, sc in positives.items()}
        alerts.sort(key=lambda a: -a['score'])
        top = [dict(node_uuid=u, score=s, kind=kind(attrs[u]), **attrs[u]) for s, u in val]
        if top[0]['score'] != threshold:
            raise ValueError(f'{info["run_id"]}: top validation score is not the threshold')
        result['runs'][info['run_id']] = dict(threshold=threshold, threshold_node=top[0], top_val_nodes=top,
                                              test_alerts=alerts, n_alerts=len(alerts),
                                              n_true_alerts=sum(a['label'] for a in alerts), source_sha256=sources)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'threshold_nodes.json').write_text(json.dumps(result, indent=1, sort_keys=True) + '\n')
    positive_nodes = sorted({u for r in ranks.values() for u in r})
    (out / 'positive_ranks.json').write_text(json.dumps(dict(
        definition='rank of each Orthrus positive among all evaluated test nodes; 1 = highest score; ties take the best rank',
        export_manifest_sha256=manifest_sha, ranks=ranks,
        nodes={u: attrs[u] for u in positive_nodes}), indent=1, sort_keys=True) + '\n')
    diag = json.loads(Path(args.diagnostics_json).read_text())
    share = {}
    for split, info in diag['splits'].items():
        total = sum(info['operation_events'].values())
        share[split] = {op: info['operation_events'][op] / total for op in OPERATIONS}
    (out / 'operation_mix.json').write_text(json.dumps(dict(
        source=args.diagnostics_json, source_sha256=sha256(args.diagnostics_json),
        note='event-weighted operation shares per split (identical for both models; from diagnostics job 14049488)',
        events={s: diag['splits'][s]['events'] for s in diag['splits']}, share=share), indent=1, sort_keys=True) + '\n')
    for rid, v in result['runs'].items():
        print(rid, v['threshold_node']['kind'], v['threshold_node']['path'] or v['threshold_node']['dst_addr'],
              'alerts', v['n_alerts'], 'TP', v['n_true_alerts'])


if __name__ == '__main__':
    main()
