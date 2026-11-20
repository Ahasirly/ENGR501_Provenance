"""Compare a new export with the archived one, file by file (manifest SHA-256 maps).

The manifest itself differs between exports (creation time, repository commit), so this
compares the per-file hashes it lists (nodes.csv, windows.csv, labels.csv, events/*.csv),
the row/event counts and the validated split totals. Exit 0 only if all data files match.
Usage: compare_exports.py --reference results/export/core_14049209/manifest.json --candidate EXPORT_DIR [--out F.json]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from engr501.data import Dataset  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', required=True, help='archived manifest.json')
    parser.add_argument('--candidate', required=True, help='new export directory')
    parser.add_argument('--out')
    args = parser.parse_args()
    ref = json.loads(Path(args.reference).read_text())
    Dataset(args.candidate)  # schema, window and checksum validation of the candidate
    cand = json.loads((Path(args.candidate) / 'manifest.json').read_text())
    a, b = ref['sha256'], cand['sha256']
    report = dict(reference=args.reference, candidate=args.candidate, files_reference=len(a), files_candidate=len(b),
                  identical=sorted(k for k in a if b.get(k) == a[k]),
                  different=sorted(k for k in a if k in b and b[k] != a[k]),
                  missing_in_candidate=sorted(set(a) - set(b)), extra_in_candidate=sorted(set(b) - set(a)),
                  row_counts_equal=ref.get('row_counts') == cand.get('row_counts'),
                  event_counts_equal=ref.get('event_counts') == cand.get('event_counts'),
                  dump_md5=(ref.get('dump_md5'), cand.get('dump_md5')),
                  export_script_sha256_equal=ref.get('export_script_sha256') == cand.get('export_script_sha256'),
                  query_sha256_equal=ref.get('query_sha256') == cand.get('query_sha256'))
    validated = Path(args.candidate) / 'validated.json'
    ref_validated = Path(args.reference).with_name('validated.json')
    if validated.exists() and ref_validated.exists():
        report['validated_totals_equal'] = json.loads(validated.read_text()) == json.loads(ref_validated.read_text())
    report['all_data_files_identical'] = not (report['different'] or report['missing_in_candidate'] or report['extra_in_candidate'])
    summary = {k: (len(v) if isinstance(v, list) else v) for k, v in report.items()}
    print(json.dumps(summary, indent=2))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2) + '\n')
    sys.exit(0 if report['all_data_files_identical'] else 1)


if __name__ == '__main__':
    main()
