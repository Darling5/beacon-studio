"""Local-only comparison of paired meter-coordinate predictions. No point data in output."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


def points(rows):
    if not isinstance(rows, list) or len(rows) > 3000:
        raise ValueError("每组须为不超过 3000 个点的列表")
    if any(
        not isinstance(x, list)
        or len(x) != 2
        or any(type(v) not in (int, float) for v in x)
        for x in rows
    ):
        raise ValueError("坐标须为两列数值")
    a = np.asarray(rows, dtype=float).reshape(-1, 2)
    if not np.isfinite(a).all() or (np.abs(a) > 1e10).any():
        raise ValueError("坐标超出范围")
    return a


def match(ref, pred, radius):
    """Maximize valid pairs, then minimize their summed Euclidean distance."""
    if not np.isfinite(radius) or not 0 < radius <= 100:
        raise ValueError("请输入有效的匹配半径（米）")
    costs = cdist(points(ref), points(pred))
    size = min(costs.shape)
    if not size:
        return []
    # One forbidden edge must cost more than all accepted distances combined.
    costs[costs > radius] = (size + 1) * radius
    i, j = linear_sum_assignment(costs)
    valid = costs[i, j]
    return valid[valid <= radius].tolist()


def stats(n, m, dist):
    k = len(dist)
    return dict(
        reference=n,
        predicted=m,
        matched=k,
        missed=n - k,
        extra=m - k,
        miss_rate=(n - k) / n if n else None,
        extra_rate=(m - k) / m if m else None,
        count_delta=m - n,
        count_bias=(m - n) / n if n else None,
        median_m=float(np.median(dist)) if k else None,
        p90_m=float(np.percentile(dist, 90)) if k else None,
    )


def evaluate(cases, radius=2):
    if not isinstance(cases, list) or not cases:
        raise ValueError("需要成对的样段数据")
    rows = []
    groups = set()
    for case in cases:
        key = (case["group"], case["section"])
        if not all(isinstance(t, str) and t.strip() for t in key) or key in groups:
            raise ValueError("来源与样段必须唯一")
        groups.add(key)
        rows.append({})
    totals = {}
    for version in ("before", "after"):
        dist = []
        n = m = absolute = 0
        for row, case in zip(rows, cases):
            ref, pred = case["reference"], case[version]
            d = match(ref, pred, radius)
            n += len(ref)
            m += len(pred)
            dist += d
            absolute += abs(len(pred) - len(ref))
            row[version] = stats(len(ref), len(pred), d)
        totals[version] = dict(
            **stats(n, m, dist),
            absolute_count_error=absolute,
            weighted_absolute_error=absolute / n if n else None,
        )
    return dict(
        radius_m=radius,
        sources=len({g for g, _ in groups}),
        sections=rows,
        totals=totals,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--radius", type=float, default=2)
    args = parser.parse_args()
    print(
        json.dumps(
            evaluate(
                json.loads(args.cases.read_text(encoding="utf-8-sig")), args.radius
            ),
            indent=2,
            allow_nan=False,
        )
    )
