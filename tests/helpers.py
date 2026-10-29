import csv
import json
from datetime import datetime
from pathlib import Path
from engr501.data import sha256, WINDOW_NS


def write_csv(path, columns, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        writer.writerows(rows)


def fixture(root):
    root = Path(root)
    nodes = [dict(node_uuid='p', node_type='subject', path='/usr/bin/demo', cmd='demo --safe'),
             dict(node_uuid='f', node_type='file', path='/tmp/demo'),
             dict(node_uuid='n', node_type='netflow', dst_addr='1.2.3.4', dst_port='80')]
    write_csv(root / 'nodes.csv', ['node_uuid', 'node_type', 'path', 'cmd', 'dst_addr', 'dst_port'], nodes)
    specs = [('train', '2018-04-04T00:00:00-04:00', [('f', 'p', 'EVENT_READ', 3), ('p', 'n', 'EVENT_SENDTO', 2)]),
             ('train', '2018-04-04T00:15:00-04:00', [('p', 'f', 'EVENT_WRITE', 4), ('n', 'p', 'EVENT_RECVFROM', 1)]),
             ('val', '2018-04-09T09:00:00-04:00', [('p', 'f', 'EVENT_WRITE', 1), ('f', 'p', 'EVENT_OPEN', 2)]),
             ('test', '2018-04-10T14:30:00-04:00', [('p', 'f', 'EVENT_WRITE', 3), ('p', 'n', 'EVENT_CONNECT', 1)])]
    windows = []
    for split, date, edges in specs:
        start = int(datetime.fromisoformat(date).timestamp()) * 1_000_000_000
        wid = str(start // WINDOW_NS)
        windows.append(dict(window_id=wid, t_start=start, t_end=start + WINDOW_NS, split=split))
        write_csv(root / f'events/{wid}.csv', ['src_uuid', 'dst_uuid', 'event_type', 'timestamp', 'count'],
            [dict(src_uuid=s, dst_uuid=d, event_type=op, timestamp=start + 1, count=n) for s, d, op, n in edges])
    write_csv(root / 'windows.csv', ['window_id', 't_start', 't_end', 'split'], windows)
    write_csv(root / 'labels.csv', ['node_uuid', 'label', 'label_source', 'attack_id'],
              [dict(node_uuid='p', label='malicious', label_source='orthrus', attack_id='fixture')])
    manifest = dict(schema_version=1, dataset='THEIA_E3', window_minutes=15, purpose='synthetic_unit_fixture',
                    sha256={str(p.relative_to(root)): sha256(p) for p in root.rglob('*.csv')})
    (root / 'manifest.json').write_text(json.dumps(manifest))
    return root


def rehash(root, relative):
    path = Path(root) / 'manifest.json'
    manifest = json.loads(path.read_text())
    manifest['sha256'][relative] = sha256(Path(root) / relative)
    path.write_text(json.dumps(manifest))
