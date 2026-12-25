import os, tempfile
import pytest
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
os.environ["STUDIO_DATA"] = tmp.name
import studio, planner, atexit

atexit.register(studio.db.dispose)


@pytest.fixture
def c():
    return TestClient(studio.app, headers={"x-studio": "1"})


def create(c):
    res = c.post("/api/projects", data={"name": "测试", "demo": "true"})
    assert res.status_code == 200, res.text
    return res.json()


def test_flow(c):
    j = create(c)
    path = "/api/projects/" + j["id"]
    choice = {"roads": ["R001", "R002"], "method": "BL"}
    r = c.post(path + "/plan", json=choice)
    assert r.status_code == 200, r.text
    pts = r.json()["points"]
    assert len(pts) == 49
    pts[0]["xy"] = [44, 60]
    data = dict(points=pts, intent=choice, revision=1, reason="测试")
    assert c.put(path, json=data).json()["revision"] == 2
    assert c.put(path, json=data).status_code == 409
    assert c.get(path).json()["state"]["points"] == pts
    assert (
        c.put(path, json={**data, "revision": 2, "points": pts + pts[:1]}).status_code
        == 422
    )
    assert c.get(path + "/map").content[:4] == b"\x89PNG"


def test_mixed(c):
    path = "/api/projects/" + create(c)["id"]
    v = dict(
        method="MIX",
        roads=["R001"],
        area=[[180, 160], [500, 160], [500, 310], [180, 310]],
        sites=[[190, 168], [490, 168], [335, 305]],
        height=2.5,
    )
    assert c.post(path + "/plan", json={**v, "sites": []}).status_code == 422
    r = c.post(path + "/plan", json=v)
    assert r.status_code == 200, r.text
    assert len(r.json()["points"]) == 22
    assert (
        c.post(
            path + "/plan", json={**v, "area": [[100, 370], [450, 370], [410, 440]]}
        ).status_code
        == 422
    )


def test_upload(c):
    img = planner.Image.new("RGB", (400, 300), "white")
    bf = planner.io.BytesIO()
    img.save(bf, format="PNG")
    r = c.post(
        "/api/projects",
        data={"name": "图纸"},
        files={"file": ("floor.png", bf.getvalue())},
    ).json()
    path = "/api/projects/" + r["id"]
    assert not r["info"]["metric"]
    assert c.get(path + "/source").content == bf.getvalue()
    assert c.post(path + "/plan", json={}).status_code == 422
    v = c.post(path + "/scale?revision=1", json={"mark": [20, 10, 320, 10, 30]}).json()
    assert v["info"]["frame"][2] == 10
    assert (
        c.post(
            "/api/projects", data={"name": "无效"}, files={"file": ("xx.exe", b"no")}
        ).status_code
        == 422
    )


def test_local(c):
    assert (
        TestClient(studio.app)
        .post("/api/projects", data={"name": "test", "demo": "true"})
        .status_code
        == 403
    )
    assert c.get("/api/projects", headers={"host": "bad.invalid"}).status_code == 400


def test_field(c):
    import base64

    path = "/api/projects/" + create(c)["id"]
    pts = c.post(path + "/plan", json={"roads": ["R001"]}).json()["points"]
    v = dict(points=pts, intent={}, revision=1, reason="测试")
    pts[0].update(installed=True, device="Dev001")
    pts[1]["device"] = "dev001"
    assert c.put(path, json=v).status_code == 422
    pts[1]["device"] = ""
    pts[0]["photo"] = "https://invalid.test/x"
    assert c.put(path, json=v).status_code == 422
    f = planner.io.BytesIO()
    planner.Image.new("RGB", (24, 24), "blue").save(f, "JPEG")
    pts[0]["photo"] = (
        "data:image/jpeg;base64," + base64.b64encode(f.getvalue()).decode()
    )
    assert c.put(path, json=v).json()["state"]["points"][0] == pts[0]


def test_report(c):
    import io, zipfile, ezdxf

    path = "/api/projects/" + create(c)["id"]
    pts = c.post(path + "/plan", json={"roads": ["R001"]}).json()["points"]
    data = dict(points=pts, intent={}, revision=1, reason="R2")
    j = c.put(path, json=data).json()
    assert c.post(path + "/history/2/approve").is_success
    pts.pop()
    pts[0]["xy"][0] += 10
    pts[0].update(installed=True, note="=1+1")
    pts[1]["id"] = "new"
    assert c.put(path, json={**data, "revision": 2}).status_code == 200
    q = "?base=2&revision=3"
    changes = c.get(path + "/diff" + q).json()
    assert len(changes) == 4 and changes[0]["meters"] == 1
    assert c.get(path + "/export?base=2&revision=2").status_code == 409
    export = c.get(path + "/export" + q)
    z = zipfile.ZipFile(io.BytesIO(export.content))
    assert z.testzip() is None and z.read("draft.pdf").startswith(b"%PDF")
    assert "'=1+1" in z.read("points.csv").decode("utf-8-sig")
    doc = ezdxf.read(io.StringIO(z.read("draft.dxf").decode("cp1252")))
    circles = doc.modelspace().query("CIRCLE")
    assert len(circles) == len(pts) and doc.units == 6
    x, y, k = j["info"]["frame"]
    assert circles[0].dxf.center.x == pytest.approx((pts[0]["xy"][0] - x) / k)
    assert circles[0].dxf.center.y == pytest.approx((y - pts[0]["xy"][1]) / k)


def test_experience_and_trace(c):
    import json, io

    def drawing(shade):
        stream = io.BytesIO()
        planner.Image.new("RGB", (1100, 350), (shade, 255, 250)).save(stream, "PNG")
        res = c.post(
            "/api/projects",
            data={
                "name": "trace",
                "settings": json.dumps({"mark": [10, 80, 310, 80, 30]}),
            },
            files={"file": ("map.png", stream.getvalue())},
        )
        j = res.json()
        assert j["info"]["metric"] and not j["info"]["estimate"]
        return "/api/projects/" + j["id"]

    def review(path):
        trace = {"traces": [{"ends": [[50, 160], [950, 160]], "width": 10}]}
        pts = c.post(path + "/plan", json=trace).json()["points"]
        assert len(pts) == 20
        payload = {"intent": trace, "points": pts, "revision": 1, "reason": "design"}
        assert c.put(path, json=payload).is_success
        assert c.post(path + "/history/2/approve").is_success
        for i, pt in enumerate(pts):
            pt.update(installed=True, xy=[50 + 90 * (i % 11), 110 + 100 * (i // 11)])
        for i in [9, 10]:
            pts.append(
                dict(
                    id=f"add{i}",
                    kind="BL",
                    floor="全景",
                    xy=[50 + 90 * i, 210],
                    installed=True,
                )
            )
        assert c.put(path, json={**payload, "revision": 2}).is_success
        assert c.post(path + "/experience?base=2&revision=3").is_success

    target = drawing(255)
    opts = {
        "traces": [{"ends": [[50, 160], [950, 160]], "width": 10}],
        "useExperience": True,
    }
    paths = []
    for shade in [251, 251, 252, 253]:
        assert c.post(target + "/plan", json=opts).status_code == 422
        paths.append(drawing(shade))
        review(paths[-1])
    stats = c.get(target + "/experience").json()
    assert stats["samples"] == 3 and stats["stats"]["wide"] == dict(
        n=3, median=9, recommend=True
    )
    assert not stats["stats"]["narrow"]["recommend"]
    assert len(c.post(target + "/plan", json=opts).json()["points"]) == 22
    assert c.get(paths[0] + "/experience").json()["samples"] == 2
    opts["traces"][0]["ends"][1][0] = 1040
    assert len(c.post(target + "/plan", json=opts).json()["points"]) == 24
    opts["traces"][0]["ends"][1][0] = 250
    result = c.post(target + "/plan", json=opts).json()
    assert len(result["points"]) == 6 and any(
        "已恢复默认" in x for x in result["notes"]
    )
    assert c.delete(paths[-1] + "/experience").is_success
    assert c.post(target + "/plan", json=opts).status_code == 422
    assert (
        c.post(
            "/api/projects/" + create(c)["id"] + "/experience?base=1&revision=1"
        ).status_code
        == 422
    )


def test_stepwise_guide(c):
    path = "/api/projects/" + create(c)["id"]

    def ask(**kw):
        r = c.post(path + "/guide", json=kw)
        assert r.is_success, r.text
        return r.json()

    assert ask()["action"] == "select"
    assert ask(goal="precise")["recommended"] == "UWB"
    assert ask(goal="precise", roads=["R001"])["recommended"] == "MIX"
    assert ask(method="UWB")["action"] == "area"
    v = dict(method="UWB", area=[[100, 100], [300, 100], [200, 300]])
    assert ask(**v)["action"] == "sites"
    assert ask(**v, sites=v["area"])["action"] == "height"
    assert ask(**v, sites=v["area"], height=2)["ready"]
    assert c.get(path).json()["revision"] == 1
    assert c.post(path + "/guide", json={"roads": ["unknown"]}).status_code == 422
    assert (
        c.post(
            path + "/plan", json={"roads": ["R001"], "widths": {"R002": 10}}
        ).status_code
        == 422
    )
    choice = {"roads": ["R001"], "widths": {"R001": 10}}
    data = c.post(path + "/plan", json=choice).json()
    assert len(data["points"]) == 30
    assert c.get(path).json()["info"]["scene"]["道路"][0]["净宽"] == 6
    assert c.put(
        path,
        json=dict(revision=1, intent=choice, points=data["points"], reason="measured"),
    ).is_success
    j = c.get(path).json()
    assert planner.roads_for(j["info"], j["state"]["intent"])[0]["净宽"] == 10


def test_cad_recovery(c):
    import ezdxf, io, json

    d = ezdxf.new(units=6)
    d.layers.add("ROAD")
    for y in [0, 6]:
        d.modelspace().add_lwpolyline(
            [(-5, y - 3, 0.2), (0, y, 0), (60, y, -0.3), (68, y - 2, 0)],
            format="xyb",
            dxfattribs={"layer": "ROAD"},
        )
    s = io.StringIO()
    d.write(s)
    r = c.post(
        "/api/projects",
        data={"name": "regression", "settings": json.dumps({"unit": 1})},
        files={"file": ("test.dxf", s.getvalue().encode())},
    )
    assert r.is_success, r.text
    j = r.json()
    (road,) = j["info"]["scene"]["道路"]
    assert road["等级"] == "待辨认" and road["净宽"] == 6
    path = "/api/projects/" + j["id"]
    assert c.post(path + "/guide", json={}).json()["pending"] == 1
    assert c.post(path + "/plan", json={}).status_code == 422
    assert c.post(path + "/plan", json={"roads": [road["编号"]]}).is_success
    info = j["info"]
    info.update(
        estimate=True, interval=[info["frame"][2] * 0.5, info["frame"][2] * 1.1]
    )
    intent = studio.Intent(roads=[road["编号"]]).model_dump()
    assert planner.guide(info, intent)["action"] == "width"
    intent["widths"] = {road["编号"]: 6}
    assert planner.guide(info, intent)["ready"]
    info["scene"]["楼层"] = [{"楼层": "一层"}, {"楼层": "1F"}]
    assert planner.guide(info, intent)["ready"]
    info["scene"]["楼层"].append({"楼层": "2F"})
    assert planner.guide(info, intent)["action"] == "split"


def test_cad_layers_scale_and_roundtrip(c, monkeypatch):
    import ezdxf, io, json, cad

    doc = ezdxf.new(units=4)
    doc.layers.add("ROAD")
    hidden = doc.layers.add("OFF")
    hidden.off()
    m = doc.modelspace()
    for y in (0, 6000):
        m.add_line((100000, y), (145000, y), dxfattribs={"layer": "ROAD"})
    m.add_line((0, 0), (10, 10), dxfattribs={"layer": "OFF"})
    b = doc.blocks.new("example")
    b.add_circle((0, 0), 500)
    b.add_text("1F H=3m", height=1000)
    doc.layers.add("BUILDING")
    m.add_blockref("example", (120000, 4000), dxfattribs={"layer": "BUILDING"})
    f = io.StringIO()
    doc.write(f)
    raw = f.getvalue().encode()
    r = c.post(
        "/api/projects",
        data={"name": "drawing", "settings": json.dumps({})},
        files={"file": ("input.dxf", raw)},
    ).json()
    path = "/api/projects/" + r["id"]
    info = r["info"]
    assert not info["metric"] and info["cad"]["suggested"] == 0.001
    cad.cache.clear()
    rows = {l["name"]: l for l in c.get(path + "/vectors?revision=1").json()["layers"]}
    assert set(rows) == {"ROAD", "BUILDING"}
    assert rows["BUILDING"]["texts"][0][-1] == "1F H=3m"
    x, y, k = info["frame"]
    assert rows["ROAD"]["snaps"][2] == pytest.approx([x + 122500 * k, y])
    mark = [x + 100000 * k, y, x + 145000 * k, y, 45]
    assert (
        c.post(path + "/scale?revision=1", json={"mark": [0, 1, 0, 1, 45]}).status_code
        == 422
    )
    r = c.post(path + "/scale?revision=1", json={"mark": mark}).json()
    assert r["info"]["cad"]["unit"] == 0.001 and r["info"]["metric"]
    assert c.get(path + "/vectors?revision=1").status_code == 409
    x, y, k = r["info"]["frame"]
    points = [
        dict(id=kind + "-001", kind=kind, xy=[x + 120 * k, y - j * k], floor="site")
        for j, kind in enumerate(["BL", "UWB"])
    ]
    assert (
        c.put(
            path, json=dict(points=points, intent={}, revision=2, reason="layout")
        ).status_code
        == 200
    )
    assert c.post(path + "/drawing?action=download&revision=2").status_code == 409
    data = c.post(path + "/drawing?action=download&revision=3")
    assert data.status_code == 200
    out = ezdxf.read(io.StringIO(data.content.decode(), newline=None))
    assert len(out.modelspace().query("LINE")) == 3 and out.units == 4
    assert len(out.modelspace().query("CIRCLE")) == 2
    for j, entity in enumerate(out.modelspace().query("CIRCLE")):
        assert entity.dxf.layer == "STUDIO_" + points[j]["kind"]
        assert tuple(entity.dxf.center) == pytest.approx((120000, j * 1000, 0))
    assert c.get(path + "/source").content == raw
    with pytest.raises(ValueError, match="同名"):
        cad.marked(data.content, ".dxf", r["info"], points)
    with pytest.raises(ValueError, match="编号"):
        cad.marked(raw, ".dxf", r["info"], [{**points[0], "id": "bad\nname"}])
    calls = []
    from pathlib import Path

    monkeypatch.setattr(studio, "desktop_cad", lambda: Path("acad.exe"))
    monkeypatch.setattr(
        studio.subprocess, "Popen", lambda args, cwd: calls.append(args)
    )
    assert c.post(path + "/drawing?action=open_source&revision=3").status_code == 200
    assert len(calls) == 1 and Path(calls[0][1]).read_bytes() == raw
    assert c.post(path + "/drawing?action=open_marked&revision=3").status_code == 200
    assert len(calls) == 2 and Path(calls[1][1]).read_bytes() != raw
    assert c.get(path + "/source").content == raw
    monkeypatch.setattr(studio, "desktop_cad", lambda: None)
    assert c.post(path + "/drawing?action=open_source&revision=3").status_code == 403


def test_cad_unit_hint_keeps_conflicts_manual():
    import cad, ezdxf

    doc = ezdxf.new(units=0)
    doc.layout().add_mtext("本图标注的尺寸、坐标、标高单位均以米计。")
    assert cad.unit_hint(doc, "Model")[0] == 1
    assert cad.unit_hint(doc, "Layout1")[0] is None
    doc.units = 4
    assert cad.unit_hint(doc, "Model")[0] is None
    doc.units = 0
    doc.modelspace().add_text("图中尺寸单位为毫米。")
    assert cad.unit_hint(doc, "Model")[0] is None


def test_partial_draft(c):
    p = create(c)
    path = "/api/projects/" + p["id"]
    intent = {
        "roads": ["R001", "R002"],
        "method": "MIX",
        "traces": [{"ends": [[50, 1000], [58, 1000]], "width": 5}],
    }
    assert c.post(path + "/plan", json=intent).status_code == 422
    r = c.post(path + "/draft?revision=1", json=intent).json()
    assert len(r["points"]) == 49
    assert len(r["skipped"]) == 2
    assert any("重点区" in t for t in r["skipped"])
    assert any("手绘1" in t for t in r["skipped"])
    r = c.post(path + "/draft?revision=1&auto=true", json={}).json()
    assert len(r["points"]) == 49 and r["intent"]["roads"] == ["R001", "R002"]
    assert (
        c.post(path + "/draft?revision=1", json={"method": "UWB"}).json()["points"]
        == []
    )
    assert c.post(path + "/draft?revision=2", json={}).status_code == 409
    assert c.get(path).json()["state"]["points"] == []


def test_view_assets(c):
    import base64, io, zipfile

    p = create(c)
    path = "/api/projects/" + p["id"]
    other = "/api/projects/" + create(c)["id"]
    buf = io.BytesIO()
    planner.Image.new("RGB", (200, 120), "blue").save(
        buf, "JPEG", exif=b"Exif\\x00\\x00private-camera"
    )
    photo = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    view = dict(
        id="a" * 32,
        xy=[40, 40],
        target=[40, 70],
        floor="全景",
        image=photo,
        label="遮挡",
        note="private-note",
    )
    body = dict(revision=1, points=[], intent={}, reason="photo")
    for bad in [{"xy": [-1, 20]}, {"target": [40, 40]}, {"image": "bad"}]:
        assert (
            c.put(path, json=dict(**body, views=[{**view, **bad}])).status_code == 422
        )
    saved = c.put(path, json=dict(**body, views=[view])).json()
    row = saved["state"]["views"][0]
    assert "image" not in row and row["target"] == [40, 70]
    asset = "/views/" + row["asset"]
    assert c.get(path + asset).content.startswith(b"\xff\xd8")
    assert b"private-camera" not in c.get(path + asset).content
    assert c.get(other + asset).status_code == 404
    assert c.put(other, json=dict(**body, views=[row])).status_code == 422
    r = c.post(path + "/draft?revision=2&auto=true", json={}).json()
    saved = c.put(
        path,
        json={
            **body,
            "revision": 2,
            "run": r["run"],
            "intent": r["intent"],
            "points": r["points"],
        },
    ).json()
    assert saved["state"]["views"] == [row]
    pack = c.get(path + "/export?base=2&revision=3")
    with zipfile.ZipFile(io.BytesIO(pack.content)) as z:
        assert all(b"private-note" not in z.read(n) for n in z.namelist())
        assert not any(n.lower().endswith(".jpg") for n in z.namelist())
    assert (
        c.put(path, json={**body, "revision": 3, "views": []}).json()["state"]["views"]
        == []
    )
    assert c.post(path + "/history/2/restore?revision=4").json()["state"]["views"] == [
        row
    ]


def test_view_reproject():
    from views import reproject

    a = dict(
        cad=dict(space="Model", unit=None), frame=[10, 500, 2], page=1, size=[900, 900]
    )
    b = dict(
        cad=dict(space="Model", unit=0.001),
        frame=[30, 300, 1000],
        page=1,
        size=[900, 900],
    )
    v = dict(xy=[50, 400], target=[60, 380])
    assert reproject(a, b, [v]) == [dict(xy=[50, 250], target=[55, 240])]
    with pytest.raises(studio.HTTPException):
        reproject(a, dict(b, page=2), [v])


def test_repeated_drawing_requires_distinct_evidence():
    def group(offset):
        return [
            dict(
                编号=f"R{offset + i}", 坐标=[[offset, y], [offset + 30 + i, y]], 净宽=6
            )
            for i, y in enumerate(range(0, 100, 16))
        ]

    rows = group(0) + group(700) + group(1200)
    assert list(map(len, planner.repeated_plans(rows))) == [7, 7, 7]
    assert not planner.repeated_plans(group(0))
    for row in rows:
        row["坐标"][1][0] = row["坐标"][0][0] + 50
    assert not planner.repeated_plans(rows)
