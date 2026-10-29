"""Dependency-free, tie-aware binary metrics and benign-only calibration."""
import math
from collections import defaultdict


def threshold_from_benign(scores, quantile=0.99):
    values = sorted(scores)
    if not values or not 0 < quantile <= 1 or any(not math.isfinite(v) for v in values):
        raise ValueError('invalid benign calibration scores/quantile')
    # Empirical inverse CDF, with STRICT > at evaluation (ties do not inflate alerts).
    return values[max(0, math.ceil(quantile * len(values)) - 1)]


def binary_metrics(labels, scores, threshold):
    if not labels or len(labels) != len(scores):
        raise ValueError('labels and scores must be nonempty and aligned')
    if any(y not in (0, 1) for y in labels) or any(not math.isfinite(s) for s in scores):
        raise ValueError('invalid label or score')
    tp = sum(y == 1 and s > threshold for y, s in zip(labels, scores))
    fp = sum(y == 0 and s > threshold for y, s in zip(labels, scores))
    positives = sum(labels)
    negatives = len(labels) - positives
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / positives if positives else None
    f1 = 2 * tp / (2 * tp + fp + positives - tp) if positives else None
    groups = defaultdict(lambda: [0, 0])
    for y, score in zip(labels, scores):
        groups[score][0] += y
        groups[score][1] += 1 - y
    ap = 0.0
    found, seen = 0, 0
    for score in sorted(groups, reverse=True):
        pos, neg = groups[score]
        found += pos
        seen += pos + neg
        if positives:
            ap += (pos / positives) * (found / seen)
    return dict(n_nodes=len(labels), n_positive=positives, n_negative=negatives,
                tp=tp, fp=fp, fn=positives-tp, tn=negatives-fp,
                precision=precision, recall=recall, f1=f1,
                pr_auc=ap if positives else None,
                pr_auc_definition='average_precision_tie_grouped',
                apparent_false_positive_rate=fp / negatives if negatives else None)
