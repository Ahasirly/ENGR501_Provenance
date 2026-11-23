"""Workflow C: regenerate every reported table, figure and number from archived run artifacts.

No training and no dataset access. Input is an archive written by engr501.archive.collect:
ARCHIVE/runs/<model>_s<seed>/{run.json, config/metadata/history/threshold/evaluation, scores/*.npy.gz}.
Steps:
 1. Integrity: every file listed in run.json must match its SHA-256; all runs must share the
    export manifest and the configuration except the seed.
 2. Consistency (fails loudly): from the archived scores, recompute the max_val_loss threshold and
    TP/FP/precision/recall/F1/PR-AUC with engr501.metrics and require EXACT equality with
    threshold.json/evaluation.json; best epoch and best validation loss must match history.jsonl.
 3. Derive: primary metrics, five-seed mean/sample-std/min/max, paired GraphSAGE-MLP differences,
    threshold-free ranking metrics, the pre-specified benign-quantile threshold grid, calibration
    diagnostics, training cost, dataset statistics.
 4. Write OUT/tables/*.{csv,md,tex}, OUT/figures/*.{pdf,png}, OUT/numbers.json (raw values),
    OUT/numbers.tex (formatted LaTeX macros: \\res{key}), OUT/provenance.json, OUT/README.md.
 --compare REF.json compares the regenerated numbers with a reference numbers.json (exit 1 on any
 difference beyond 1e-9 relative). --label marks every output (e.g. "SYNTHETIC DEMO").
Usage: generate(...) from Python (the notebook), or
       python -m engr501.results [--archive results] [--out results/final] [--compare REF] [--label TEXT]
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import platform
import statistics
import sys
from pathlib import Path

import numpy as np

from .data import OPERATIONS, sha256
from .metrics import binary_metrics, threshold_from_benign

ROOT = Path(__file__).resolve().parents[2]  # repository root (src/engr501/results.py)

MODELS = ('mlp', 'graphsage')
NAMES = {'mlp': 'MLP', 'graphsage': 'GraphSAGE'}
COLORS = {'mlp': '#2b6cb0', 'graphsage': '#c05621'}
QUANTILES = (1.0, 0.999, 0.99, 0.95)          # pre-specified grid; 1.0 = primary max_val_loss
TOP_K = (100, 1000, 10000)
PRIMARY_KEYS = ('tp', 'fp', 'fn', 'tn', 'precision', 'recall', 'f1', 'pr_auc', 'n_nodes', 'n_positive')


# ----------------------------------------------------------------------------- loading
def read_npy_gz(path):
    with gzip.open(path, 'rb') as gz:
        return np.lib.format.read_array(io.BytesIO(gz.read()), allow_pickle=False)


def load_archive(archive):
    runs = []
    for info_path in sorted(Path(archive).glob('runs/*/run.json')):
        d = info_path.parent
        info = json.loads(info_path.read_text())
        for rel, digest in info['files_sha256'].items():
            if not (d / rel).exists():
                raise FileNotFoundError(f'{d / rel} listed in run.json is missing')
            if sha256(d / rel) != digest:
                raise ValueError(f'{d / rel}: SHA-256 differs from run.json (modified artifact)')
        r = dict(info=info, dir=d, run_json_sha256=sha256(info_path),
                 config=json.loads((d / 'config.json').read_text()),
                 metadata=json.loads((d / 'metadata.json').read_text()),
                 evaluation=json.loads((d / 'evaluation.json').read_text()),
                 threshold=json.loads((d / 'threshold.json').read_text()),
                 history=[json.loads(l) for l in (d / 'history.jsonl').read_text().splitlines() if l],
                 val=read_npy_gz(d / 'scores/val_score.npy.gz').astype(np.float64),
                 test=read_npy_gz(d / 'scores/test_score.npy.gz').astype(np.float64),
                 label=read_npy_gz(d / 'scores/test_label.npy.gz').astype(np.int64))
        if r['info']['model'] not in MODELS:
            raise ValueError(f'unknown model in {d}')
        runs.append(r)
    if not runs:
        raise SystemExit(f'no archived runs under {archive}/runs (expected runs/<id>/run.json)')
    manifests = {r['info']['dataset_manifest_sha256'] for r in runs}
    if len(manifests) != 1:
        raise ValueError(f'runs use different exports: {sorted(manifests)}')
    shared = {json.dumps({k: v for k, v in r['config'].items() if k != 'seed'}, sort_keys=True) for r in runs}
    if len(shared) != 1:
        raise ValueError('runs differ in configuration beyond the seed')
    keys = [(r['info']['model'], r['info']['seed']) for r in runs]
    if len(set(keys)) != len(keys):
        raise ValueError('duplicate (model, seed) in archive')
    return runs


# ----------------------------------------------------------------------------- metrics
def check_consistency(r):
    """Recompute the archived evaluation from the archived scores; any difference is fatal."""
    ev, name = r['evaluation'], r['info']['run_id']
    alpha = {'max_val_loss': 1.0}[r['config']['threshold_method']]
    t = alpha * threshold_from_benign(r['val'].tolist(), quantile=1.0)
    if not (t == r['threshold']['value'] == ev['threshold']):
        raise ValueError(f'{name}: threshold {t} != archived {r["threshold"]["value"]}')
    m = binary_metrics(r['label'].tolist(), r['test'].tolist(), t)
    bad = {k: (m[k], ev[k]) for k in PRIMARY_KEYS if m[k] != ev[k] and not (
        isinstance(m[k], float) and isinstance(ev[k], float) and math.isclose(m[k], ev[k], rel_tol=1e-12, abs_tol=0))}
    if bad:
        raise ValueError(f'{name}: recomputed metrics differ from evaluation.json: {bad}')
    val_losses = [h['val']['loss'] for h in r['history']]
    best_epoch = 1 + min(range(len(val_losses)), key=val_losses.__getitem__)
    if best_epoch != ev['best_epoch'] or min(val_losses) != r['metadata']['best_val_loss']:
        raise ValueError(f'{name}: best epoch/val loss inconsistent with history.jsonl')
    if len(r['history']) != r['config']['epochs']:
        raise ValueError(f'{name}: history has {len(r["history"])} epochs, config says {r["config"]["epochs"]}')
    return m


def ranking(scores, labels):
    """Threshold-free metrics. Ranks: 1 = highest score; ties take the best rank of their group.
    Same definitions as cluster/tools/rank_metrics.py (which works on the original CSVs)."""
    n = len(scores)
    order = np.argsort(-scores, kind='stable')             # archive is already in this order
    s, y = scores[order], labels[order]
    # best rank of each score group = 1 + number of strictly higher scores
    first = np.searchsorted(-s, -s, side='left') + 1
    pos_ranks = np.sort(first[y == 1])
    n_pos, n_neg = int(y.sum()), int(n - y.sum())
    # ROC-AUC via Mann-Whitney with average ranks of ties (ascending)
    asc = np.sort(scores)
    lo = np.searchsorted(asc, scores[labels == 1], side='left')
    hi = np.searchsorted(asc, scores[labels == 1], side='right')
    avg_rank = (lo + 1 + hi) / 2.0
    auroc = (avg_rank.sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)
    q = statistics.quantiles(pos_ranks.tolist(), n=4, method='inclusive')
    out = dict(roc_auc=float(auroc), rank_q25=q[0], rank_median=q[1], rank_q75=q[2], best_rank=int(pos_ranks[0]),
               rank_median_fraction=q[1] / n, base_rate=n_pos / n, n_nodes=n, n_positive=n_pos,
               # Top-1000 precision with ties broken by node UUID (tie-sensitive; not used in tables).
               precision_at_1000_uuid_ties=float(y[:1000].sum() / min(1000, n)))
    for k in TOP_K:
        out[f'recall_at_{k}'] = float((pos_ranks <= k).sum() / n_pos)
    _, counts = np.unique(scores[labels == 1], return_counts=True)
    out['distinct_positive_scores'] = int(len(counts))
    out['largest_positive_tie'] = int(counts.max())
    return out


def pr_curve(scores, labels):
    """Tie-grouped precision/recall points in descending score order (as metrics.binary_metrics)."""
    s = np.sort(scores)[::-1]
    order = np.argsort(-scores, kind='stable')
    y = labels[order]
    cum_pos, cum_all = np.cumsum(y), np.arange(1, len(y) + 1)
    last = np.r_[s[1:] != s[:-1], True]                       # end of each tie group
    tp, seen = cum_pos[last], cum_all[last]
    return tp / labels.sum(), tp / seen


def sensitivity(r):
    rows = []
    val, test, label = r['val'].tolist(), r['test'].tolist(), r['label'].tolist()
    for q in QUANTILES:
        t = threshold_from_benign(val, quantile=q)
        m = binary_metrics(label, test, t)
        rows.append(dict(quantile=q, threshold=t, alerts=m['tp'] + m['fp'], tp=m['tp'], fp=m['fp'],
                         precision=m['precision'], recall=m['recall'], f1=m['f1'],
                         val_alert_rate=float((r['val'] > t).mean())))
    return rows


def calibration(r):
    v = np.sort(r['val'])[::-1]
    pos = r['test'][r['label'] == 1]
    t = r['threshold']['value']
    return dict(threshold=t, val_second=float(v[1]), val_q999=threshold_from_benign(r['val'].tolist(), 0.999),
                gap_first_second=float(v[0] - v[1]), max_positive=float(pos.max()), median_positive=float(np.median(pos)),
                positives_above_threshold=int((pos > t).sum()), val_nodes=len(v),
                test_alerts=int((r['test'] > t).sum()))


def stats(values):
    values = [float(v) for v in values]
    return dict(n=len(values), mean=statistics.fmean(values), std=statistics.stdev(values) if len(values) > 1 else 0.0,
                min=min(values), max=max(values))


# ----------------------------------------------------------------------------- formatting
FMT = dict(pr_auc='{:.4f}', roc_auc='{:.3f}', precision='{:.3f}', recall='{:.3f}', f1='{:.3f}', threshold='{:.2f}',
           best_val_loss='{:.3f}', final_train_loss='{:.3f}', recall_at_100='{:.3f}', recall_at_1000='{:.3f}',
           recall_at_10000='{:.3f}', precision_at_1000='{:.3f}', base_rate='{:.6f}', rank_median_fraction='{:.4f}',
           train_minutes='{:.1f}', peak_rss_gib='{:.2f}', val_alert_rate='{:.4f}', apparent_fpr='{:.2e}',
           val_second='{:.2f}', val_q999='{:.2f}', max_positive='{:.2f}', median_positive='{:.2f}',
           gap_first_second='{:.2f}', share='{:.1f}', ratio='{:.0f}', quantile='{}')
INTS = {'tp', 'fp', 'fn', 'tn', 'alerts', 'n_nodes', 'n_positive', 'best_epoch', 'best_rank', 'rank_median', 'rank_q25',
        'rank_q75', 'parameters', 'updates_per_epoch', 'windows', 'events', 'groups', 'nodes', 'positives_above_threshold',
        'val_nodes', 'test_alerts', 'distinct_positive_scores', 'largest_positive_tie', 'wins', 'ties', 'losses', 'n', 'seeds', 'export_nodes', 'labels'}


def fmt(key, value):
    """Format a value for tables/LaTeX by the last component of its key (raw values stay in JSON)."""
    parts = key.split('.')
    base = parts[-1]
    if value is None:
        return '--'
    if isinstance(value, bool):
        return str(value)
    if base.startswith('ratio') or base.startswith('spearman'):
        return f'{value:.0f}' if base.startswith('ratio') else f'{value:.1f}'
    if base.startswith('d_') and len(parts) >= 2 and parts[-2] in FMT and parts[-2] not in INTS:
        return FMT[parts[-2]].format(value)  # paired differences use the metric's own format
    if base in INTS or base.endswith('_runs') or (isinstance(value, int)):
        if isinstance(value, float) and not value.is_integer() and ({'mean', 'std'} & set(parts) or base.startswith('d_')):
            return f'{value:,.1f}'
        return f'{int(round(value)):,}'
    if base == 'share':  # percentages: keep two significant digits for rare operations
        return f'{value:.1f}' if abs(value) >= 0.1 else f'{value:.2g}'
    if base in FMT:
        return FMT[base].format(value)
    for prefix, f in FMT.items():
        if base.startswith(prefix + '_') or base.startswith(prefix):
            return f.format(value)
    return f'{value:.4g}' if isinstance(value, float) else str(value)


def table(path, header, rows, caption=None, label=None):
    """Write the same table as CSV (raw), Markdown and a LaTeX booktabs tabular."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.csv').open('w', newline='') as h:
        w = csv.writer(h, lineterminator='\n')
        w.writerow([c for c, _ in header])
        for row in rows:
            w.writerow([row.get(c) for c, _ in header])
    md = ['| ' + ' | '.join(t for _, t in header) + ' |', '|' + '---|' * len(header)]
    for row in rows:
        md.append('| ' + ' | '.join(row.get(f'_{c}', fmt(c, row.get(c))) for c, _ in header) + ' |')
    path.with_suffix('.md').write_text('\n'.join(md) + '\n')
    tex_escape = lambda s: str(s).replace('_', r'\_').replace('%', r'\%').replace('±', r'$\pm$').replace('Δ', r'$\Delta$')
    tex = [r'\begin{tabular}{' + 'l' * 2 + 'r' * (len(header) - 2) + '}', r'\toprule',
           ' & '.join(tex_escape(t) for _, t in header) + r' \\', r'\midrule']
    for row in rows:
        tex.append(' & '.join(tex_escape(row.get(f'_{c}', fmt(c, row.get(c)))) for c, _ in header) + r' \\')
    tex += [r'\bottomrule', r'\end{tabular}']
    path.with_suffix('.tex').write_text('\n'.join(tex) + '\n')


# ----------------------------------------------------------------------------- figures
def figures(out, runs, by, label):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size': 8, 'axes.titlesize': 8, 'axes.labelsize': 8, 'legend.fontsize': 7,
                         'xtick.labelsize': 7, 'ytick.labelsize': 7, 'axes.spines.top': False,
                         'axes.spines.right': False, 'pdf.fonttype': 42, 'svg.hashsalt': 'engr501',
                         'figure.dpi': 100})
    fig_dir = out / 'figures'
    fig_dir.mkdir(parents=True, exist_ok=True)
    seeds = sorted({s for m in by for s in by[m]})
    tag = f' [{label}]' if label else ''
    written = []

    def save(fig, name):
        for ext in ('pdf', 'png'):
            fig.savefig(fig_dir / f'{name}.{ext}', bbox_inches='tight', dpi=220,
                        metadata={'CreationDate': None, 'ModDate': None} if ext == 'pdf' else {'Software': None})
        plt.close(fig)
        written.extend([f'figures/{name}.pdf', f'figures/{name}.png'])

    # 1. Paired five-seed comparison.
    panels = [('best_val_loss', 'Best benign val. loss (lower better)', False, None),
              ('pr_auc', 'Test PR-AUC (log scale)', True, None),
              ('roc_auc', 'Test ROC-AUC', False, None),
              ('recall_at_1000', 'Test recall in top 1,000', False, None)]
    fig, axes = plt.subplots(1, 4, figsize=(7.1, 1.9))
    for ax, (key, title, log, note) in zip(axes, panels):
        for s in seeds:
            if all(s in by[m] for m in MODELS):
                ax.plot([0, 1], [by['mlp'][s][key], by['graphsage'][s][key]], color='#a0aec0', lw=0.8, zorder=1)
        for i, m in enumerate(MODELS):
            vals = [by[m][s][key] for s in sorted(by[m])]
            ax.scatter([i] * len(vals), vals, color=COLORS[m], s=14, zorder=2)
            ax.hlines(statistics.fmean(vals), i - 0.18, i + 0.18, color=COLORS[m], lw=2, zorder=3)
        ax.set_xticks([0, 1], [NAMES[m] for m in MODELS])
        ax.set_xlim(-0.5, 1.5)
        if log:
            ax.set_yscale('log')
        ax.set_title(title)
    if tag:
        fig.suptitle(tag.strip(), fontsize=8, y=1.04)
    fig.tight_layout(w_pad=1.2)
    save(fig, 'fig_paired_seeds')

    # 2. Loss curves: mean and min-max band over seeds.
    fig, axes = plt.subplots(1, 2, figsize=(3.45, 1.75), sharey=True)
    for ax, split in zip(axes, ('train', 'val')):
        for m in MODELS:
            curves = np.array([[h[split]['loss'] for h in r['history']] for r in runs if r['info']['model'] == m])
            ep = np.arange(1, curves.shape[1] + 1)
            ax.plot(ep, curves.mean(0), color=COLORS[m], lw=1.4, label=NAMES[m])
            ax.fill_between(ep, curves.min(0), curves.max(0), color=COLORS[m], alpha=0.18, lw=0)
        ax.axhline(math.log(len(OPERATIONS)), color='#718096', ls=':', lw=0.8)
        ax.set_title('Training (benign)' if split == 'train' else 'Validation (benign)')
        ax.set_xlabel('epoch')
    axes[0].set_ylabel('event-weighted CE')
    axes[0].text(1.2, math.log(len(OPERATIONS)) - 0.12, 'uniform', fontsize=6, color='#718096', va='top')
    axes[1].legend(frameon=False, loc='upper right')
    if tag:
        fig.suptitle(tag.strip(), fontsize=7)
    fig.tight_layout()
    save(fig, 'fig_loss_curves')

    # 3. PR curves for every run.
    fig, ax = plt.subplots(figsize=(3.45, 2.1))
    for r in runs:
        rec, prec = pr_curve(r['test'], r['label'])
        m = r['info']['model']
        ax.step(rec, prec, where='post', color=COLORS[m], lw=0.9, alpha=0.85,
                label=NAMES[m] if r['info']['seed'] == min(by[m]) else None)
    base = runs[0]['label'].mean()
    ax.axhline(base, color='#718096', ls=':', lw=0.8)
    ax.text(0.99, base * 1.25, f'base rate {base:.5f}', ha='right', fontsize=6, color='#718096')
    ax.set_yscale('log')
    ax.set_xlim(0, 1)
    ax.set_xlabel('recall')
    ax.set_ylabel('precision (log)')
    ax.set_title(f'Test precision-recall, all seeds{tag}')
    ax.legend(frameon=False)
    fig.tight_layout()
    save(fig, 'fig_pr_curves')

    # 4. Calibration: where the max_val_loss threshold sits relative to positives.
    fig, ax = plt.subplots(figsize=(3.45, 2.7))
    ylabels, y = [], 0
    for m in MODELS:
        for s in sorted(by[m]):
            c = by[m][s]['calibration']
            ax.plot([c['val_q999'], c['threshold']], [y, y], color='#cbd5e0', lw=3, solid_capstyle='butt', zorder=1)
            ax.scatter(c['threshold'], y, marker='|', s=90, color='#1a202c', zorder=3, label='threshold = max val.' if y == 0 else None)
            ax.scatter(c['val_second'], y, marker='x', s=14, color='#4a5568', zorder=3, label='2nd-highest val.' if y == 0 else None)
            ax.scatter(c['max_positive'], y, marker='o', s=14, color=COLORS[m], zorder=4, label='max attack-node score' if y == 0 else None)
            ax.scatter(c['val_q999'], y, marker='D', s=9, color='#718096', zorder=3, label='99.9th pct. val.' if y == 0 else None)
            ylabels.append(f'{NAMES[m]} s{s}')
            y += 1
        y += 0.6
    ticks = [i + (0.6 if i >= len(by['mlp']) else 0) for i in range(len(ylabels))]
    ax.set_yticks(ticks, ylabels)
    ax.invert_yaxis()
    ax.set_xlabel('node score (max incident-operation CE)')
    ax.set_title(f'Threshold calibration per run{tag}', pad=26)
    ax.legend(frameon=False, fontsize=6, loc='lower center', bbox_to_anchor=(0.45, 1.0), ncol=2,
              handletextpad=0.3, columnspacing=1.0)
    fig.tight_layout()
    save(fig, 'fig_calibration')

    # 5. Threshold sensitivity: TP vs alerts at the pre-specified quantiles.
    fig, ax = plt.subplots(figsize=(3.45, 2.1))
    markers = {1.0: 'o', 0.999: 's', 0.99: '^', 0.95: 'v'}
    for r in runs:
        m, rows = r['info']['model'], by[r['info']['model']][r['info']['seed']]['sensitivity']
        ax.plot([max(x['alerts'], 0.8) for x in rows], [x['tp'] for x in rows], color=COLORS[m], lw=0.7, alpha=0.6)
        for x in rows:
            ax.scatter(max(x['alerts'], 0.8), x['tp'], marker=markers[x['quantile']], s=12, color=COLORS[m], zorder=3)
    for q, mk in markers.items():
        ax.scatter([], [], marker=mk, color='#4a5568', s=12, label=f'q = {q}' + (' (primary)' if q == 1.0 else ''))
    for m in MODELS:
        ax.plot([], [], color=COLORS[m], label=NAMES[m])
    ax.set_xscale('log')
    ax.set_xlabel('test alerts (log)')
    ax.set_ylabel('true positives (of 118)' if int(runs[0]['label'].sum()) == 118 else 'true positives')
    ax.set_title(f'Benign-quantile thresholds (secondary){tag}')
    ax.legend(frameon=False, fontsize=6, ncol=2)
    fig.tight_layout()
    save(fig, 'fig_threshold_sensitivity')
    return written


# ----------------------------------------------------------------------------- main
def _display(path):
    """Path relative to the repository when possible (keeps generated files free of local paths)."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def generate(archive=ROOT / 'results', out=ROOT / 'results' / 'final',
             export_manifest=ROOT / 'results/export/core_14049209/manifest.json',
             diagnostics=ROOT / 'results/diagnostics', label='', compare=None, figures_on=True):
    """Regenerate everything from `archive`. Returns dict(numbers=..., differences=list or None).

    export_manifest / diagnostics may be None (e.g. for the synthetic demo). With `compare`, every
    regenerated number is compared with that numbers.json (relative tolerance 1e-9)."""
    args = argparse.Namespace(archive=str(archive), out=str(out), label=label or '', no_figures=not figures_on,
                              export_manifest=str(export_manifest) if export_manifest else '',
                              diagnostics=str(diagnostics) if diagnostics else '',
                              compare=str(compare) if compare else None)
    out = Path(args.out)
    (out / 'tables').mkdir(parents=True, exist_ok=True)
    runs = load_archive(args.archive)
    by = {m: {} for m in MODELS}
    for r in runs:
        primary = check_consistency(r)
        meta, hist = r['metadata'], r['history']
        row = dict(model=r['info']['model'], seed=r['info']['seed'], run_id=r['info']['run_id'],
                   slurm_job_id=r['info']['slurm_job_id'], threshold=r['threshold']['value'],
                   alerts=primary['tp'] + primary['fp'], apparent_fpr=primary['apparent_false_positive_rate'],
                   best_epoch=r['evaluation']['best_epoch'], best_val_loss=meta['best_val_loss'],
                   final_train_loss=hist[-1]['train']['loss'], parameters=meta['parameter_count'],
                   updates_per_epoch=hist[0]['train']['updates'], train_minutes=meta['training_wall_seconds'] / 60,
                   peak_rss_gib=meta['peak_rss_kib'] / 2 ** 20,
                   **{k: primary[k] for k in PRIMARY_KEYS})
        row.update(ranking(r['test'], r['label']))
        row['sensitivity'] = sensitivity(r)
        row['calibration'] = calibration(r)
        by[r['info']['model']][r['info']['seed']] = row
    runs_by = {(r['info']['model'], r['info']['seed']): r for r in runs}
    missing = [m for m in MODELS if not by[m]]
    if missing:
        raise SystemExit(f'archive has no runs for {missing}')
    seeds = sorted(set(by['mlp']) & set(by['graphsage']))
    numbers = {}

    def put(key, value):
        numbers[key] = value

    # Per-run and per-model numbers.
    per_run_keys = ['threshold', 'alerts', 'tp', 'fp', 'precision', 'recall', 'f1', 'pr_auc', 'apparent_fpr', 'best_epoch',
                    'best_val_loss', 'final_train_loss', 'parameters', 'updates_per_epoch', 'train_minutes', 'peak_rss_gib',
                    'roc_auc', 'rank_median', 'rank_q25', 'rank_q75', 'best_rank', 'rank_median_fraction',
                    'precision_at_1000_uuid_ties', 'distinct_positive_scores', 'largest_positive_tie'] + [f'recall_at_{k}' for k in TOP_K]
    agg_keys = ['best_val_loss', 'final_train_loss', 'pr_auc', 'roc_auc', 'f1', 'precision', 'recall', 'alerts', 'tp',
                'threshold', 'rank_median', 'distinct_positive_scores', 'largest_positive_tie', 'train_minutes', 'peak_rss_gib'] + [f'recall_at_{k}' for k in TOP_K]
    for m in MODELS:
        for s, row in by[m].items():
            for k in per_run_keys:
                put(f'{m}.s{s}.{k}', row[k])
            for x in row['sensitivity']:
                for k in ('threshold', 'alerts', 'tp', 'fp', 'precision', 'recall', 'f1'):
                    put(f'{m}.s{s}.q{x["quantile"]}.{k}', x[k])
            for k, v in row['calibration'].items():
                put(f'{m}.s{s}.cal.{k}', v)
        for k in agg_keys:
            st = stats([by[m][s][k] for s in sorted(by[m])])
            for stat in ('mean', 'std', 'min', 'max'):
                put(f'{m}.{stat}.{k}', st[stat])
        put(f'{m}.seeds', len(by[m]))
        put(f'{m}.total.tp', sum(by[m][s]['tp'] for s in by[m]))
        put(f'{m}.runs_with_tp', sum(by[m][s]['tp'] > 0 for s in by[m]))
        put(f'{m}.parameters', by[m][seeds[0]]['parameters'])
        for q in QUANTILES[1:]:
            for k in ('alerts', 'tp', 'f1'):
                st = stats([next(x[k] for x in by[m][s]['sensitivity'] if x['quantile'] == q) for s in sorted(by[m])])
                for stat in ('mean', 'min', 'max'):
                    put(f'{m}.q{q}.{stat}.{k}', st[stat])
    # Paired differences (GraphSAGE - MLP) and win counts; for losses "win" = lower.
    paired_rows = []
    for k, higher_better in [('best_val_loss', False), ('pr_auc', True), ('roc_auc', True), ('recall_at_1000', True),
                             ('recall_at_10000', True), ('rank_median', False), ('f1', True)]:
        diffs = [by['graphsage'][s][k] - by['mlp'][s][k] for s in seeds]
        wins = sum((d > 0) if higher_better else (d < 0) for d in diffs)
        ties = sum(d == 0 for d in diffs)
        st = stats(diffs)
        for stat in ('mean', 'std', 'min', 'max'):
            put(f'paired.{k}.d_{stat}', st[stat])
        put(f'paired.{k}.wins', wins)
        put(f'paired.{k}.ties', ties)
        put(f'paired.{k}.losses', len(seeds) - wins - ties)
        paired_rows.append(dict(metric=k, better='higher' if higher_better else 'lower', wins=wins, ties=ties,
                                losses=len(seeds) - wins - ties, d_mean=st['mean'], d_std=st['std'], d_min=st['min'], d_max=st['max'],
                                **{f'd_s{s}': d for s, d in zip(seeds, diffs)}))
    for q in QUANTILES[1:]:
        tp_d = [next(x['tp'] for x in by['graphsage'][s]['sensitivity'] if x['quantile'] == q) -
                next(x['tp'] for x in by['mlp'][s]['sensitivity'] if x['quantile'] == q) for s in seeds]
        f1_d = [next(x['f1'] for x in by['graphsage'][s]['sensitivity'] if x['quantile'] == q) -
                next(x['f1'] for x in by['mlp'][s]['sensitivity'] if x['quantile'] == q) for s in seeds]
        put(f'paired.q{q}.tp.wins', sum(d > 0 for d in tp_d))
        put(f'paired.q{q}.f1.wins', sum(d > 0 for d in f1_d))
    put('paired.seeds', len(seeds))
    for m in MODELS:
        for k, higher in (('pr_auc', True), ('roc_auc', True), ('recall_at_1000', True), ('recall_at_10000', True),
                          ('rank_median', False), ('best_val_loss', False)):
            pick = max if higher else min
            put(f'{m}.best_seed.{k}', pick(sorted(by[m]), key=lambda sd: by[m][sd][k]))
    put('best_seed_graphsage_pr_auc', max(by['graphsage'], key=lambda s: by['graphsage'][s]['pr_auc']))
    gs_rank_by_pr = sorted(by['graphsage'], key=lambda s: -by['graphsage'][s]['pr_auc'])
    put('graphsage.s42.pr_auc_rank_among_seeds', gs_rank_by_pr.index(42) + 1 if 42 in by['graphsage'] else None)
    # Agreement between validation loss and PR-AUC orderings (observation only).
    for m in MODELS:
        ss = sorted(by[m])
        rv = {s: i for i, s in enumerate(sorted(ss, key=lambda s: by[m][s]['best_val_loss']))}
        rp = {s: i for i, s in enumerate(sorted(ss, key=lambda s: -by[m][s]['pr_auc']))}
        n = len(ss)
        put(f'{m}.spearman_valloss_prauc', 1 - 6 * sum((rv[s] - rp[s]) ** 2 for s in ss) / (n * (n * n - 1)) if n > 2 else None)
    # Seed-42 ratios used in the discussion of single-seed results.
    if 42 in seeds:
        put('s42.ratio_pr_auc', by['graphsage'][42]['pr_auc'] / by['mlp'][42]['pr_auc'])
        put('s42.ratio_rank_median', by['mlp'][42]['rank_median'] / by['graphsage'][42]['rank_median'])
    base = runs[0]['label'].mean()
    put('test.base_rate', float(base))
    for m in MODELS:
        put(f'{m}.ratio_mean_pr_auc_over_base', numbers[f'{m}.mean.pr_auc'] / base)
    put('runs.total', len(runs))
    put('runs.zero_f1', sum(by[m][s]['f1'] == 0 for m in MODELS for s in by[m]))
    put('runs.threshold_min', min(by[m][s]['threshold'] for m in MODELS for s in by[m]))
    put('runs.threshold_max', max(by[m][s]['threshold'] for m in MODELS for s in by[m]))
    put('runs.alerts_min', min(by[m][s]['alerts'] for m in MODELS for s in by[m]))
    put('runs.alerts_max', max(by[m][s]['alerts'] for m in MODELS for s in by[m]))
    put('runs.with_tp', sum(by[m][s]['tp'] > 0 for m in MODELS for s in by[m]))
    put('runs.max_positive_below_threshold', sum(by[m][s]['calibration']['max_positive'] <= by[m][s]['threshold']
                                                 for m in MODELS for s in by[m]))
    put('runs.positives_above_threshold_max', max(by[m][s]['calibration']['positives_above_threshold'] for m in MODELS for s in by[m]))
    # Dataset statistics (from the evaluation/history of one run; identical for all runs by construction).
    r0 = runs[0]
    ev, h0 = r0['evaluation'], r0['history'][0]
    for split, src in (('train', h0['train']), ('val', ev['val']), ('test', ev['test'])):
        for k in ('windows', 'events', 'groups'):
            put(f'data.{split}.{k}', src[k])
    put('data.val.nodes', len(r0['val']))
    put('data.test.nodes', ev['n_nodes'])
    put('data.test.positives', ev['n_positive'])
    put('data.labels', ev['gt_total'])
    put('data.labels_in_test', ev['gt_in_evaluated_test'])
    put('data.operations', len(OPERATIONS))
    put('data.uniform_loss', math.log(len(OPERATIONS)))
    export_info = None
    mpath = Path(args.export_manifest) if args.export_manifest else None
    if mpath and mpath.exists() and sha256(mpath) == r0['info']['dataset_manifest_sha256']:
        manifest = json.loads(mpath.read_text())
        put('data.export_nodes', manifest['row_counts']['nodes.csv'])
        put('data.export_windows', manifest['row_counts']['windows.csv'])
        export_info = dict(path=_display(mpath), sha256=sha256(mpath), dump_md5=manifest.get('dump_md5'),
                           repo_commit_base=manifest.get('repo_commit_base'))
        put('data.empty_windows', manifest['row_counts']['windows.csv'] -
            sum(numbers[f'data.{s}.windows'] for s in ('train', 'val', 'test')))
    diag_inputs = {}
    ddir = Path(args.diagnostics) if args.diagnostics else None
    if ddir and (ddir / 'operation_mix.json').exists():
        mix = json.loads((ddir / 'operation_mix.json').read_text())
        diag_inputs['operation_mix.json'] = sha256(ddir / 'operation_mix.json')
        for split in ('train', 'val', 'test'):
            for op in ('EVENT_READ_SOCKET_PARAMS', 'EVENT_UNLINK', 'EVENT_MODIFY_FILE_ATTRIBUTES'):
                put(f'mix.{split}.{op[6:].lower()}.share', 100 * mix['share'][split][op])
    if ddir and (ddir / 'positive_ranks.json').exists():
        pr = json.loads((ddir / 'positive_ranks.json').read_text())
        diag_inputs['positive_ranks.json'] = sha256(ddir / 'positive_ranks.json')
        for m in MODELS:
            for sd in by[m]:
                mine = sorted(pr['ranks'][f'{m}_s{sd}'].values())
                first = np.searchsorted(-np.sort(runs_by[(m, sd)]['test'])[::-1], -runs_by[(m, sd)]['test'][runs_by[(m, sd)]['label'] == 1], 'left') + 1
                if mine != sorted(first.tolist()):
                    raise ValueError(f'positive_ranks.json disagrees with the archived scores for {m}_s{sd}')
            for k in (100, 1000):
                hits = {}
                for sd in by[m]:
                    for u, rk in pr['ranks'][f'{m}_s{sd}'].items():
                        hits[u] = hits.get(u, 0) + (rk <= k)
                put(f'stability.{m}.top{k}_all_seeds', sum(h == len(by[m]) for h in hits.values()))
                put(f'stability.{m}.top{k}_any_seed', sum(h > 0 for h in hits.values()))
    if ddir and (ddir / 'threshold_nodes.json').exists():
        tn = json.loads((ddir / 'threshold_nodes.json').read_text())
        diag_inputs['threshold_nodes.json'] = sha256(ddir / 'threshold_nodes.json')
        kinds = [v['threshold_node']['kind'] for v in tn['runs'].values()]
        for kind in sorted(set(kinds)):
            put(f'threshold_node.{kind}.runs', kinds.count(kind))
        for rid, v in tn['runs'].items():
            if abs(v['threshold_node']['score'] - numbers[f'{rid.replace("_s", ".s")}.threshold']) > 0:
                raise ValueError(f'threshold_nodes.json disagrees with archive for {rid}')

    # ------------------------------------------------------------------ tables
    T = out / 'tables'
    per_run = [dict(model=NAMES[m], seed=s, **{k: by[m][s][k] for k in per_run_keys}) for m in MODELS for s in sorted(by[m])]
    table(T / 'primary_per_run', [('model', 'Model'), ('seed', 'Seed'), ('threshold', 'Threshold'), ('alerts', 'Alerts'),
                                  ('tp', 'TP'), ('fp', 'FP'), ('precision', 'Precision'), ('recall', 'Recall'),
                                  ('f1', 'F1'), ('pr_auc', 'PR-AUC')], per_run)
    table(T / 'ranking_per_run', [('model', 'Model'), ('seed', 'Seed'), ('roc_auc', 'ROC-AUC'), ('rank_median', 'Median pos. rank'),
                                  ('best_rank', 'Best rank'), ('recall_at_100', 'R@100'), ('recall_at_1000', 'R@1k'),
                                  ('recall_at_10000', 'R@10k')], per_run)
    table(T / 'training_per_run', [('model', 'Model'), ('seed', 'Seed'), ('parameters', 'Params'), ('updates_per_epoch', 'Updates/epoch'),
                                   ('final_train_loss', 'Final train loss'), ('best_val_loss', 'Best val loss'),
                                   ('best_epoch', 'Best epoch'), ('train_minutes', 'Train min'), ('peak_rss_gib', 'Peak RSS GiB')], per_run)

    def pm(m, k):
        st = stats([by[m][s][k] for s in sorted(by[m])])
        return f"{fmt(k, st['mean'])} ± {fmt(k, st['std'])}"
    summary_rows = []
    for m in MODELS:
        row = dict(model=NAMES[m], seeds=len(by[m]))
        for k in ('best_val_loss', 'pr_auc', 'roc_auc', 'recall_at_1000', 'f1', 'alerts'):
            row[f'_{k}'] = pm(m, k)
        row['_tp'] = f"{numbers[f'{m}.total.tp']} ({numbers[f'{m}.runs_with_tp']} of {len(by[m])} runs)"
        summary_rows.append(row)
    table(T / 'seed_summary', [('model', 'Model'), ('seeds', 'Seeds'), ('best_val_loss', 'Best val loss'), ('pr_auc', 'PR-AUC'),
                               ('roc_auc', 'ROC-AUC'), ('recall_at_1000', 'Recall@1k'), ('f1', 'F1 (primary)'),
                               ('alerts', 'Alerts (primary)'), ('tp', 'TP total')], summary_rows)
    for row in paired_rows:
        row['_wins'] = f"{row['wins']}/{len(seeds)}" + (f" ({row['ties']} tie)" if row['ties'] else '')
        row['_d_mean'] = f"{fmt(row['metric'], row['d_mean'])} ± {fmt(row['metric'], row['d_std'])}"
        row['_metric'] = row['metric'].replace('_', ' ')
        for sd in seeds:
            row[f'_d_s{sd}'] = fmt(row['metric'], row[f'd_s{sd}'])
    table(T / 'paired', [('metric', 'Metric'), ('better', 'Better'), ('wins', 'GraphSAGE better'), ('d_mean', 'Δ mean ± std')] +
          [(f'd_s{s}', f'Δ s{s}') for s in seeds], paired_rows)
    sens_rows = []
    for m in MODELS:
        for s in sorted(by[m]):
            for x in by[m][s]['sensitivity']:
                sens_rows.append(dict(model=NAMES[m], seed=s, **x))
    table(T / 'threshold_sensitivity', [('model', 'Model'), ('seed', 'Seed'), ('quantile', 'Val quantile'), ('threshold', 'Threshold'),
                                        ('alerts', 'Alerts'), ('tp', 'TP'), ('fp', 'FP'), ('precision', 'Precision'),
                                        ('recall', 'Recall'), ('f1', 'F1'), ('val_alert_rate', 'Val alert rate')], sens_rows)
    cal_rows = [dict(model=NAMES[m], seed=s, **by[m][s]['calibration']) for m in MODELS for s in sorted(by[m])]
    table(T / 'calibration', [('model', 'Model'), ('seed', 'Seed'), ('threshold', 'Threshold (max val)'),
                              ('val_second', '2nd val'), ('val_q999', 'Val q0.999'), ('max_positive', 'Max positive'),
                              ('median_positive', 'Median positive'), ('positives_above_threshold', 'Pos. > thr'),
                              ('test_alerts', 'Test alerts')], cal_rows)
    data_rows = [dict(split=s, windows=numbers[f'data.{s}.windows'], events=numbers[f'data.{s}.events'],
                      groups=numbers[f'data.{s}.groups'], nodes=numbers.get(f'data.{s}.nodes'),
                      _nodes='--' if s == 'train' else fmt('nodes', numbers.get(f'data.{s}.nodes')),
                      labels=numbers['data.test.positives'] if s == 'test' else 0) for s in ('train', 'val', 'test')]
    table(T / 'dataset', [('split', 'Split'), ('windows', 'Non-empty windows'), ('events', 'Events'), ('groups', 'Edge groups'),
                          ('nodes', 'Scored nodes'), ('labels', 'Positives')], data_rows)

    # ------------------------------------------------------------------ figures, numbers, provenance
    written = [] if args.no_figures else figures(out, runs, by, args.label)
    (out / 'numbers.json').write_text(json.dumps(dict(sorted(numbers.items())), indent=1, allow_nan=False) + '\n')
    tex = ['% Generated by engr501.results (generate). Do not edit; usage: \\res{key}.',
           '\\makeatletter',
           '\\newcommand{\\res}[1]{\\ifcsname res@#1\\endcsname\\csname res@#1\\endcsname\\else'
           '\\PackageError{results}{unknown result key #1}{}\\fi}']
    for k, v in sorted(numbers.items()):
        text = fmt(k, v).replace(',', '{,}').replace('%', '')
        if text.startswith('-'):
            text = '\\textminus{}' + text[1:]  # typographic minus, never split from the digits
        tex.append(f'\\expandafter\\def\\csname res@{k}\\endcsname{{{text}}}')
    tex.append('\\makeatother')
    (out / 'numbers.tex').write_text('\n'.join(tex) + '\n')
    outputs = sorted(str(p.relative_to(out)) for p in out.rglob('*') if p.is_file()
                     and p.name not in ('provenance.json', 'README.md'))
    try:
        import matplotlib
        mpl_version = matplotlib.__version__
    except ImportError:
        mpl_version = None
    prov = dict(generator='src/engr501/results.py', generator_sha256=sha256(Path(__file__)),
                metrics_module_sha256=sha256(Path(__file__).with_name('metrics.py')), label=args.label or None,
                python=platform.python_version(), numpy=np.__version__, matplotlib=mpl_version,
                archive=_display(args.archive), export=export_info, diagnostics_inputs=diag_inputs,
                dataset_manifest_sha256=runs[0]['info']['dataset_manifest_sha256'],
                runs=[dict(run_id=r['info']['run_id'], model=r['info']['model'], seed=r['info']['seed'],
                           slurm_job_id=r['info']['slurm_job_id'], repo_commit=r['info']['repo_commit'],
                           config_sha256=r['info']['config_sha256'], checkpoint_sha256=r['info']['checkpoint_sha256'],
                           run_json_sha256=r['run_json_sha256']) for r in runs],
                consistency='threshold and primary metrics recomputed from archived scores; exact match with evaluation.json',
                outputs={p: sha256(out / p) for p in outputs if not p.endswith('.png') and not p.endswith('.pdf')})
    (out / 'provenance.json').write_text(json.dumps(prov, indent=2) + '\n')
    banner = f'**{args.label}: functional demonstration only, not benchmark results.**\n\n' if args.label else ''
    (out / 'README.md').write_text(
        f'# Regenerated results\n\n{banner}Generated by `engr501.results` from `{_display(args.archive)}` '
        f'({len(runs)} runs; seeds {", ".join(map(str, seeds))}). Every value is derived from archived artifacts; '
        'see `provenance.json` for input hashes, run IDs, Slurm jobs and commits.\n\n'
        '- `tables/`: CSV (raw values), Markdown and LaTeX versions of each table\n'
        '- `figures/`: PDF (report) and PNG (slides/README)\n'
        '- `numbers.json`: every reported number (raw); `numbers.tex`: the same, formatted, as `\\res{key}` macros\n\n'
        '## Five-seed summary\n\n' + (T / 'seed_summary.md').read_text() + '\n## Paired GraphSAGE vs MLP\n\n' +
        (T / 'paired.md').read_text() + '\n## Primary protocol per run (`max_val_loss`, strict >)\n\n' +
        (T / 'primary_per_run.md').read_text())
    print(f'wrote {len(outputs) + 2} files to {out}; consistency checks passed for {len(runs)} runs')
    if args.compare:
        ref = json.loads(Path(args.compare).read_text())
        diffs = []
        for k in sorted(set(ref) | set(numbers)):
            a, b = ref.get(k), numbers.get(k)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a is not None and b is not None:
                if not math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12):
                    diffs.append((k, a, b))
            elif a != b:
                diffs.append((k, a, b))
        report = dict(reference=args.compare, keys=len(set(ref) | set(numbers)), differences=len(diffs),
                      first_differences=diffs[:40])
        (out / 'comparison.json').write_text(json.dumps(report, indent=1) + '\n')
        print(f'compare with {args.compare}: {len(diffs)} differing keys out of {report["keys"]}')
        for k, a, b in diffs[:20]:
            print(f'  {k}: reference={a} regenerated={b}')
        return dict(numbers=numbers, differences=diffs)

    return dict(numbers=numbers, differences=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--archive', default=str(ROOT / 'results'))
    parser.add_argument('--out', default=str(ROOT / 'results' / 'final'))
    parser.add_argument('--export-manifest', default=str(ROOT / 'results/export/core_14049209/manifest.json'))
    parser.add_argument('--diagnostics', default=str(ROOT / 'results/diagnostics'))
    parser.add_argument('--label', default='')
    parser.add_argument('--compare')
    parser.add_argument('--no-figures', action='store_true')
    a = parser.parse_args()
    result = generate(a.archive, a.out, a.export_manifest or None, a.diagnostics or None, a.label, a.compare,
                      not a.no_figures)
    sys.exit(1 if result['differences'] else 0)

if __name__ == '__main__':
    main()
