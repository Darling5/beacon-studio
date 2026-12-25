"""Opt-in project summaries; no source material or free text in this table."""

from hashlib import sha256
import math
from statistics import median
from collections import Counter
from sqlalchemy import Column, String, Integer, JSON, select
from fastapi import HTTPException
from accounts import Base
from reports import compare
from planner import roads_for


class Sample(Base):
    __tablename__ = "reviewed_samples"
    org = Column(String, primary_key=True)
    project = Column(String, primary_key=True)
    source_key = Column(String, nullable=False)
    revision = Column(Integer)
    baseline = Column(Integer)
    reviewer = Column(String)
    counts = Column(JSON)
    intervals = Column(JSON)


def source(p):
    return sha256(p.source).hexdigest()


def intervals(p):
    """Only assigned straight segments, with the full installation pattern in range."""
    x0, y0, k = p.info["frame"]
    points = [
        ((t["xy"][0] - x0) / k, (y0 - t["xy"][1]) / k)
        for t in p.state["points"]
        if t["kind"] == "BL" and t["floor"] == "全景" and t.get("installed")
    ]
    groups = {}
    used = set()
    for road in roads_for(p.info, p.state["intent"]):
        if len(road["坐标"]) != 2:
            continue
        a, b = road["坐标"]
        length = math.dist(a, b)
        if length < 16:
            continue
        dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        w = road["净宽"]
        runs = [[], []] if w >= 10 else [[]]
        for x, y in points:
            u, v = x - a[0], y - a[1]
            along, side = dx * u + dy * v, dx * v - dy * u
            if not (-0.35 <= along <= length + 0.35 and abs(abs(side) - w / 2) <= 0.35):
                continue
            if (x, y) in used:
                return {}
            used.add((x, y))
            runs[int(w >= 10 and side < 0)].append((along, side > 0, (x, y)))
        gaps = []
        for run in runs:
            run.sort()
            if len(run) < 3 or run[0][0] > 0.5 or length - run[-1][0] > 0.5:
                break
            if w < 10 and (
                any(a[1] == b[1] for a, b in zip(run, run[1:]))
                or any(math.dist(a[2], b[2]) < 7.99999 for a, b in zip(run, run[2:]))
            ):
                break
            gaps.extend(math.dist(a[2], b[2]) for a, b in zip(run, run[1:]))
        else:
            if gaps and min(gaps) >= 7.99999 and max(gaps) <= 10.00001:
                groups.setdefault("wide" if w >= 10 else "narrow", []).extend(gaps)
    return {
        key: round(median(vals), 3) for key, vals in groups.items() if len(vals) >= 4
    }


def record(s, p, a, user):
    if (
        p.info["demo"]
        or p.info["estimate"]
        or not p.info["metric"]
        or not a.approved
        or a.number >= p.revision
    ):
        raise HTTPException(422, "需真实项目、已知比例及已确认的早期设计")
    if not p.state["points"] or not all(x.get("installed") for x in p.state["points"]):
        raise HTTPException(422, "请先确认所有点位已安装")
    counts = Counter(k for d in compare(a, p) for k in d["flags"])
    s.merge(
        Sample(
            org=p.org,
            project=p.id,
            source_key=source(p),
            revision=p.revision,
            baseline=a.number,
            reviewer=user["name"],
            counts=dict(counts),
            intervals=intervals(p),
        )
    )
    s.commit()


def summary(s, p, project_table):
    keys = set()
    counts = Counter()
    bins = {"wide": [], "narrow": []}
    current = None
    own = source(p)
    rows = s.scalars(
        select(Sample)
        .join(project_table, project_table.id == Sample.project)
        .where(
            Sample.org == p.org,
            project_table.org == p.org,
            project_table.revision == Sample.revision,
        )
        .order_by(Sample.project)
    )
    for v in rows:
        if v.project == p.id:
            current = v.revision
        if v.source_key == own or v.source_key in keys:
            continue
        keys.add(v.source_key)
        counts.update(v.counts)
        for kind, gap in v.intervals.items():
            bins[kind].append(gap)
    stats = {}
    for kind, values in bins.items():
        stats[kind] = dict(
            n=len(values),
            median=round(median(values), 2) if len(values) >= 3 else None,
            recommend=len(values) >= 3 and median(values) <= 9,
        )
    return dict(samples=len(keys), changes=counts, stats=stats, current=current)
