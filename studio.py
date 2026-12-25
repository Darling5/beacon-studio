from pathlib import Path
import os, uuid, time
from typing import Literal
from fastapi import FastAPI, HTTPException, UploadFile, Form, Request, Depends, Response
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import (
    create_engine,
    Column,
    String,
    Integer,
    JSON,
    LargeBinary,
    select,
    update,
)
from sqlalchemy.orm import Session, declarative_base
from starlette.middleware.trustedhost import TrustedHostMiddleware
import base64, io
from PIL import Image
import planner, accounts, reports, experience, capture
from accounts import Revision, require
from views import View
import cad, subprocess, views

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / "VERSION").read_text().strip()
DATA = Path(os.getenv("STUDIO_DATA", ROOT / "data"))
DATA.mkdir(exist_ok=True, parents=True)
db = create_engine(os.getenv("DATABASE_URL", "sqlite:///" + str(DATA / "projects.db")))
Base = declarative_base()


class Project(Base):
    __tablename__ = "projects"
    id = Column(String, primary_key=True)
    org = Column(String, nullable=False)
    name = Column(String, nullable=False)
    ext = Column(String)
    source = Column(LargeBinary)
    image = Column(LargeBinary)
    info = Column(JSON)
    state = Column(JSON)
    revision = Column(Integer)
    modified = Column(Integer)


Base.metadata.create_all(db)
accounts.Base.metadata.create_all(db)
TEAM_HOST = os.getenv("STUDIO_HOST", "")
with Session(db) as startup:
    if TEAM_HOST and (not accounts.enabled(startup) or "*" in TEAM_HOST):
        raise RuntimeError("先建立管理员并指定一个精确的内网域名")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    + ([TEAM_HOST] if TEAM_HOST else []),
)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return JSONResponse(
        {
            "detail": "字段格式错误，请核实 "
            + "、".join(str(e["loc"][-1]) for e in exc.errors()[:4])
        },
        422,
    )


@app.middleware("http")
async def local(req: Request, next_call):
    if req.url.path.startswith("/api/"):
        if (
            not TEAM_HOST
            and req.client
            and req.client.host not in ("127.0.0.1", "::1", "testclient")
        ):
            return JSONResponse({"detail": "单机模式只接受本机访问"}, 403)
        if req.method != "GET" and req.headers.get("x-studio") != "1":
            return JSONResponse({"detail": "需要本地工作台请求"}, 403)
    res = await next_call(req)
    res.headers["Cache-Control"] = "no-store"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; object-src 'none'"
    )
    return res


def session():
    with Session(db) as s:
        yield s


def actor(req: Request, s=Depends(session)):
    return accounts.viewer(req, s)


accounts.routes(app, session, actor)


def get(s, user, pid):
    p = s.get(Project, pid)
    if p is None or p.org != user["org"]:
        raise HTTPException(404, "未找到项目")
    return p


def public(p):
    return dict(
        id=p.id,
        name=p.name,
        ext=p.ext,
        info=p.info,
        state=p.state,
        revision=p.revision,
        modified=p.modified,
    )


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Site(Strict):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    kind: Literal["BL", "UWB"]
    xy: tuple[float, float]
    floor: str = Field(min_length=1, max_length=32)
    installed: bool = False
    device: str = Field(default="", max_length=80, pattern=r"^[^\x00-\x1f]*$")
    photo: str = Field(default="", max_length=600000)
    note: str = Field(default="", max_length=320)


class Scale(Strict):
    page: int = Field(default=1, ge=1)
    unit: float | None = Field(default=None, gt=0, le=100)
    space: str = Field(default="Model", min_length=1, max_length=80)
    mark: tuple[float, float, float, float, float] | None = None


class Trace(Strict):
    ends: tuple[tuple[float, float], tuple[float, float]]
    width: float = Field(ge=2.4, le=35)


class Intent(Strict):
    widths: dict[str, float] = Field(default_factory=dict, max_length=200)
    traces: list[Trace] = Field(default_factory=list, max_length=50)
    useExperience: bool = False
    goal: Literal["unknown", "zone", "track", "precise"] = "unknown"
    preference: Literal["budget", "balanced", "accuracy"] = "balanced"
    method: Literal["BL", "UWB", "MIX"] = "BL"
    roads: list[str] = Field(default_factory=list, max_length=200)
    sites: list[tuple[float, float]] = Field(default_factory=list, max_length=24)
    area: list[tuple[float, float]] = Field(default_factory=list, max_length=150)
    height: float = 0


class Save(Strict):
    views: list[View] | None = Field(default=None, max_length=500)
    run: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    cause: capture.Cause = "未分类"
    notes: list[str] = Field(default_factory=list, max_length=3000)
    revision: int
    points: list[Site] = Field(max_length=3000)
    intent: Intent
    reason: str = Field(min_length=1, max_length=200)


def checked(points, info):
    if len({p.id for p in points}) != len(points):
        raise HTTPException(422, "点号重复")
    if len({(p.floor, p.xy) for p in points}) != len(points):
        raise HTTPException(422, "同层点位重合")
    devices = [p.device.casefold() for p in points if p.device]
    if len(devices) != len(set(devices)):
        raise HTTPException(422, "同一设备不能绑定多个点")
    if sum(len(p.photo) for p in points) > 12_000_000:
        raise HTTPException(422, "单个项目照片总量超过限制，请减少照片")
    for p in points:
        if p.photo:
            try:
                prefix, encoded = p.photo.split(",", 1)
                if prefix != "data:image/jpeg;base64":
                    raise ValueError()
                with Image.open(
                    io.BytesIO(base64.b64decode(encoded, validate=True)),
                    formats=["JPEG"],
                ) as img:
                    if max(img.size) > 1000:
                        raise ValueError()
                    img.load()
            except Exception:
                raise HTTPException(422, "仅支持最长边 1000 像素的 JPEG 现场照片")
        if any(not 0 <= n < m for n, m in zip(p.xy, info["size"])):
            raise HTTPException(422, "点位超出图幅")
    return [p.model_dump(mode="json") for p in points]


def snapshot(s, p, user, reason, keep_image):
    s.add(
        Revision(
            project=p.id,
            number=p.revision,
            author=user["name"],
            reason=reason,
            state=p.state,
            info=p.info,
            image=p.image if keep_image else None,
            changed=p.modified,
        )
    )


def save(s, user, p, rev, state, reason, cause="未分类", operation="edit", **changes):
    if rev != p.revision:
        raise HTTPException(409, "版本冲突，请先刷新")
    delta = capture.record(s, p, user, state, cause, operation)
    if not s.get(Revision, (p.id, rev)):
        snapshot(s, p, {"name": "旧版导入"}, "升级前版本", True)

    updated = s.execute(
        update(Project)
        .where(Project.id == p.id, Project.revision == rev)
        .values(state=state, revision=rev + 1, modified=int(time.time()), **changes)
    )
    if not updated.rowcount:
        raise HTTPException(409, "项目已有新版本，请保留当前草稿并重新载入")
    s.add(delta)
    s.refresh(p)
    snapshot(s, p, user, reason, "image" in changes)
    s.commit()
    return public(p)


def process(raw, ext, settings, demo=False):
    try:
        return planner.parse(raw, ext, settings.model_dump(), demo)
    except Exception as exc:
        raise HTTPException(
            422, "识图失败，请检查文件、标定和本机依赖。" + str(exc)[:170]
        ) from exc


@app.get("/api/me")
def me(user=Depends(actor)):
    return {
        **user,
        "version": VERSION,
        "desktopCad": bool(not TEAM_HOST and not user["team"] and desktop_cad()),
    }


@app.get("/api/projects")
def projects(s=Depends(session), user=Depends(actor)):
    rows = s.execute(
        select(
            Project.id, Project.name, Project.modified, Project.revision, Project.state
        )
        .where(Project.org == user["org"])
        .order_by(Project.modified.desc())
    )
    return [
        dict(id=i, name=n, modified=m, revision=r, total=len(st["points"]))
        for i, n, m, r, st in rows
    ]


@app.post("/api/projects")
def create(
    name: str = Form(min_length=1, max_length=96),
    file: UploadFile | None = None,
    settings: str = Form("{}"),
    demo: bool = Form(False),
    s=Depends(session),
    user=Depends(actor),
):
    require(user, "create")
    if not name.strip():
        raise HTTPException(422, "填写项目名")
    try:
        options = Scale.model_validate_json(settings)
    except ValueError:
        raise HTTPException(422, "页码或标定格式错误")
    if demo:
        ext, raw = ".png", planner.sample()
    else:
        if not file:
            raise HTTPException(422, "请选择平面图")
        ext = Path(file.filename or "").suffix.lower()
        if ext not in (".dxf", ".dwg", ".jpg", ".jpeg", ".png", ".pdf"):
            raise HTTPException(422, "不支持该格式")
        raw = file.file.read(128 * 1024**2 + 1)
        if not raw or len(raw) > 128 * 1024**2:
            raise HTTPException(422, "请选择 128 MB 以内的非空文件")
    info, image = process(raw, ext, options, demo)
    state = {"points": [], "intent": Intent().model_dump()}
    p = Project(
        id=uuid.uuid4().hex,
        org=user["org"],
        name=name.strip(),
        ext=ext,
        source=raw,
        image=image,
        info=info,
        state=state,
        revision=1,
        modified=int(time.time()),
    )
    s.add(p)
    snapshot(s, p, user, "新建项目", True)
    s.commit()
    return public(p)


@app.get("/api/projects/{pid}")
def read(pid: str, s=Depends(session), user=Depends(actor)):
    p = get(s, user, pid)
    last = capture.last(s, p)
    return {**public(p), "acceptance": last.details["result"] if last else "pending"}


@app.get("/api/projects/{pid}/views/{key}")
def photo(pid: str, key: str, s=Depends(session), user=Depends(actor)):
    p = get(s, user, pid)
    asset = s.get(views.Asset, (p.id, key))
    if not asset:
        raise HTTPException(404, "没有这张现场照片")
    return Response(asset.jpeg, media_type="image/jpeg")


@app.get("/api/projects/{pid}/map")
def image(pid: str, s=Depends(session), user=Depends(actor)):
    return Response(get(s, user, pid).image, media_type="image/png")


def desktop_cad():
    files = sorted(Path("C:/Program Files/Autodesk").glob("AutoCAD */acad.exe"))
    return files[-1] if files else None


def drawing_project(s, user, pid, revision):
    p = get(s, user, pid)
    if p.revision != revision:
        raise HTTPException(409, "项目已更新，请重新打开")
    if p.ext not in (".dwg", ".dxf"):
        raise HTTPException(422, "需要 CAD 原图")
    return p


@app.get("/api/projects/{pid}/vectors")
def vectors(pid: str, revision: int, s=Depends(session), user=Depends(actor)):
    p = drawing_project(s, user, pid, revision)
    if not p.info.get("cad"):
        raise HTTPException(422, "旧版简图，请用原图新建 CAD 项目")
    try:
        with planner.lock:
            return Response(
                cad.view(p.source, p.ext, p.info), media_type="application/json"
            )
    except Exception as exc:
        raise HTTPException(422, "矢量图读取失败，已保留简图") from exc


@app.post("/api/projects/{pid}/drawing")
def drawing(
    pid: str,
    revision: int,
    action: Literal["download", "open_source", "open_marked"],
    s=Depends(session),
    user=Depends(actor),
):
    require(user, "plan")
    p = drawing_project(s, user, pid, revision)
    if action != "download" and (TEAM_HOST or user["team"] or not desktop_cad()):
        raise HTTPException(403, "仅本机单人模式可启动 AutoCAD")
    data = p.source
    if action != "open_source":
        try:
            with planner.lock:
                data = cad.marked(data, p.ext, p.info, p.state["points"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)[:140]) from exc
        except Exception as exc:
            raise HTTPException(
                422, "CAD 写入或回读失败，请检查本机 CAD 和图纸"
            ) from exc
    if action == "download":
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="marked-R{revision}{p.ext}"'
            },
        )
    folder = DATA / "cad-open" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    path = folder / (action[5:] + f"-R{revision}" + p.ext)
    path.write_bytes(data)
    try:
        subprocess.Popen([str(desktop_cad()), str(path.resolve())], cwd=folder)
    except OSError as exc:
        raise HTTPException(422, "无法启动本地 AutoCAD") from exc
    return {"copy": str(path.resolve())}


@app.get("/api/projects/{pid}/source")
def original(pid: str, s=Depends(session), user=Depends(actor)):
    p = get(s, user, pid)
    return Response(
        p.source,
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="original' + p.ext + '"'},
    )


@app.post("/api/projects/{pid}/scale")
def calibrate(
    pid: str, data: Scale, revision: int, s=Depends(session), user=Depends(actor)
):
    require(user, "create")
    p = get(s, user, pid)
    if p.info["demo"] or (
        p.state["points"]
        and (
            p.info["metric"]
            or p.state.get("run")
            or any(
                v.get("installed") or v.get("photo") or v.get("device")
                for v in p.state["points"]
            )
        )
    ):
        raise HTTPException(409, "已有点位或示例图，请另建项目校准")
    if p.ext in (".dwg", ".dxf") and data.mark:
        import math

        meta = p.info.get("cad", {})
        a, b, x, y, length = data.mark
        dist = math.hypot(a - x, b - y)
        w, h = p.info["size"]
        if data.space != meta.get("space") or not (
            0 <= a < w
            and 0 <= x < w
            and 0 <= b < h
            and 0 <= y < h
            and dist > 0.01
            and length > 0
        ):
            raise HTTPException(422, "请在原空间选择两个不同端点，填写实际长度")
        unit = length * p.info["frame"][2] * (meta.get("unit") or 1) / dist
        if not 0 < unit <= 100:
            raise HTTPException(422, "换算超出范围")
        declared = (
            cad.METERS.get(meta.get("header"))
            if data.space.lower() == "model"
            else None
        )
        if declared and abs(unit / declared - 1) < 0.001:
            unit = declared
        data.unit = unit
    info, image = process(p.source, p.ext, data)
    return save(
        s,
        user,
        p,
        revision,
        dict(
            points=views.reproject(p.info, info, p.state["points"]),
            views=views.reproject(p.info, info, p.state.get("views", [])),
            intent=Intent().model_dump(),
        ),
        "重新标定",
        operation="scale",
        info=info,
        image=image,
    )


@app.post("/api/projects/{pid}/guide")
def guide(pid: str, data: Intent, s=Depends(session), user=Depends(actor)):
    require(user, "plan")
    p = get(s, user, pid)
    validate_scope(data, p)
    return planner.guide(p.info, data.model_dump())


@app.post("/api/projects/{pid}/draft")
def draft(
    pid: str,
    data: Intent,
    revision: int,
    auto: bool = False,
    region: int = 0,
    s=Depends(session),
    user=Depends(actor),
):
    require(user, "plan")
    p = get(s, user, pid)
    if p.revision != revision:
        raise HTTPException(409, "版本已更新，请保留修改后重新打开")
    validate_scope(data, p)
    intent = data.model_dump(mode="json")
    tighten = []
    if data.useExperience and not p.info["estimate"]:
        stats = experience.summary(s, p, Project)["stats"]
        tighten = [key for key in stats if stats[key]["recommend"]]
    regions = []
    if (
        auto
        and p.info.get("cad")
        and not intent["roads"]
        and not intent["traces"]
        and data.method == "BL"
        and p.info["metric"]
    ):
        regions = planner.repeated_plans(
            [r for r in p.info["scene"]["道路"] if r["等级"] == "较强"]
        )
    if region < 0 or region >= max(1, len(regions)):
        raise HTTPException(422, "请重新选择图面")
    if regions:
        intent["roads"] = regions[region]
    try:
        pts, notes, skipped = planner.draft(p.info, intent, tighten, auto)
        if regions:
            notes.insert(
                0,
                f"检测到 {len(regions)} 组相似图面，本次仅试排第 {region + 1} 组。请核实范围。",
            )
        if not pts:
            return dict(points=[], notes=notes, intent=intent, regions=len(regions))
        points = checked([Site(**v) for v in pts], p.info)
        run = capture.initial(s, p, user, VERSION, intent, points, notes, tighten)
        return dict(
            points=points,
            notes=notes,
            run=run,
            intent=intent,
            skipped=skipped,
            regions=len(regions),
        )
    except ValueError as e:
        return dict(points=[], notes=[str(e)], intent=intent)


@app.post("/api/projects/{pid}/plan")
def calculate(pid: str, data: Intent, s=Depends(session), user=Depends(actor)):
    require(user, "plan")
    p = get(s, user, pid)
    validate_scope(data, p)
    tighten = []
    if data.useExperience and data.method != "UWB":
        stats = experience.summary(s, p, Project)["stats"]
        tighten = [key for key in stats if stats[key]["recommend"]]
        if not tighten or p.info["estimate"]:
            raise HTTPException(422, "缺少有效经验或比例待核，请使用默认方案")
    try:
        pts, notes = planner.generate(
            p.info,
            data.roads,
            data.method,
            data.sites,
            data.height,
            data.area,
            [t.model_dump() for t in data.traces],
            tighten,
            data.widths,
        )
        points = checked([Site(**v) for v in pts], p.info)
        run = capture.initial(
            s, p, user, VERSION, data.model_dump(mode="json"), points, notes, tighten
        )
        return dict(points=points, notes=notes, run=run)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def validate_scope(data, p):
    known = {r["编号"] for r in p.info["scene"]["道路"]}
    if len(set(data.roads)) != len(data.roads) or set(data.roads) - known:
        raise HTTPException(422, "请核对道路编号")
    if set(data.widths) - set(data.roads) or any(
        not 2.4 <= w <= 35 for w in data.widths.values()
    ):
        raise HTTPException(422, "仅可为选中道路填写 2.4 至 35 米的实测净宽")
    for xy in data.sites + data.area + [xy for t in data.traces for xy in t.ends]:
        if any(not 0 <= n < m for n, m in zip(xy, p.info["size"])):
            raise HTTPException(422, "范围超出图纸")


@app.put("/api/projects/{pid}")
def edit(pid: str, data: Save, s=Depends(session), user=Depends(actor)):
    require(user, "edit")
    p = get(s, user, pid)
    validate_scope(data.intent, p)
    state = dict(
        points=checked(data.points, p.info),
        views=views.store(s, p, data.views),
        intent=data.intent.model_dump(mode="json"),
        notes=data.notes,
    )
    if data.run:
        state["run"] = data.run
    return save(s, user, p, data.revision, state, data.reason, cause=data.cause)


@app.get("/api/projects/{pid}/history")
def versions(pid: str, s=Depends(session), user=Depends(actor)):
    p = get(s, user, pid)
    return [
        dict(
            number=v.number,
            reason=v.reason,
            by=v.author,
            changed=v.changed,
            approved=v.approved,
            total=len(v.state["points"]),
        )
        for v in s.scalars(
            select(Revision)
            .where(Revision.project == p.id)
            .order_by(Revision.number.desc())
        )
    ]


@app.post("/api/projects/{pid}/history/{number}/restore")
def restore(
    pid: str, number: int, revision: int, s=Depends(session), user=Depends(actor)
):
    require(user, "restore")
    p = get(s, user, pid)
    v = s.get(Revision, (pid, number))
    if not v:
        raise HTTPException(404, "版本不存在")
    img = s.scalar(
        select(Revision.image)
        .where(
            Revision.project == pid,
            Revision.image.is_not(None),
            Revision.number <= number,
        )
        .order_by(Revision.number.desc())
        .limit(1)
    )
    return save(
        s,
        user,
        p,
        revision,
        v.state,
        f"恢复 R{number}",
        operation="restore",
        info=v.info,
        image=img,
    )


@app.post("/api/projects/{pid}/history/{number}/approve")
def approve(pid: str, number: int, s=Depends(session), user=Depends(actor)):
    require(user, "approve")
    get(s, user, pid)
    v = s.get(Revision, (pid, number))
    if not v or not v.state["points"] or not v.info["metric"]:
        raise HTTPException(422, "只能确认已标定且有点位的版本")
    v.approved = True
    s.commit()
    return {"ok": True}


def pair(s, user, pid, base, revision):
    p = get(s, user, pid)
    a = s.get(Revision, (p.id, base))
    if not a or base > revision or p.revision != revision:
        raise HTTPException(409, "请刷新并选择有效版本")
    return p, a


@app.get("/api/projects/{pid}/diff")
def diff(pid: str, base: int, revision: int, s=Depends(session), user=Depends(actor)):
    p, a = pair(s, user, pid, base, revision)
    return reports.compare(a, p)


@app.get("/api/projects/{pid}/export")
def export(pid: str, base: int, revision: int, s=Depends(session), user=Depends(actor)):
    p, a = pair(s, user, pid, base, revision)
    prefix, data = reports.bundle(p, a)
    return Response(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{prefix}-R{base}-R{revision}.zip"'
        },
    )


@app.get("/api/projects/{pid}/experience")
def recommendations(pid: str, s=Depends(session), user=Depends(actor)):
    return experience.summary(s, get(s, user, pid), Project)


@app.post("/api/projects/{pid}/experience")
def review(pid: str, base: int, revision: int, s=Depends(session), user=Depends(actor)):
    require(user, "approve")
    p, a = pair(s, user, pid, base, revision)
    experience.record(s, p, a, user)
    return experience.summary(s, p, Project)


@app.delete("/api/projects/{pid}/experience")
def withdraw(pid: str, s=Depends(session), user=Depends(actor)):
    require(user, "approve")
    p = get(s, user, pid)
    v = s.get(experience.Sample, (p.org, p.id))
    if v:
        s.delete(v)
        s.commit()
    return experience.summary(s, p, Project)


capture.routes(app, session, actor, get, Project)

if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="web")
