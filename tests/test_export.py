import argparse
import csv
import importlib.util
import os
import stat
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from helpers import fixture, write_csv
from engr501.data import Dataset, read_csv

from engr501 import export

# Stand-in for the `psql` client: answers each prepared query with canned CSV output, so the
# whole export_from_database() path (prepare, query, split, finalize) runs without a database.
FAKE_PSQL = '''#!/usr/bin/env python3
import re, sys
sql = open(sys.argv[sys.argv.index('-f') + 1]).read()
if 'node_uuid, node_type, path, cmd' in sql:
    print('node_uuid,node_type,path,cmd,src_addr,src_port,dst_addr,dst_port')
    print('f,file,/tmp/demo,,,,,')
    print('p,subject,/usr/bin/demo,demo --safe,,,,')
else:
    t0, t1 = map(int, re.search(r'timestamp_rec >= (\\d+) AND timestamp_rec < (\\d+)', sql).groups())
    print('window_id,src_uuid,dst_uuid,event_type,timestamp,count')
    for t in range(t0, t1, 900_000_000_000):
        print(f'{t // 900_000_000_000},f,p,EVENT_READ,{t + 5},3')
'''


class ExportTests(unittest.TestCase):
    def config(self):
        return dict(dataset='THEIA_E3', purpose='synthetic_unit_fixture', window_minutes=15, ranges=[
            dict(split='train', start='2018-04-04T00:00:00-04:00', end='2018-04-04T00:30:00-04:00'),
            dict(split='val', start='2018-04-09T09:00:00-04:00', end='2018-04-09T09:15:00-04:00'),
            dict(split='test', start='2018-04-10T14:30:00-04:00', end='2018-04-10T14:45:00-04:00')])

    def test_export_prepare_and_finalize_without_db(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            config = root / 'config.json'
            config.write_text(json.dumps(self.config()))
            out = root / 'export'
            export.prepare(argparse.Namespace(config=str(config), out=str(out)))
            for sql in (out / 'sql').glob('*.sql'):
                text = sql.read_text()
                self.assertIn('default_transaction_read_only=on', text)
                self.assertIn('TO STDOUT', text)
                for mutation in ('INSERT ', 'UPDATE ', 'DELETE ', 'CREATE ', 'ALTER ', 'DROP '):
                    self.assertNotIn(mutation, text.upper())
            raw = fixture(root / 'fixture')
            # Execute the generated SELECTs on a tiny raw-event fixture. SQLite is used
            # only as a local semantic check; PostgreSQL COPY/SET still need Slurm validation.
            db = sqlite3.connect(':memory:')
            self.addCleanup(db.close)
            db.execute('CREATE TABLE subject_node_table (hash_id, node_uuid, path, cmd)')
            db.execute('CREATE TABLE file_node_table (hash_id, node_uuid, path)')
            db.execute('CREATE TABLE netflow_node_table (hash_id, node_uuid, src_addr, src_port, dst_addr, dst_port)')
            db.execute('CREATE TABLE event_table (src_node, dst_node, operation, timestamp_rec)')
            for row in read_csv(raw / 'nodes.csv'):
                u = row['node_uuid']
                if row['node_type'] == 'subject':
                    db.execute('INSERT INTO subject_node_table VALUES (?,?,?,?)', (u,u,row['path'],row['cmd']))
                elif row['node_type'] == 'file':
                    db.execute('INSERT INTO file_node_table VALUES (?,?,?)', (u,u,row['path']))
                else:
                    db.execute('INSERT INTO netflow_node_table VALUES (?,?,?,?,?,?)', (u,u,'local','ephemeral',row['dst_addr'],row['dst_port']))
            for csv_path in (raw / 'events').glob('*.csv'):
                for row in read_csv(csv_path):
                    for i in range(int(row['count'])):
                        db.execute('INSERT INTO event_table VALUES (?,?,?,?)',
                            (row['src_uuid'],row['dst_uuid'],row['event_type'],int(row['timestamp'])+i))
            for sql in (out / 'sql').glob('*.sql'):
                text = sql.read_text()
                query = text.split('COPY (', 1)[1].rsplit(') TO STDOUT', 1)[0]
                query = query.replace('::text', '').replace('::bigint', '')
                cursor = db.execute(query)
                columns = [d[0] for d in cursor.description]
                destination = out / 'nodes.csv' if sql.stem == 'nodes' else out / f'raw/{sql.stem}.csv'
                with destination.open('w', newline='') as handle:  # PostgreSQL COPY CSV style: LF
                    writer = csv.writer(handle, lineterminator='\n')
                    writer.writerow(columns)
                    writer.writerows(cursor)
            self.assertEqual(len(list((out / 'sql').glob('range_*.sql'))), 3)
            export.split(argparse.Namespace(out=str(out)))
            # Same per-window rows and order as the fixture's per-window files.
            for window in read_csv(out / 'windows.csv'):
                got = read_csv(out / f"events/{window['window_id']}.csv")
                self.assertEqual(len(got), len(read_csv(raw / f"events/{window['window_id']}.csv")))
                keys = [(r['src_uuid'], r['dst_uuid'], r['event_type']) for r in got]
                self.assertEqual(keys, sorted(keys))
            gt = root / 'gt'
            gt.mkdir()
            for attack in export.ATTACKS:
                (gt / f'node_{attack}.csv').write_text('p,unused,0\n')
            export.finalize(argparse.Namespace(out=str(out), gt=str(gt), dump_md5='synthetic', commit='unit_test'))
            dataset = Dataset(out)
            self.assertEqual(sum(w.event_count for w in dataset.iter_split('train')), 10)
            self.assertEqual(sum(w.event_count for w in dataset.iter_split('test')), 4)

    def test_contiguous_ranges_and_split_rejects_bad_rows(self):
        windows = export.selected_windows(dict(self.config(), ranges=[
            dict(split='train', start='2018-04-04T00:00:00-04:00', end='2018-04-04T01:00:00-04:00'),
            dict(split='val', start='2018-04-09T09:00:00-04:00', end='2018-04-09T09:30:00-04:00'),
            dict(split='test', start='2018-04-12T23:45:00-04:00', end='2018-04-13T00:15:00-04:00')]))
        ranges = export.contiguous_ranges(windows)
        self.assertEqual([(r['split'], (r['t_end'] - r['t_start']) // export.WINDOW_NS) for r in ranges],
                         [('train', 4), ('val', 2), ('test', 2)])
        with tempfile.TemporaryDirectory() as name:
            config = Path(name) / 'c.json'
            config.write_text(json.dumps(self.config()))
            out = Path(name) / 'x'
            export.prepare(argparse.Namespace(config=str(config), out=str(out)))
            w = read_csv(out / 'windows.csv')[0]
            header = 'window_id,' + export.EVENT_HEADER
            raw = out / 'raw/range_00_train.csv'
            # Timestamp outside the window it is labelled with.
            raw.write_text(header + f"{w['window_id']},a,b,EVENT_READ,{w['t_end']},1\n")
            with self.assertRaises(ValueError):
                export.split(argparse.Namespace(out=str(out)))
            for path in (out / 'events').glob('*.csv'):
                path.unlink()
            raw.write_text(header + f'{w["window_id"]},"a,b",c,EVENT_READ,{w["t_start"]},1\n')
            with self.assertRaises(ValueError):
                export.split(argparse.Namespace(out=str(out)))
            for path in (out / 'events').glob('*.csv'):
                path.unlink()
            raw.write_text(header)
            export.split(argparse.Namespace(out=str(out)))
            self.assertEqual((out / f"events/{w['window_id']}.csv").read_text(), export.EVENT_HEADER)

    def test_config_rejects_wrong_split_and_overlaps(self):
        config = self.config()
        config['ranges'][0]['split'] = 'test'
        with self.assertRaises(ValueError):
            export.selected_windows(config)
        config = self.config()
        config['ranges'].append(config['ranges'][0])
        with self.assertRaises(ValueError):
            export.selected_windows(config)


class ExportFromDatabaseTests(unittest.TestCase):
    def test_export_from_database_with_stand_in_psql(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            psql = tmp / 'psql'
            psql.write_text(FAKE_PSQL)
            psql.chmod(psql.stat().st_mode | stat.S_IEXEC)
            gt = tmp / 'gt'
            gt.mkdir()
            (gt / 'node_Firefox_Backdoor_Drakon_In_Memory.csv').write_text('p\n')
            (gt / 'node_Browser_Extension_Drakon_Dropper.csv').write_text('f\n')
            config = tmp / 'export.json'
            config.write_text(json.dumps(ExportTests.config(None)))
            out = export.export_from_database(tmp / 'out', [str(psql)], gt, config=config, log=lambda *_: None)
            dataset = Dataset(out)  # full schema/checksum validation of the result
            self.assertEqual(sum(w.event_count for w in dataset.iter_split('train')), 6)
            self.assertFalse((out / 'raw').exists())
            self.assertEqual(len((out / 'raw_ranges.sha256').read_text().splitlines()), 3)
            self.assertEqual(len(read_csv(out / 'labels.csv')), 2)

