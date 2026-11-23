"""Read-only THEIA_E3 export from the PIDSMaker PostgreSQL database into hashed per-window CSVs.

Steps: prepare (write windows.csv and the read-only SQL: one scan per contiguous range), run the
queries with any `psql` command that can reach the database (run_queries), split the range output
byte-exactly into events/<window_id>.csv, finalize (Orthrus labels, hashes, manifest, full loader
validation). export_from_database() does all of it; the database itself is the reader's own setup.
Python stdlib only (plus the `psql` client).
CLI (used by cluster/export.sbatch): python -m engr501.export {prepare,split,finalize} ...
"""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .data import WINDOW_NS, calendar_split, read_csv, sha256, Dataset

ROOT = Path(__file__).resolve().parents[2]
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


def contiguous_ranges(windows):
    """Merge adjacent same-split windows into the fewest [t_start, t_end) scans."""
    ranges = []
    for w in windows:
        if ranges and ranges[-1]['t_end'] == w['t_start'] and ranges[-1]['split'] == w['split']:
            ranges[-1]['t_end'] = w['t_end']
        else:
            ranges.append(dict(t_start=w['t_start'], t_end=w['t_end'], split=w['split']))
    for i, r in enumerate(ranges):
        r['name'] = f"range_{i:02d}_{r['split']}"
    return ranges


def prepare(args):
    config = json.loads(Path(args.config).read_text())
    windows = selected_windows(config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'events').mkdir()
    (out / 'sql').mkdir()
    (out / 'raw').mkdir()
    (out / 'export_config.json').write_text(json.dumps(config, indent=2) + '\n')
    with (out / 'windows.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, ['window_id', 't_start', 't_end', 'split'])
        writer.writeheader()
        writer.writerows(windows)
    ranges = contiguous_ranges(windows)
    chosen = 'chosen(t0,t1) AS (VALUES ' + ','.join(f"({r['t_start']}::bigint,{r['t_end']}::bigint)" for r in ranges) + ')'
    sql = f"""{HEADER}COPY (WITH {chosen}, {NODE_CTE}, touched AS (
 SELECT src_node AS h FROM event_table JOIN chosen ON timestamp_rec >= t0 AND timestamp_rec < t1
 UNION SELECT dst_node AS h FROM event_table JOIN chosen ON timestamp_rec >= t0 AND timestamp_rec < t1
)
SELECT node_uuid, node_type, path, cmd, src_addr, src_port, dst_addr, dst_port
FROM n JOIN touched ON touched.h = n.hash_id ORDER BY node_uuid
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE);\n"""
    (out / 'sql/nodes.sql').write_text(sql)
    for r in ranges:
        # One scan per contiguous range (not per window). Rows are bucketed into aligned
        # 15-minute windows (timestamp_rec is BIGINT ns, so / is integer division) and keep
        # the per-window multiplicity-preserving compression and ORDER BY of schema v1.
        # `split` then writes the per-window CSVs byte-for-byte as before.
        # Min timestamp is a window-membership witness.
        sql = f"""{HEADER}COPY (WITH {NODE_CTE}, e AS (
 SELECT timestamp_rec / {WINDOW_NS}::bigint AS window_id, src_node, dst_node, operation,
        min(timestamp_rec) AS timestamp, count(*) AS count
 FROM event_table WHERE timestamp_rec >= {r['t_start']} AND timestamp_rec < {r['t_end']}
 GROUP BY 1, src_node, dst_node, operation
)
SELECT e.window_id, s.node_uuid AS src_uuid, d.node_uuid AS dst_uuid, operation AS event_type, timestamp, count
FROM e JOIN n s ON s.hash_id=e.src_node JOIN n d ON d.hash_id=e.dst_node
ORDER BY e.window_id, s.node_uuid, d.node_uuid, operation
) TO STDOUT WITH (FORMAT CSV, HEADER TRUE);\n"""
        (out / f"sql/{r['name']}.sql").write_text(sql)
    print(f'Prepared {len(windows)} windows in {len(ranges)} range queries; no database queries executed.')


EVENT_HEADER = 'src_uuid,dst_uuid,event_type,timestamp,count\n'


def split(args):
    """Split range-query output (raw/<range>.csv) into events/<window_id>.csv.

    Text-level split keeps PostgreSQL's CSV bytes; fields are UUIDs, operation names
    and integers, so no quoted commas/newlines can occur (checked). Every selected
    window gets a file, header-only when it has no events, exactly like per-window COPY.
    """
    out = Path(args.out)
    windows = {w['window_id']: w for w in read_csv(out / 'windows.csv')}
    expected_header = 'window_id,' + EVENT_HEADER
    handles = {}
    rows = 0
    try:
        for raw in sorted((out / 'raw').glob('range_*.csv')):
            with raw.open(newline='') as source:
                if source.readline() != expected_header:
                    raise ValueError(f'unexpected header in {raw.name}')
                previous = None
                for line in source:
                    wid, rest = line.split(',', 1)
                    if '"' in line or rest.count(',') != 4 or not line.endswith('\n'):
                        raise ValueError(f'unexpected CSV quoting/shape in {raw.name}')
                    if wid not in windows:
                        raise ValueError(f'row for unselected window {wid} in {raw.name}')
                    ts = int(rest.rsplit(',', 2)[1])
                    if not int(windows[wid]['t_start']) <= ts < int(windows[wid]['t_end']):
                        raise ValueError('row timestamp outside its window')
                    if previous is not None and int(wid) < int(previous):
                        raise ValueError('range output not ordered by window')
                    if wid != previous:
                        if wid in handles:
                            raise ValueError(f'window {wid} appears in two ranges')
                        handles[wid] = (out / f'events/{wid}.csv').open('x', newline='')
                        handles[wid].write(EVENT_HEADER)
                        previous = wid
                    handles[wid].write(rest)
                    rows += 1
    finally:
        for handle in handles.values():
            handle.close()
    for wid in windows:
        if wid not in handles:
            (out / f'events/{wid}.csv').write_text(EVENT_HEADER)
    print(json.dumps(dict(windows=len(windows), nonempty_windows=len(handles), rows=rows)))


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
        query_layout='one scan per contiguous range, split into per-window CSVs',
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


def run_queries(out, psql, log=print):
    """Run the prepared queries with `psql` (a list, e.g. ['psql', '-d', 'theia_e3'] or with a URI).

    Writes nodes.csv and raw/range_*.csv exactly as PostgreSQL's COPY TO STDOUT emits them."""
    out = Path(out)
    jobs = [(out / 'sql/nodes.sql', out / 'nodes.csv')]
    jobs += [(q, out / 'raw' / f'{q.stem}.csv') for q in sorted((out / 'sql').glob('range_*.sql'))]
    for sql, target in jobs:
        with target.open('wb') as handle:
            subprocess.run([*psql, '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', str(sql)], stdout=handle, check=True)
        log(f'query {sql.name}: {sum(1 for _ in target.open("rb")) - 1:,} rows')


def export_from_database(out, psql, gt_dir, config=ROOT / 'configs/export_core.json', dump_md5='not_recorded',
                         commit='not_recorded', log=print):
    """Full export into the new directory `out`: prepare, query, split, finalize, then drop the raw
    range files (they duplicate events/) after recording their SHA-256 in raw_ranges.sha256."""
    out = Path(out)
    prepare(argparse.Namespace(config=str(config), out=str(out)))
    run_queries(out, psql, log)
    split(argparse.Namespace(out=str(out)))
    finalize(argparse.Namespace(out=str(out), gt=str(gt_dir), dump_md5=dump_md5, commit=commit))
    raws = sorted((out / 'raw').glob('*.csv'))
    (out / 'raw_ranges.sha256').write_text(''.join(
        f'{hashlib.sha256(p.read_bytes()).hexdigest()}  raw/{p.name}\n' for p in raws))
    for p in raws:
        p.unlink()
    (out / 'raw').rmdir()
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare')
    p.add_argument('--config', required=True)
    p.add_argument('--out', required=True)
    p = sub.add_parser('split')
    p.add_argument('--out', required=True)
    p = sub.add_parser('finalize')
    p.add_argument('--out', required=True)
    p.add_argument('--gt', required=True, help='read-only Orthrus/E3-THEIA directory')
    p.add_argument('--dump-md5', required=True)
    p.add_argument('--commit', required=True)
    args = parser.parse_args()
    {'prepare': prepare, 'split': split, 'finalize': finalize}[args.command](args)


if __name__ == '__main__':
    main()
