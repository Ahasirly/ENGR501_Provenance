"""Prepare read-only SQL, then finalize a hashed export. Python stdlib only.

This script never starts a database or submits a job. prepare reads config only;
finalize reads scratch CSVs and the explicitly supplied read-only Orthrus directory.
"""
import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from engr501.data import WINDOW_NS, calendar_split, read_csv, sha256, Dataset

ATTACKS = ('Firefox_Backdoor_Drakon_In_Memory', 'Browser_Extension_Drakon_Dropper')
HEADER = "SET default_transaction_read_only=on; SET statement_timeout='40min'; SET work_mem='128MB';\n"
NODE_CTE = """n AS (
 SELECT hash_id, node_uuid::text, 'subject'::text AS node_type, path::text, cmd::text,
        NULL::text AS src_addr, NULL::text AS src_port, NULL::text AS dst_addr, NULL::text AS dst_port
 FROM subject_node_table
 UNION ALL SELECT hash_id, node_uuid::text, 'file', path::text, NULL, NULL, NULL, NULL, NULL FROM file_node_table
 UNION ALL SELECT hash_id, node_uuid::text, 'netflow', NULL, NULL, src_addr::text, src_port::text, dst_addr::text, dst_port::text FROM netflow_node_table
)"""


def selected_windows(config):
    if config['dataset'] != 'THEIA_E3' or config['window_minutes'] != 15:
        raise ValueError('scope is THEIA_E3 with 15-minute windows')
    windows = []
    ids = set()
    for record in config['ranges']:
        dates = [datetime.fromisoformat(record[k]) for k in ('start', 'end')]
        if any(t.utcoffset() is None for t in dates):
            raise ValueError('explicit UTC offset required')
        start, end = [int(t.timestamp()) * 1_000_000_000 for t in dates]
        if start >= end or start % WINDOW_NS or end % WINDOW_NS:
            raise ValueError('range must use aligned nonempty 15-minute windows')
        for t in range(start, end, WINDOW_NS):
            wid = str(t // WINDOW_NS)
            if wid in ids or record['split'] != calendar_split(t) or calendar_split(t + WINDOW_NS - 1) != record['split']:
                raise ValueError('duplicate window or calendar split mismatch')
            ids.add(wid)
            windows.append(dict(window_id=wid, t_start=t, t_end=t + WINDOW_NS, split=record['split']))
    if {w['split'] for w in windows} != {'train', 'val', 'test'}:
        raise ValueError('export needs train, val and test')
    return sorted(windows, key=lambda w: w['t_start'])


def prepare(args):
    config = json.loads(Path(args.config).read_text())
    windows = selected_windows(config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'events').mkdir()
    (out / 'sql').mkdir()
    (out / 'export_config.json').write_text(json.dumps(config, indent=2) + '\n')
    with (out / 'windows.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, ['window_id', 't_start', 't_end', 'split'])
        writer.writeheader()
        writer.writerows(windows)
    chosen = 'chosen(t0,t1) AS (VALUES ' + ','.join(f"({w['t_start']}::bigint,{w['t_end']}::bigint)" for w in windows) + ')'
    sql = f"""{HEADER}COPY (WITH {chosen}, {NODE_CTE}, touched AS (
 SELECT src_node AS h FROM event_table JOIN chosen ON timestamp_rec >= t0 AND timestamp_rec < t1
 UNION SELECT dst_node AS h FROM event_table JOIN chosen ON timestamp_rec >= t0 AND timestamp_rec < t1
)
SELECT node_uuid, node_type, path, cmd, src_addr, src_port, dst_addr, dst_port
FROM n JOIN touched ON touched.h = n.hash_id ORDER BY node_uuid
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE);\n"""
    (out / 'sql/nodes.sql').write_text(sql)
    for w in windows:
        # Multiplicity-preserving compression only. Min timestamp is a window-membership witness.
        sql = f"""{HEADER}COPY (WITH {NODE_CTE}, e AS (
 SELECT src_node, dst_node, operation, min(timestamp_rec) AS timestamp, count(*) AS count
 FROM event_table WHERE timestamp_rec >= {w['t_start']} AND timestamp_rec < {w['t_end']}
 GROUP BY src_node, dst_node, operation
)
SELECT s.node_uuid AS src_uuid, d.node_uuid AS dst_uuid, operation AS event_type, timestamp, count
FROM e JOIN n s ON s.hash_id=e.src_node JOIN n d ON d.hash_id=e.dst_node
ORDER BY s.node_uuid, d.node_uuid, operation
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE);\n"""
        (out / f"sql/{w['window_id']}.sql").write_text(sql)
    print(f'Prepared {len(windows)} windows; no database queries executed.')


def finalize(args):
    out = Path(args.out)
    if (out / 'manifest.json').exists():
        raise ValueError('refusing to replace an existing export manifest')
    gt = Path(args.gt)
    with (out / 'labels.csv').open('w', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(['node_uuid', 'label', 'label_source', 'attack_id'])
        for attack in ATTACKS:
            for row in read_gt(gt / f'node_{attack}.csv'):
                writer.writerow([row, 'malicious', 'orthrus', attack])
    files = sorted([out / 'nodes.csv', out / 'windows.csv', out / 'labels.csv',
                    *list((out / 'events').glob('*.csv'))])
    counts = {str(p.relative_to(out)): len(read_csv(p)) for p in files}
    events = {str(p.relative_to(out)): sum(int(r['count']) for r in read_csv(p))
              for p in sorted((out / 'events').glob('*.csv'))}
    config = json.loads((out / 'export_config.json').read_text())
    manifest = dict(schema_version=1, dataset='THEIA_E3', window_minutes=15,
        purpose=config['purpose'], timestamp_unit='nanoseconds', timezone='America/New_York',
        edge_direction='PIDSMaker_stored_information_flow',
        compression='(window,src,dst,operation) multiplicity; min timestamp; no sequence retained',
        dump_md5=args.dump_md5, repo_commit_base=args.commit,
        export_script_sha256=sha256(Path(__file__)),
        query_sha256={p.name: sha256(p) for p in sorted((out / 'sql').glob('*.sql'))},
        export_config=config, created_at=datetime.now(timezone.utc).isoformat(),
        row_counts=counts, event_counts=events,
        sha256={str(p.relative_to(out)): sha256(p) for p in files})
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    dataset = Dataset(out)
    # Check all edges, counts and endpoints before declaring success. Labels remain separate.
    totals = {}
    for split in ('train', 'val', 'test'):
        totals[split] = sum(w.event_count for w in dataset.iter_split(split))
        if not totals[split]:
            raise ValueError(f'export has no events in {split}')
    (out / 'validated.json').write_text(json.dumps(totals, indent=2) + '\n')
    print(json.dumps(totals))


def read_gt(path):
    with path.open(newline='') as handle:
        return sorted({row[0].strip() for row in csv.reader(handle) if row})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare')
    p.add_argument('--config', required=True)
    p.add_argument('--out', required=True)
    p = sub.add_parser('finalize')
    p.add_argument('--out', required=True)
    p.add_argument('--gt', required=True, help='read-only Orthrus/E3-THEIA directory')
    p.add_argument('--dump-md5', required=True)
    p.add_argument('--commit', required=True)
    args = parser.parse_args()
    {'prepare': prepare, 'finalize': finalize}[args.command](args)


if __name__ == '__main__':
    main()
