"""Write a small, deterministic SYNTHETIC export in the THEIA_E3 CSV schema (v1).

FUNCTIONAL DEMONSTRATION DATA ONLY. Nothing here comes from DARPA TC / THEIA_E3: the
nodes, events and attack are invented so that the full pipeline (loading, features,
graphs, training, calibration, evaluation, plots) can run on a laptop CPU without
PostgreSQL, Sockeye or the original dataset. Metrics computed on it are NOT benchmark
results.

The files match the real export exactly in layout and validation rules (see
docs/REPRODUCIBILITY.md, "Export schema"): `manifest.json` (schema_version 1; `dataset`
is the schema identifier the loader requires, `purpose`/`synthetic` mark the origin),
`nodes.csv`, `windows.csv`, `events/<window_id>.csv` and `labels.csv`. Window dates sit
inside the frozen THEIA_E3 calendar split (train 04-03..04-05, val 04-09, test 04-10/12)
because the loader enforces that split.

Same `--seed` => byte-identical files and manifest. Stdlib only.
Usage: make_synthetic_export(out, seed=0) or python -m engr501.synthetic --out DIR [--seed 0]
"""
import argparse
import csv
import json
import random
import sys
from datetime import datetime
from pathlib import Path

from .data import WINDOW_NS, calendar_split, sha256

SCHEMA = dict(
    nodes=['node_uuid', 'node_type', 'path', 'cmd', 'src_addr', 'src_port', 'dst_addr', 'dst_port'],
    windows=['window_id', 't_start', 't_end', 'split'],
    events=['src_uuid', 'dst_uuid', 'event_type', 'timestamp', 'count'],
    labels=['node_uuid', 'label', 'label_source', 'attack_id'],
)
# (split, local start, number of 15-minute windows). One val/test window is left empty on
# purpose: real exports keep empty windows as header-only files and the loader skips them.
RANGES = [('train', '2018-04-03T09:00:00-04:00', 8), ('train', '2018-04-04T13:00:00-04:00', 6),
          ('train', '2018-04-05T10:00:00-04:00', 4), ('val', '2018-04-09T10:00:00-04:00', 5),
          ('test', '2018-04-10T10:00:00-04:00', 4), ('test', '2018-04-12T14:00:00-04:00', 4)]
ATTACK_WINDOWS = (('2018-04-10T10:30:00-04:00', 'synthetic_implant_a'),
                  ('2018-04-12T14:15:00-04:00', 'synthetic_implant_b'))
LOCAL = '10.0.2.15'
# Benign process kinds: (executable, command, behaviour = [(operation, partner pool, mean events)]).
PROGRAMS = [
    ('/usr/sbin/sshd', 'sshd -D', [('EVENT_RECVFROM', 'net_ssh', 6), ('EVENT_SENDTO', 'net_ssh', 6),
                                   ('EVENT_READ', 'etc', 2), ('EVENT_CLONE', 'self', 1)]),
    ('/bin/bash', 'bash -l', [('EVENT_READ', 'home', 4), ('EVENT_WRITE', 'home', 2), ('EVENT_EXECUTE', 'bin', 1),
                              ('EVENT_CLONE', 'self', 1), ('EVENT_OPEN', 'home', 3)]),
    ('/usr/bin/firefox', 'firefox', [('EVENT_SENDTO', 'net_web', 10), ('EVENT_RECVFROM', 'net_web', 12),
                                     ('EVENT_READ', 'cache', 5), ('EVENT_WRITE', 'cache', 5),
                                     ('EVENT_READ_SOCKET_PARAMS', 'net_web', 2), ('EVENT_CONNECT', 'net_web', 1)]),
    ('/usr/sbin/cron', 'cron -f', [('EVENT_READ', 'etc', 2), ('EVENT_CLONE', 'self', 1), ('EVENT_EXECUTE', 'bin', 1)]),
    ('/usr/bin/python3', 'python3 backup.py', [('EVENT_READ', 'home', 8), ('EVENT_WRITE', 'backup', 6),
                                               ('EVENT_OPEN', 'home', 4), ('EVENT_UNLINK', 'tmp', 1)]),
    ('/usr/lib/systemd/systemd-resolved', 'systemd-resolved', [('EVENT_SENDTO', 'net_dns', 4),
                                                               ('EVENT_RECVFROM', 'net_dns', 4),
                                                               ('EVENT_WRITE_SOCKET_PARAMS', 'net_dns', 1)]),
]
FILES = dict(etc=['/etc/passwd', '/etc/hosts', '/etc/ssh/sshd_config', '/etc/crontab', '/etc/resolv.conf'],
             home=[f'/home/user/doc{i}.txt' for i in range(12)] + ['/home/user/.bashrc'],
             cache=[f'/home/user/.mozilla/cache/entry{i}' for i in range(16)],
             backup=[f'/var/backups/archive{i}.tar' for i in range(4)],
             tmp=[f'/tmp/tmp{i}' for i in range(6)],
             bin=['/bin/ls', '/bin/cat', '/usr/bin/grep', '/usr/bin/find'])
NETS = dict(net_ssh=[('10.0.2.2', '22')], net_dns=[('10.0.2.3', '53')],
            net_web=[(f'93.184.216.{i}', p) for i in range(1, 5) for p in ('80', '443')])
OUTGOING = {'EVENT_WRITE', 'EVENT_SENDTO', 'EVENT_EXECUTE', 'EVENT_CONNECT', 'EVENT_UNLINK', 'EVENT_CLONE',
            'EVENT_WRITE_SOCKET_PARAMS', 'EVENT_OPEN'}


def uuid(rng):
    return '{:08X}-{:04X}-{:04X}-{:04X}-{:012X}'.format(*(rng.getrandbits(b) for b in (32, 16, 16, 16, 48)))


def to_ns(text):
    return int(datetime.fromisoformat(text).timestamp()) * 1_000_000_000


def build(seed, scale):
    rng = random.Random(seed)
    nodes, processes = [], []

    def add(kind, **fields):
        record = dict.fromkeys(SCHEMA['nodes'], '')
        record.update(node_uuid=uuid(rng), node_type=kind, **fields)
        nodes.append(record)
        return record['node_uuid']

    pools = {name: [add('file', path=p) for p in paths] for name, paths in FILES.items()}
    for name, endpoints in NETS.items():
        pools[name] = [add('netflow', src_addr=LOCAL, src_port=str(40000 + i), dst_addr=a, dst_port=p)
                       for i, (a, p) in enumerate(endpoints * 2)]
    for path, cmd, behaviour in PROGRAMS:
        for _ in range(3 * scale):
            processes.append((add('subject', path=path, cmd=cmd), behaviour))
    # Attack entities exist only in test windows (labelled malicious).
    attack = dict(implant_file=add('file', path='/tmp/.cache/gtcache'),
                  implant=add('subject', path='/tmp/.cache/gtcache', cmd='/tmp/.cache/gtcache -c 203.0.113.66'),
                  c2=add('netflow', src_addr=LOCAL, src_port='51515', dst_addr='203.0.113.66', dst_port='4444'),
                  secret=add('file', path='/home/user/.ssh/id_rsa'))
    firefox = [u for u, b in processes if b is PROGRAMS[2][2]][0]

    windows, events = [], {}
    for split, start, count in RANGES:
        for k in range(count):
            t0 = to_ns(start) + k * WINDOW_NS
            wid = str(t0 // WINDOW_NS)
            if calendar_split(t0) != split:
                raise AssertionError('synthetic window outside frozen split')
            windows.append(dict(window_id=wid, t_start=t0, t_end=t0 + WINDOW_NS, split=split))
            groups = {}
            empty = (split, k) in (('val', 4), ('test', 3))
            if not empty:
                for proc, behaviour in processes:
                    if rng.random() < 0.25:  # processes are not active in every window
                        continue
                    for op, pool, mean in behaviour:
                        n = max(0, int(rng.gauss(mean, mean / 2) + 0.5))
                        for _ in range(n):
                            other = proc if pool == 'self' else rng.choice(pools[pool])
                            # Stored information-flow direction: data flows to the reader.
                            pair = (proc, other) if op in OUTGOING else (other, proc)
                            ts = t0 + rng.randrange(WINDOW_NS)
                            key = (*pair, op)
                            first, c = groups.get(key, (ts, 0))
                            groups[key] = (min(first, ts), c + 1)
                for when, _ in ATTACK_WINDOWS:
                    if to_ns(when) == t0:
                        a = attack
                        for key, c in [((firefox, a['implant_file'], 'EVENT_WRITE'), 3),
                                       ((firefox, a['implant'], 'EVENT_CLONE'), 1),
                                       ((a['implant'], a['implant_file'], 'EVENT_EXECUTE'), 1),
                                       ((a['implant'], a['c2'], 'EVENT_CONNECT'), 1),
                                       ((a['implant'], a['c2'], 'EVENT_SENDTO'), 40),
                                       ((a['c2'], a['implant'], 'EVENT_RECVFROM'), 25),
                                       ((a['secret'], a['implant'], 'EVENT_READ'), 6),
                                       ((a['implant'], a['secret'], 'EVENT_MODIFY_FILE_ATTRIBUTES'), 1)]:
                            groups[key] = (t0 + rng.randrange(WINDOW_NS), c)
            events[wid] = groups
    labels = [dict(node_uuid=attack[k], label='malicious', label_source='orthrus', attack_id=aid)
              for k in ('implant', 'implant_file', 'c2') for _, aid in ATTACK_WINDOWS[:1]]
    return nodes, windows, events, labels


def write_csv(path, columns, rows):
    with path.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, columns, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def make_synthetic_export(out, seed=0, scale=1):
    """Write the synthetic export into the new directory `out`; returns a small summary dict."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'events').mkdir()
    nodes, windows, events, labels = build(seed, scale)
    write_csv(out / 'nodes.csv', SCHEMA['nodes'], sorted(nodes, key=lambda r: r['node_uuid']))
    write_csv(out / 'windows.csv', SCHEMA['windows'], windows)
    for wid, groups in events.items():
        rows = [dict(src_uuid=s, dst_uuid=d, event_type=op, timestamp=ts, count=c)
                for (s, d, op), (ts, c) in sorted(groups.items())]
        write_csv(out / f'events/{wid}.csv', SCHEMA['events'], rows)
    write_csv(out / 'labels.csv', SCHEMA['labels'], labels)
    files = sorted(p for p in out.rglob('*.csv'))
    manifest = dict(schema_version=1, dataset='THEIA_E3', window_minutes=15, purpose='synthetic_functional_demo',
                    synthetic=True, generator='engr501.synthetic', generator_seed=seed,
                    scale=scale, note='SYNTHETIC DATA: functional demonstration only, not THEIA_E3 events',
                    timestamp_unit='nanoseconds', timezone='America/New_York',
                    event_counts={str(p.relative_to(out)): sum(int(r['count']) for r in csv.DictReader(p.open()))
                                  for p in sorted((out / 'events').glob('*.csv'))},
                    sha256={str(p.relative_to(out)): sha256(p) for p in files})
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    (out / 'README.txt').write_text('SYNTHETIC functional-demonstration export generated by '
                                    f'engr501.synthetic (seed {seed}). Not THEIA_E3 data.\n')
    return dict(out=str(out), nodes=len(nodes), windows=len(windows),
                events=sum(manifest['event_counts'].values()), positives=len(labels))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', required=True, help='new directory (must not exist)')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--scale', type=int, default=1, help='processes per program = 3*scale')
    args = parser.parse_args()
    print(json.dumps(make_synthetic_export(args.out, args.seed, args.scale)))


if __name__ == '__main__':
    main()
