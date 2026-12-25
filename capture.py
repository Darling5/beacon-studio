"""Versioned engineering records. Training export is local, explicit and revocable."""

import hashlib
import json
import time
import uuid
from typing import Literal
from types import SimpleNamespace

from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, Integer, JSON, String, select, update

from accounts import Base, Revision, require
from reports import compare

Cause = Literal[
    "未分类",
    "遮挡",
    "排水沟",
    "无法固定",
    "路缘变化",
    "间距调整",
    "覆盖补点",
    "现场禁装",
    "可用设备",
    "图纸修正",
    "其他已核实",
]
ENGINE = "e687e6a4015e162ec6c86ba36702475d1af2cb21"


class Run(Base):
    __tablename__ = "planning_runs"
    id = Column(String, primary_key=True)
    project = Column(String, index=True)
    parent = Column(Integer)
    author = Column(String)
    created = Column(Integer)
    details = Column(JSON)


class Log(Base):
    __tablename__ = "point_edits"
    project = Column(String, primary_key=True)
    number = Column(Integer, primary_key=True)
    run = Column(String, index=True)
    events = Column(JSON)
    operation = Column(String)


class Decision(Base):
    __tablename__ = "site_decisions"
    project = Column(String, primary_key=True)
    number = Column(Integer, primary_key=True)
    token = Column(Integer, primary_key=True)
    author = Column(String)
    created = Column(Integer)
    details = Column(JSON)


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int
    token: int = Field(ge=0)
    action: Literal["accept", "reject", "authorize", "withdraw", "export"]
    design: int | None = None
    note: str = Field(default="", max_length=320)
    group: str = Field(default="", max_length=48)
    consent: bool = False
    labels: dict[str, Cause] = Field(default_factory=dict, max_length=10000)


def initial(s, p, user, version, intent, points, notes, tighten):
    run = Run(
        id=uuid.uuid4().hex,
        project=p.id,
        parent=p.revision,
        author=user["name"],
        created=int(time.time()),
        details=dict(
            points=points,
            intent=intent,
            notes=notes,
            version=version,
            engine=ENGINE,
            tighten=tighten,
        ),
    )
    s.add(run)
    s.commit()
    return run.id


def record(s, p, user, state, cause, operation):
    """One event per changed point per saved revision. Compare new plans to the actual solver output."""
    run_id = state.get("run")
    old = p
    if operation == "edit" and run_id and run_id != p.state.get("run"):
        require(user, "plan")
        run = s.get(Run, run_id)
        if not run or (run.project, run.parent, run.author) != (
            p.id,
            p.revision,
            user["name"],
        ):
            raise HTTPException(409, "初排与当前项目、版本或操作者不符，请重新生成")
        old = SimpleNamespace(state=run.details, info=p.info)
        operation = "plan"
    elif operation == "edit" and not run_id and p.state.get("run"):
        run_id = state["run"] = p.state["run"]
    rows = compare(old, SimpleNamespace(state=state, info=p.info))
    for r in rows:
        r["cause"] = cause
    return Log(
        project=p.id,
        number=p.revision + 1,
        run=run_id,
        events=rows,
        operation=operation,
    )


def last(s, p):
    return s.scalar(
        select(Decision)
        .where(Decision.project == p.id, Decision.number == p.revision)
        .order_by(Decision.token.desc())
        .limit(1)
    )


def context(s, p):
    decision = last(s, p)
    run = s.get(Run, p.state["run"]) if p.state.get("run") else None
    data = decision.details if decision else {}
    logs = list(
        s.scalars(
            select(Log)
            .where(
                Log.project == p.id,
                Log.number <= p.revision,
                Log.number > (run.parent if run else 0),
            )
            .order_by(Log.number)
        )
    )
    events = [
        dict(**row, revision=log.number, key=f"{log.number}/{row['id']}")
        for log in logs
        for row in log.events
        if set(row["flags"]) & {"移位", "新增", "删除", "类型", "楼层"}
    ]
    blockers = []
    if p.info["demo"]:
        blockers.append("示范项目不参与训练")
    if not p.info["metric"] or p.info["estimate"]:
        blockers.append("需已知比例")
    if not run or run.project != p.id:
        blockers.append("缺少可追溯的初排，请勿以人工版本代替")
    elif (
        not logs
        or logs[0].operation != "plan"
        or len(logs) != p.revision - run.parent
        or any(log.run != run.id or log.operation == "restore" for log in logs)
    ):
        blockers.append("版本链包含恢复或缺失记录，请重新建立初排")
    if len(events) > 10000:
        blockers.append("变更过多，请按区域分项目复核")
    return run, events, decision, data, blockers


def summary(s, p):
    run, events, d, data, blockers = context(s, p)
    designs = list(
        s.scalars(
            select(Revision.number)
            .where(
                Revision.project == p.id,
                Revision.number < p.revision,
                Revision.approved.is_(True),
            )
            .order_by(Revision.number.desc())
        )
    )
    prior = s.scalar(
        select(Decision.number)
        .where(Decision.project == p.id, Decision.number < p.revision)
        .order_by(Decision.number.desc())
        .limit(1)
    )
    return dict(
        revision=p.revision,
        token=d.token if d else 0,
        designs=designs,
        previous=prior,
        history=[
            dict(
                revision=row.number,
                by=row.author,
                time=row.created,
                action=row.details.get("action", ""),
                note=row.details["note"]
                if row.details.get("action") in ("accept", "reject")
                else "",
            )
            for row in s.scalars(
                select(Decision)
                .where(Decision.project == p.id)
                .order_by(Decision.number.desc(), Decision.token.desc())
                .limit(40)
            )
        ],
        by=d.author if d else "",
        time=d.created if d else None,
        result=data.get("result", "pending"),
        authorized=data.get("authorized", False),
        note=data.get("note", ""),
        design=data.get("design"),
        group=data.get("group", ""),
        labels=data.get("labels", {}),
        blockers=blockers,
        events=events,
        total=len(p.state["points"]),
        installed=sum(bool(x.get("installed")) for x in p.state["points"]),
        photos=sum(bool(x.get("photo")) for x in p.state["points"]),
        initial=len(run.details["points"]) if run else None,
        initialVersion=run.details["version"] if run else None,
    )


def check_design(s, p, n):
    if not n or n >= p.revision:
        raise HTTPException(422, "请选择早于当前版本的已确认设计")
    v = s.get(Revision, (p.id, n))
    if not v or not v.approved or not v.state["points"]:
        raise HTTPException(422, "设计基准未确认")
    compare(v, p)
    if not p.state["points"] or not all(x.get("installed") for x in p.state["points"]):
        raise HTTPException(422, "请完成现场安装记录后再验收")
    return v


def ready(s, p, run, events, data, blockers):
    if data.get("result") != "accept":
        raise HTTPException(409, "请先通过现场验收")
    if blockers:
        raise HTTPException(422, "、".join(blockers))
    v = check_design(s, p, data["design"])
    if v.state.get("run") != run.id or any(
        t.get("installed") for t in v.state["points"]
    ):
        raise HTTPException(422, "设计须源于相同初排，且早于现场安装")
    if any(data["labels"].get(x["key"], x["cause"]) == "未分类" for x in events):
        raise HTTPException(422, "请逐项核实未分类的增删改原因")
    return v


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def dataset(p, run, design, events, data):
    """Allow-list only. Keep geometry relative to the rendered sheet. No user-entered text."""
    x0, y0, k = p.info["frame"]
    aliases = {}
    floors = {}

    def alias(key):
        return aliases.setdefault(key, len(aliases) + 1)

    def xy(pos):
        return [round(float(a) / k, 5) for a in pos] if pos is not None else None

    def stage(state):
        return [
            dict(
                id=alias(t["id"]),
                kind=t["kind"],
                level=floors.setdefault(t["floor"], len(floors) + 1),
                xy=xy(t["xy"]),
                installed=bool(t.get("installed")),
            )
            for t in state["points"]
        ]

    sample = dict(
        schema="beacon-placement/1",
        group=digest(p.org + "/" + data["group"].casefold()),
        source=hashlib.sha256(p.source).hexdigest(),
        sample=digest(p.id + "/" + str(p.revision)),
        algorithm=run.details["engine"],
        studio=run.details["version"],
        method=run.details["intent"]["method"],
        frame="top-left metres, x right, y down",
        size=xy(p.info["size"]),
        design_revision=design.number,
        field_revision=p.revision,
        accepted=True,
        initial=stage(run.details),
        design=stage(design.state),
        field=stage(p.state),
    )
    intent = run.details["intent"]
    if sample["method"] != "BL":
        sample["uwb"] = dict(
            area=[xy(p) for p in intent.get("area", [])],
            candidates=[xy(p) for p in intent.get("sites", [])],
            height=intent.get("height"),
        )
    sample["scene"] = [
        dict(
            kind=kind,
            xy=[xy([x0 + x * k, y0 - y * k]) for x, y in row["坐标"]],
            strong=row["等级"] == "较强",
            level=floors.setdefault(row["楼层"], len(floors) + 1)
            if row.get("楼层")
            else None,
            width=row.get("净宽"),
        )
        for kind in ("道路", "建筑", "墙线", "楼梯", "路口", "楼层")
        for row in p.info["scene"].get(kind, [])
        if not row.get("证据", "").startswith("图层名称")
    ]
    from planner import roads_for

    sample["routes"] = (
        [
            dict(
                xy=[xy([x0 + x * k, y0 - y * k]) for x, y in r["坐标"]], width=r["净宽"]
            )
            for r in roads_for(p.info, run.details["intent"])
        ]
        if sample["method"] != "UWB"
        else []
    )
    sample["changes"] = [
        dict(
            id=alias(x["id"]),
            revision=x["revision"],
            stage="design" if x["revision"] <= design.number else "field",
            actions=[
                k for k in x["flags"] if k in ("移位", "新增", "删除", "类型", "楼层")
            ],
            before=xy(x["before"]),
            after=xy(x["after"]),
            meters=x["meters"],
            cause=data["labels"].get(x["key"], x["cause"]),
        )
        for x in events
    ]
    return json.dumps(sample, ensure_ascii=False, allow_nan=False) + "\n"


def routes(app, session, actor, get, project):
    @app.get("/api/projects/{pid}/capture")
    def status(pid: str, s=Depends(session), user=Depends(actor)):
        require(user, "approve")
        return summary(s, get(s, user, pid))

    @app.post("/api/projects/{pid}/capture")
    def decide(pid: str, cmd: Action, s=Depends(session), user=Depends(actor)):
        require(user, "approve")
        action = cmd.action
        if action in ("authorize", "export") and user["role"] != "admin":
            raise HTTPException(403, "仅管理员可确认训练授权或导出")
        # Serialize decisions, including concurrent revocation, on both SQLite and PostgreSQL.
        locked = s.execute(
            update(project)
            .where(
                project.id == pid,
                project.org == user["org"],
                project.revision == cmd.revision,
            )
            .values(revision=project.revision)
        )
        if not locked.rowcount:
            raise HTTPException(409, "项目已更新，请重新载入")
        p = get(s, user, pid)
        run, events, prev, details, blockers = context(s, p)
        if cmd.token != (prev.token if prev else 0):
            raise HTTPException(409, "审核状态已更新，请重新打开")
        data = dict(details)
        if action in ("accept", "reject"):
            if not cmd.note:
                raise HTTPException(422, "请填写验收意见")
            if action == "accept":
                check_design(s, p, cmd.design)
            data = dict(
                result=action,
                note=cmd.note,
                design=cmd.design,
                authorized=False,
                labels={},
            )
        elif action == "authorize":
            if data.get("authorized"):
                raise HTTPException(409, "已授权，如需更改请先撤回")
            if not cmd.consent or len(cmd.group) < 3:
                raise HTTPException(422, "请核实训练授权并填写站点分组代号")
            if set(cmd.labels) - {x["key"] for x in events}:
                raise HTTPException(422, "变更编号不匹配")
            data.update(group=cmd.group, authorized=True, labels=cmd.labels)
            ready(s, p, run, events, data, blockers)
        elif action == "withdraw":
            if not data.get("authorized"):
                raise HTTPException(409, "本版本尚未授权")
            data["authorized"] = False
        else:
            if not data.get("authorized"):
                raise HTTPException(403, "本版本未授权或授权已撤回")
            design = ready(s, p, run, events, data, blockers)
            return Response(
                dataset(p, run, design, events, data),
                media_type="application/x-ndjson",
                headers={
                    "Content-Disposition": f'attachment; filename="sample-R{p.revision}.jsonl"'
                },
            )
        data["action"] = action
        s.add(
            Decision(
                project=p.id,
                number=p.revision,
                token=cmd.token + 1,
                author=user["name"],
                created=int(time.time()),
                details=data,
            )
        )
        s.flush()
        result = summary(s, p)
        s.commit()
        return result
