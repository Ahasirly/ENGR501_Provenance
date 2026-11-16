"""Strict CSV loader; ground truth is deliberately outside this module."""
import csv
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

OPERATIONS = tuple(sorted('EVENT_RECVFROM EVENT_READ EVENT_OPEN EVENT_READ_SOCKET_PARAMS '
    'EVENT_WRITE EVENT_RECVMSG EVENT_SENDMSG EVENT_SENDTO EVENT_CONNECT EVENT_UNLINK '
    'EVENT_CLONE EVENT_WRITE_SOCKET_PARAMS EVENT_EXECUTE EVENT_MODIFY_FILE_ATTRIBUTES EVENT_BOOT'.split()))
ET = ZoneInfo('America/New_York')
WINDOW_NS = 900_000_000_000


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path):
    with Path(path).open(newline='') as handle:
        return list(csv.DictReader(handle))


def calendar_split(timestamp_ns):
    day = datetime.fromtimestamp(timestamp_ns // 1_000_000_000, ET).date().isoformat()
    if '2018-04-02' <= day <= '2018-04-08':
        return 'train'
    if day == '2018-04-09':
        return 'val'
    if day in ('2018-04-10', '2018-04-12', '2018-04-13'):
        return 'test'
    raise ValueError(f'date outside frozen split: {day}')


@dataclass
class Window:
    window_id: str
    split: str
    uuids: list
    nodes: list
    # Each row is an operation-labelled directed pair with event multiplicity.
    edges: list

    @property
    def event_count(self):
        return sum(edge[3] for edge in self.edges)


class Dataset:
    def __init__(self, root):
        self.root = Path(root).resolve()
        manifest_path = self.root / 'manifest.json'
        self.manifest = json.loads(manifest_path.read_text())
        if self.manifest.get('schema_version') != 1:
            raise ValueError('expected CSV export schema_version=1')
        if self.manifest.get('dataset') != 'THEIA_E3' or self.manifest.get('window_minutes') != 15:
            raise ValueError('only THEIA_E3, 15-minute windows are supported')
        self.manifest_hash = sha256(manifest_path)
        self.hashes = self.manifest['sha256']
        self._verify('nodes.csv')
        self._verify('windows.csv')
        records = read_csv(self.root / 'nodes.csv')
        self.nodes = {r['node_uuid']: r for r in records}
        if len(records) != len(self.nodes):
            raise ValueError('duplicate node UUID')
        self.windows = read_csv(self.root / 'windows.csv')
        ids = set()
        for window in self.windows:
            wid = window['window_id']
            start, end = int(window['t_start']), int(window['t_end'])
            if wid in ids or not wid.isdigit() or int(wid) != start // WINDOW_NS:
                raise ValueError('duplicate/invalid window ID')
            ids.add(wid)
            if start % WINDOW_NS or end - start != WINDOW_NS:
                raise ValueError('windows must be aligned and exactly 15 minutes')
            if window['split'] != calendar_split(start) or calendar_split(end - 1) != window['split']:
                raise ValueError('window crosses or violates calendar split')
        self.windows.sort(key=lambda w: int(w['t_start']))
        if any(int(a['t_end']) > int(b['t_start']) for a, b in zip(self.windows, self.windows[1:])):
            raise ValueError('overlapping windows')

    def _verify(self, relative):
        if relative not in self.hashes or sha256(self.root / relative) != self.hashes[relative]:
            raise ValueError(f'checksum missing/mismatch: {relative}')

    def iter_split(self, split):
        for record in self.windows:
            if record['split'] != split:
                continue
            relative = f"events/{record['window_id']}.csv"
            self._verify(relative)
            counts = Counter()
            first_seen = {}
            for row in read_csv(self.root / relative):
                ts = int(row['timestamp'])
                if not int(record['t_start']) <= ts < int(record['t_end']):
                    raise ValueError('event timestamp outside its window')
                if row['event_type'] not in OPERATIONS:
                    raise ValueError(f"unknown operation {row['event_type']}")
                count = int(row['count'])
                if count < 1:
                    raise ValueError('event count must be positive')
                key = (row['src_uuid'], row['dst_uuid'], row['event_type'])
                counts[key] += count
                first_seen[key] = min(first_seen.get(key, ts), ts)
            if not counts:
                continue  # Explicit empty files remain recorded in the export manifest.
            uuids = sorted({u for src, dst, _ in counts for u in (src, dst)})
            index = {u: i for i, u in enumerate(uuids)}
            nodes = [self.nodes[u] for u in uuids]  # Fail on dangling endpoints.
            # Temporal order (earliest event of each group, ties by key), as in PIDSMaker's
            # contiguous edge batches. Loss sums and node max scores do not depend on order;
            # only the sequence of training updates does.
            ordered = sorted(counts, key=lambda k: (first_seen[k], k))
            edges = [(index[s], index[d], OPERATIONS.index(op), counts[(s, d, op)])
                     for s, d, op in ordered]
            yield Window(record['window_id'], split, uuids, nodes, edges)
