"""Summarize completed MLP/GraphSAGE runs: tables, loss curves, PR curves, score checks.

Stdlib only (no matplotlib in the coursework env); plots are plain SVG. Reads the files
written by `engr501.experiment` and never re-scores anything. Usage:
  python3 cluster/tools/analyze_runs.py --run mlp=RUN_DIR/mlp --run graphsage=RUN_DIR/graphsage --out DIR
A run without evaluation.json (training-only pilot) gets loss curves and validation scores only.
"""
import argparse
import csv
import json
import math
from pathlib import Path

COLORS = {'mlp': '#1f77b4', 'graphsage': '#d62728'}


def load(run):
    run = Path(run)
    history = [json.loads(line) for line in (run / 'history.jsonl').read_text().splitlines() if line]
    data = dict(dir=str(run), config=json.loads((run / 'config.json').read_text()),
                metadata=json.loads((run / 'metadata.json').read_text()), history=history)
    for name in ('threshold', 'evaluation'):
        path = run / f'{name}.json'
        data[name] = json.loads(path.read_text()) if path.exists() else None
    for split in ('val', 'test'):
        path = run / f'{split}_scores.csv'
        if path.exists():
            with path.open(newline='') as handle:
                data[f'{split}_scores'] = [(float(r['score']), int(r['label']) if r['label'] != '' else None)
                                           for r in csv.DictReader(handle)]
        else:
            data[f'{split}_scores'] = None
    return data


def quantiles(values, qs=(0, .01, .25, .5, .75, .99, 1)):
    v = sorted(values)
    return {f'q{int(q * 100):02d}': v[min(len(v) - 1, max(0, math.ceil(q * len(v)) - 1))] for q in qs}


def pr_curve(scored):
    """Tie-grouped precision/recall points, descending score (matches metrics.binary_metrics)."""
    positives = sum(y for _, y in scored)
    groups = {}
    for s, y in scored:
        g = groups.setdefault(s, [0, 0])
        g[0 if y else 1] += 1
    points, tp, seen = [], 0, 0
    for s in sorted(groups, reverse=True):
        tp += groups[s][0]
        seen += sum(groups[s])
        points.append((tp / positives if positives else 0.0, tp / seen))
    return points


def svg_lines(series, title, xlabel, ylabel, path, xlim=None, ylim=None, log_y=False, steps=False):
    """series: list of (label, color, [(x, y)], dashed)."""
    W, H, L, R, T, B = 640, 400, 70, 160, 40, 50
    xs = [x for _, _, pts, _ in series for x, _ in pts]
    ys = [y for _, _, pts, _ in series for _, y in pts if not log_y or y > 0]
    if not xs or not ys:
        return
    x0, x1 = xlim or (min(xs), max(xs))
    y0, y1 = ylim or (min(ys), max(ys))
    if log_y:
        y0, y1 = math.log10(max(min(ys), 1e-12)), math.log10(max(ys))
    if x1 == x0:
        x1 = x0 + 1
    if y1 == y0:
        y1 = y0 + 1e-6
    fx = lambda x: L + (x - x0) / (x1 - x0) * (W - L - R)
    fy = lambda y: T + (1 - ((math.log10(y) if log_y else y) - y0) / (y1 - y0)) * (H - T - B)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
           f'<rect width="{W}" height="{H}" fill="white"/>',
           f'<text x="{W / 2 - R / 2}" y="22" text-anchor="middle" font-size="14">{title}</text>',
           f'<line x1="{L}" y1="{H - B}" x2="{W - R}" y2="{H - B}" stroke="black"/>',
           f'<line x1="{L}" y1="{T}" x2="{L}" y2="{H - B}" stroke="black"/>',
           f'<text x="{(L + W - R) / 2}" y="{H - 12}" text-anchor="middle">{xlabel}</text>',
           f'<text x="16" y="{(T + H - B) / 2}" transform="rotate(-90 16 {(T + H - B) / 2})" text-anchor="middle">{ylabel}</text>']
    for i in range(6):
        xv, yv = x0 + (x1 - x0) * i / 5, y0 + (y1 - y0) * i / 5
        ylab = f'{10 ** yv:.3g}' if log_y else f'{yv:.4g}'
        out += [f'<text x="{fx(xv)}" y="{H - B + 16}" text-anchor="middle">{xv:.4g}</text>',
                f'<line x1="{L}" y1="{T + (1 - i / 5) * (H - T - B)}" x2="{W - R}" y2="{T + (1 - i / 5) * (H - T - B)}" stroke="#ddd"/>',
                f'<text x="{L - 6}" y="{T + (1 - i / 5) * (H - T - B) + 4}" text-anchor="end">{ylab}</text>']
    for k, (label, color, pts, dashed) in enumerate(series):
        pts = [(x, y) for x, y in pts if not log_y or y > 0]
        if steps:
            stepped = []
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                stepped += [(xa, ya), (xb, ya)]
            pts = stepped + pts[-1:]
        d = ' '.join(f'{fx(x):.1f},{fy(y):.1f}' for x, y in pts)
        dash = ' stroke-dasharray="6,4"' if dashed else ''
        out.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="2"{dash}/>')
        if len(pts) <= 30 and not steps:
            out += [f'<circle cx="{fx(x):.1f}" cy="{fy(y):.1f}" r="3" fill="{color}"/>' for x, y in pts]
        ly = T + 10 + 18 * k
        out += [f'<line x1="{W - R + 10}" y1="{ly}" x2="{W - R + 34}" y2="{ly}" stroke="{color}" stroke-width="2"{dash}/>',
                f'<text x="{W - R + 40}" y="{ly + 4}">{label}</text>']
    out.append('</svg>')
    Path(path).write_text('\n'.join(out) + '\n')


def histogram(values, edges):
    counts = [0] * (len(edges) - 1)
    for v in values:
        i = min(len(counts) - 1, max(0, int((v - edges[0]) / (edges[-1] - edges[0]) * len(counts))))
        counts[i] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='append', required=True, help='name=run_dir')
    parser.add_argument('--out', required=True)
    parser.add_argument('--title', default='')
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    runs = {}
    for item in args.run:
        name, path = item.split('=', 1)
        runs[name] = load(path)
    summary = {}
    for name, r in runs.items():
        h = r['history']
        m = r['metadata']
        s = dict(run_dir=r['dir'], seed=r['config']['seed'], epochs_completed=len(h), config=r['config'],
                 parameter_count=m.get('parameter_count'), training_wall_seconds=m.get('training_wall_seconds'),
                 peak_rss_mib=m['peak_rss_kib'] / 1024 if m.get('peak_rss_kib') else None,
                 best_val_loss=m.get('best_val_loss'), checkpoint_sha256=m.get('checkpoint_sha256'),
                 updates_per_epoch=[e['train'].get('updates') for e in h],
                 total_updates=sum(e['train'].get('updates') or 0 for e in h),
                 train_loss=[e['train']['loss'] for e in h], val_loss=[e['val']['loss'] for e in h],
                 epoch_seconds=[b['elapsed_seconds'] - a for a, b in zip([0] + [e['elapsed_seconds'] for e in h], h)],
                 train_split=dict(windows=h[0]['train']['windows'], events=h[0]['train']['events'], groups=h[0]['train']['groups']),
                 val_split=dict(windows=h[0]['val']['windows'], events=h[0]['val']['events'], groups=h[0]['val']['groups']))
        best_epoch = min(range(len(h)), key=lambda i: h[i]['val']['loss']) + 1
        s['best_epoch_by_val_loss'] = best_epoch
        if r['threshold']:
            s['threshold'] = r['threshold']
        if r['val_scores']:
            vals = [v for v, _ in r['val_scores']]
            s['val_score_quantiles'] = quantiles(vals)
            s['val_nodes'] = len(vals)
        e = r['evaluation']
        if e:
            s['metrics'] = {k: e[k] for k in ('precision', 'recall', 'f1', 'pr_auc', 'apparent_false_positive_rate',
                                              'tp', 'fp', 'fn', 'tn', 'n_nodes', 'n_positive', 'n_negative')}
            s['alerts'] = e['tp'] + e['fp']
            s['test_split'] = {k: e['test'][k] for k in ('windows', 'events', 'groups')}
            scored = r['test_scores']
            pos = [v for v, y in scored if y == 1]
            neg = [v for v, y in scored if y == 0]
            s['test_score_quantiles'] = dict(positive=quantiles(pos) if pos else None, negative=quantiles(neg))
            s['distinct_test_scores'] = len({v for v, _ in scored})
            top = max(v for v, _ in scored)
            s['nodes_at_max_test_score'] = sum(v == top for v, _ in scored)
            s['positive_base_rate'] = len(pos) / len(scored)
            # Rank of positives (1 = highest score); ties take the best rank of their group.
            order = sorted(scored, key=lambda t: -t[0])
            ranks, first_rank = [], {}
            for i, (v, y) in enumerate(order, 1):
                first_rank.setdefault(v, i)
                if y == 1:
                    ranks.append(first_rank[v])
            s['positive_rank_quantiles'] = quantiles(ranks) if ranks else None
            s['precision_at_k'] = {k: sum(y for _, y in order[:k]) / k for k in (10, 50, 100, 500, 1000) if k <= len(order)}
        summary[name] = s
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')

    # Plots.
    series = []
    for name, s in summary.items():
        c = COLORS.get(name, '#444')
        series.append((f'{name} train', c, list(enumerate(s['train_loss'], 1)), False))
        series.append((f'{name} val', c, list(enumerate(s['val_loss'], 1)), True))
    svg_lines(series, f'{args.title} loss per epoch', 'epoch', 'event-weighted cross-entropy', out / 'loss_curves.svg')
    for name, r in runs.items():
        win = [(i + 1, w['loss']) for i, w in enumerate(r['history'][-1]['train']['window_log'])]
        if win:
            svg_lines([(f'{name} last epoch', COLORS.get(name, '#444'), win, False)],
                      f'{args.title} {name}: train loss per window (last epoch)', 'train window (time order)',
                      'window loss', out / f'train_window_loss_{name}.svg')
    pr = [(f"{n} (AP {summary[n]['metrics']['pr_auc']:.3f})", COLORS.get(n, '#444'), pr_curve(r['test_scores']), False)
          for n, r in runs.items() if r['test_scores']]
    if pr:
        base = next(iter(summary.values()))['positive_base_rate']
        pr.append((f'base rate {base:.4f}', '#888', [(0, base), (1, base)], True))
        svg_lines(pr, f'{args.title} test precision-recall', 'recall', 'precision', out / 'pr_curves.svg',
                  xlim=(0, 1), ylim=(0, 1), steps=True)
    for name, r in runs.items():
        if not r['test_scores']:
            continue
        values = [v for v, _ in r['test_scores']] + [v for v, _ in r['val_scores']]
        lo, hi = min(values), max(values)
        edges = [lo + (hi - lo) * i / 60 for i in range(61)]
        mids = [(a + b) / 2 for a, b in zip(edges, edges[1:])]
        groups = [('val (benign)', '#2ca02c', [v for v, _ in r['val_scores']]),
                  ('test negative', '#1f77b4', [v for v, y in r['test_scores'] if y == 0]),
                  ('test positive', '#d62728', [v for v, y in r['test_scores'] if y == 1])]
        hs = []
        for label, color, vals in groups:
            counts = histogram(vals, edges)
            hs.append((label, color, [(x, c / len(vals)) for x, c in zip(mids, counts)], False))
        thr = r['threshold']['value']
        hs.append((f'threshold {thr:.3f}', '#000', [(thr, 1e-5), (thr, 1)], True))
        svg_lines(hs, f'{args.title} {name}: node score distribution', 'node score (max incident CE)',
                  'fraction of nodes (log)', out / f'score_hist_{name}.svg', log_y=True)

    # Markdown table.
    lines = [f'# {args.title} run summary', '', 'Generated by `cluster/tools/analyze_runs.py` from saved run outputs.', '',
             '| Model | Params | Epochs | Updates | Best epoch (val) | Final train loss | Best val loss | Train wall (s) | Peak RSS (MiB) |',
             '|---|---|---|---|---|---|---|---|---|']
    for n, s in summary.items():
        lines.append(f"| {n} | {s['parameter_count']:,} | {s['epochs_completed']} | {s['total_updates']:,} | "
                     f"{s['best_epoch_by_val_loss']} | {s['train_loss'][-1]:.4f} | {min(s['val_loss']):.4f} | "
                     f"{s['training_wall_seconds']:.0f} | {s['peak_rss_mib']:.0f} |" if s.get('training_wall_seconds') else
                     f"| {n} | {s['parameter_count']:,} | {s['epochs_completed']} | {s['total_updates']:,} | "
                     f"{s['best_epoch_by_val_loss']} | {s['train_loss'][-1]:.4f} | {min(s['val_loss']):.4f} | — | — |")
    if any('metrics' in s for s in summary.values()):
        lines += ['', '| Model | Threshold | Alerts | TP | FP | FN | Precision | Recall | F1 | PR-AUC | Apparent FPR |',
                  '|---|---|---|---|---|---|---|---|---|---|---|']
        for n, s in summary.items():
            if 'metrics' not in s:
                continue
            m = s['metrics']
            f = lambda v: '—' if v is None else f'{v:.4f}'
            lines.append(f"| {n} | {s['threshold']['value']:.4f} | {s['alerts']:,} | {m['tp']} | {m['fp']:,} | {m['fn']} | "
                         f"{f(m['precision'])} | {f(m['recall'])} | {f(m['f1'])} | {f(m['pr_auc'])} | {f(m['apparent_false_positive_rate'])} |")
        n0 = next(s for s in summary.values() if 'metrics' in s)
        lines += ['', f"Test population: {n0['metrics']['n_nodes']:,} nodes, {n0['metrics']['n_positive']} positives "
                      f"(base rate {n0['positive_base_rate']:.5f})."]
    (out / 'summary.md').write_text('\n'.join(lines) + '\n')
    print((out / 'summary.md').read_text())


if __name__ == '__main__':
    main()
