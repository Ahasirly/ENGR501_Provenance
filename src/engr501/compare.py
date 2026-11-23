"""Compare a new export or a retrained run with the archived ones (bit-level checks).

compare_exports: per-file SHA-256 maps of two exports' manifests (the manifest files themselves
differ by creation time and commit), row/event counts and validated split totals.
compare_rerun: a retrained run against results/runs/<model>_s<seed>: every epoch and per-window
loss (wall-clock fields ignored), checkpoint SHA-256, score files, threshold and metrics.
CLI: python -m engr501.compare export --reference MANIFEST --candidate EXPORT_DIR
     python -m engr501.compare rerun --run RUN_DIR/<model> [--archive results]
"""
import argparse
import json
import sys
from pathlib import Path

from .data import Dataset, sha256

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_EXPORT = ROOT / 'results/export/core_14049209/manifest.json'
METRIC_KEYS = ('threshold', 'tp', 'fp', 'fn', 'tn', 'precision', 'recall', 'f1', 'pr_auc', 'best_epoch',
               'n_nodes', 'n_positive')


def compare_exports(candidate, reference=REFERENCE_EXPORT):
    ref = json.loads(Path(reference).read_text())
    Dataset(candidate)  # schema, window and checksum validation of the candidate
    cand = json.loads((Path(candidate) / 'manifest.json').read_text())
    a, b = ref['sha256'], cand['sha256']
    report = dict(reference=str(reference), candidate=str(candidate), files_reference=len(a), files_candidate=len(b),
                  identical=sum(b.get(k) == v for k, v in a.items()),
                  different=sorted(k for k in a if k in b and b[k] != a[k]),
                  missing_in_candidate=sorted(set(a) - set(b)), extra_in_candidate=sorted(set(b) - set(a)),
                  row_counts_equal=ref.get('row_counts') == cand.get('row_counts'),
                  event_counts_equal=ref.get('event_counts') == cand.get('event_counts'),
                  dump_md5=(ref.get('dump_md5'), cand.get('dump_md5')),
                  query_sha256_equal=ref.get('query_sha256') == cand.get('query_sha256'))
    validated, ref_validated = Path(candidate) / 'validated.json', Path(reference).with_name('validated.json')
    if validated.exists() and ref_validated.exists():
        report['validated_totals_equal'] = json.loads(validated.read_text()) == json.loads(ref_validated.read_text())
    report['all_data_files_identical'] = not (report['different'] or report['missing_in_candidate']
                                              or report['extra_in_candidate'])
    return report


def _history(path):
    return [{k: v for k, v in json.loads(line).items() if k != 'elapsed_seconds'}
            for line in Path(path).read_text().splitlines() if line]


def compare_rerun(run, archive=ROOT / 'results'):
    """run = a model run directory (with config.json, history.jsonl, evaluation.json, score CSVs)."""
    run = Path(run)
    model = json.loads((run / 'metadata.json').read_text())['architecture']
    seed = json.loads((run / 'config.json').read_text())['seed']
    ref = Path(archive) / 'runs' / f'{model}_s{seed}'
    info = json.loads((ref / 'run.json').read_text())
    meta = json.loads((run / 'metadata.json').read_text())
    new_eval, old_eval = (json.loads((d / 'evaluation.json').read_text()) for d in (run, ref))
    hn, ho = _history(run / 'history.jsonl'), _history(ref / 'history.jsonl')
    report = dict(run=str(run), reference=str(ref), model=model, seed=seed, reference_slurm_job=info['slurm_job_id'],
                  same_export=meta['dataset_manifest_sha256'] == info['dataset_manifest_sha256'],
                  history_identical=hn == ho, epochs=len(hn),
                  first_differing_epoch=next((i + 1 for i, (a, b) in enumerate(zip(hn, ho)) if a != b), None),
                  checkpoint_identical=meta['checkpoint_sha256'] == info['checkpoint_sha256'],
                  val_scores_identical=sha256(run / 'val_scores.csv') == info['scores']['source_sha256']['val_scores.csv'],
                  test_scores_identical=sha256(run / 'test_scores.csv') == info['scores']['source_sha256']['test_scores.csv'],
                  metrics_identical={k: new_eval[k] == old_eval[k] for k in METRIC_KEYS},
                  metrics={k: (old_eval[k], new_eval[k]) for k in ('threshold', 'tp', 'fp', 'f1', 'pr_auc', 'best_epoch')})
    report['bit_identical'] = (report['same_export'] and report['history_identical'] and report['checkpoint_identical']
                               and report['val_scores_identical'] and report['test_scores_identical']
                               and all(report['metrics_identical'].values()))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='what', required=True)
    e = sub.add_parser('export')
    e.add_argument('--reference', default=str(REFERENCE_EXPORT))
    e.add_argument('--candidate', required=True)
    r = sub.add_parser('rerun')
    r.add_argument('--run', required=True)
    r.add_argument('--archive', default=str(ROOT / 'results'))
    for p in (e, r):
        p.add_argument('--out')
    args = parser.parse_args()
    report = (compare_exports(args.candidate, args.reference) if args.what == 'export'
              else compare_rerun(args.run, args.archive))
    text = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(text + '\n')
    print(text)
    ok = report['all_data_files_identical'] if args.what == 'export' else report['bit_identical']
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
