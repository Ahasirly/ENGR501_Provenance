#!/usr/bin/env python3
"""Summarize existing aggregates only; no DB, external packages, or raw data access."""
import csv
import math
from collections import Counter
from pathlib import Path


def summarize(root):
    def rows(name):
        with (root / name).open(newline="") as handle:
            return list(csv.DictReader(handle))

    print("Existing inspection 13772638: diversity evidence (aggregate outputs only)")
    hours = rows("05_events_per_hour.csv")
    for split, days in [("train", {"2018-04-03", "2018-04-04", "2018-04-05"}),
                        ("val", {"2018-04-09"})]:
        counts = [int(r["n"]) for r in hours if r["hour_et"][:10] in days]
        print(f"{split}: {sum(counts):,} events, {len(counts)} active hour bins; "
              f"largest hour {max(counts) / sum(counts):.2%} of split events")

    counts = Counter()
    for row in rows("04_edge_type_matrix.csv"):
        counts[row["operation"]] += int(row["n"])
    total = sum(counts.values())
    entropy = -sum(n / total * math.log2(n / total) for n in counts.values())
    print(f"GLOBAL (not benign-only): {len(counts)} event types; H={entropy:.4f} bits; "
          f"effective types={2 ** entropy:.2f}; top1={max(counts.values()) / total:.2%}; "
          f"top3={sum(sorted(counts.values(), reverse=True)[:3]) / total:.2%}")

    overlap = rows("21_split_overlap.csv")
    val = sum(int(r["n_nodes"]) for r in overlap if "val" in r["combo"].split("+"))
    unseen = sum(int(r["n_nodes"]) for r in overlap
                 if "val" in r["combo"].split("+") and "train" not in r["combo"].split("+"))
    print(f"Validation entities absent from train: {unseen:,}/{val:,} = {unseen / val:.2%}; "
          "this measures UUID novelty, NOT feature novelty")
    for day in ["2018-04-04", "2018-04-09"]:
        windows = rows(f"20_window_sizes_{day}_15m.csv")
        counts = sorted((int(r["n_events"]) for r in windows), reverse=True)
        print(f"{day}: {len(counts)} active 15-min windows; "
              f"top10 windows hold {sum(counts[:10]) / sum(counts):.2%} of daily events "
              "(temporal concentration, NOT workload concentration)")


if __name__ == "__main__":
    summarize(Path(__file__).resolve().parents[2] / "results/inspection/13772638")
