"""Emit a SQL CTE `gt(version, attack, uuid)` from the THEIA_E3 ground-truth files.

Reads the three ground-truth versions shipped with PIDSMaker (read-only) and writes
`WITH gt(version, attack, uuid) AS (VALUES ...)` to stdout. GT queries are appended
directly after it, so they must start with `, <next_cte> AS (...)` or `SELECT`.

    python3 -I make_gt_cte.py /path/to/PIDSMaker/Ground_Truth > gt_cte.sql
"""

import csv
import re
import sys
from pathlib import Path

ATTACKS = ["Firefox_Backdoor_Drakon_In_Memory", "Browser_Extension_Drakon_Dropper"]
UUID_RE = re.compile(r"^[0-9A-Fa-f-]{36}$")


def rows(gt_root):
    for version in ["orthrus", "reapr"]:
        for attack in ATTACKS:
            path = gt_root / version / "E3-THEIA" / f"node_{attack}.csv"
            with open(path, newline="") as f:
                for rec in csv.reader(f):
                    if rec:
                        yield version, attack, rec[0].strip()
    # ThreaTrace ships one flat UUID list without per-attack attribution.
    with open(gt_root / "threatrace" / "E3-THEIA" / "ground_truth.txt") as f:
        for line in f:
            if line.strip():
                yield "threatrace", "all", line.strip()


def main():
    gt_root = Path(sys.argv[1])
    values = []
    for version, attack, uuid in sorted(set(rows(gt_root))):
        if not UUID_RE.match(uuid):
            sys.exit(f"unexpected uuid format: {uuid!r} ({version}/{attack})")
        values.append(f"('{version}','{attack}','{uuid}')")
    print("WITH gt(version, attack, uuid) AS (VALUES")
    print(",\n".join(values))
    print(")")
    print(f"-- {len(values)} (version, attack, uuid) rows", file=sys.stderr)


if __name__ == "__main__":
    main()
