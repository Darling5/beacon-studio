"""Synthetic drawings only. Never use the deployment database during these checks."""

import base64, io, json
import ezdxf
from PIL import Image
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import os, tempfile, atexit

_storage = tempfile.TemporaryDirectory()
os.environ["STUDIO_DATA"] = _storage.name
os.environ.pop("DATABASE_URL", None)
atexit.register(_storage.cleanup)
import studio, accounts

atexit.register(studio.db.dispose)


@pytest.fixture
def c(tmp_path):
    db = create_engine("sqlite:///" + str(tmp_path / "capture.db"))
    studio.Base.metadata.create_all(db)
    accounts.Base.metadata.create_all(db)

    def scope():
        with Session(db) as s:
            yield s

    studio.app.dependency_overrides[studio.session] = scope
    try:
        yield TestClient(studio.app, headers={"x-studio": "1"})
    finally:
        studio.app.dependency_overrides.clear()
        db.dispose()


def drawing():
    d = ezdxf.new(units=6)
    d.layers.add("ROAD")
    for y in (46, 52):
        d.modelspace().add_line((75000, y), (75060, y), dxfattribs={"layer": "ROAD"})
    s = io.StringIO()
    d.write(s)
    return s.getvalue().encode()


def project(c, demo=False):
    data = {
        "name": "NEVER_SHARE_NAME",
        "settings": json.dumps({"unit": 1}),
        "demo": str(demo).lower(),
    }
    j = c.post(
        "/api/projects", data=data, files={"file": ("test.dxf", drawing())}
    ).json()
    return "/api/projects/" + j["id"]


def build(c, path, linked=True):
    intent = dict(roads=["R001"])
    plan = c.post(path + "/plan", json=intent).json()
    pts = plan["points"]
    original = pts[1]["xy"][0]
    pts[1]["xy"][0] += 3
    payload = dict(
        revision=1,
        points=pts,
        intent=intent,
        reason="NEVER_SHARE_REASON",
        cause="图纸修正",
    )
    if linked:
        payload["run"] = plan["run"]
    assert c.put(path, json=payload).is_success
    assert c.post(path + "/history/2/approve").is_success
    pts.pop()
    pts.append(dict(id="SENSITIVE_TAG", kind="BL", xy=[300, 80], floor="全景"))
    pts[1]["xy"][0] += 5
    for x in pts:
        x.update(installed=True)
    bf = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(bf, "JPEG")
    pts[0].update(
        note="NEVER_SHARE_NOTE",
        device="DEVICE_SECRET",
        photo="data:image/jpeg;base64," + base64.b64encode(bf.getvalue()).decode(),
    )
    payload.update(revision=2, cause="未分类")
    assert c.put(path, json=payload).is_success
    return original, payload


def decide(c, path, action, token, revision=3, **extra):
    return c.post(
        path + "/capture",
        json=dict(action=action, token=token, revision=revision, **extra),
    )


def test_capture_lifecycle(c):
    path = project(c)
    original, payload = build(c, path)
    assert decide(c, path, "export", 0).status_code == 403
    assert decide(c, path, "accept", 0, design=1, note="ok").status_code == 422
    assert decide(c, path, "reject", 0, note="check").json()["result"] == "reject"
    data = decide(c, path, "accept", 1, design=2, note="NEVER_SHARE_REVIEW").json()
    assert data["photos"] == 1 and not data["authorized"]
    assert c.get(path).json()["acceptance"] == "accept"
    assert len(data["events"]) == 4
    assert decide(c, path, "accept", 1, design=2, note="ok").status_code == 409
    assert decide(c, path, "authorize", 2, group="zone-test").status_code == 422
    options = dict(group="zone-test", consent=True)
    assert decide(c, path, "authorize", 2, **options).status_code == 422
    options["labels"] = {
        x["key"]: "排水沟" for x in data["events"] if x["cause"] == "未分类"
    }
    assert decide(c, path, "authorize", 2, **options).json()["authorized"]
    r = decide(c, path, "export", 3)
    assert r.status_code == 200 and len(r.text.splitlines()) == 1
    assert all(
        v not in r.text
        for v in (
            "NEVER_SHARE",
            "DEVICE_SECRET",
            "zone-test",
            "SENSITIVE_TAG",
            "image/jpeg",
            "75000",
            "本机",
            path.split("/")[-1],
        )
    )
    v = r.json()
    assert [x["cause"] for x in v["changes"]] == [
        "图纸修正",
        "排水沟",
        "排水沟",
        "排水沟",
    ]
    assert len(v["routes"]) == 1 and len(v["scene"]) == 1 and v["accepted"]
    k = c.get(path).json()["info"]["frame"][2]
    assert [v[stage][1]["xy"][0] for stage in ["initial", "design", "field"]] == [
        round((original + d) / k, 5) for d in (0, 3, 8)
    ]
    assert decide(c, path, "withdraw", 3).json()["authorized"] is False
    assert decide(c, path, "export", 3).status_code == 409
    assert decide(c, path, "export", 4).status_code == 403
    assert decide(c, path, "authorize", 4, **options).json()["authorized"]
    assert c.put(path, json={**payload, "revision": 3}).is_success
    assert decide(c, path, "export", 5).status_code == 409
    assert decide(c, path, "export", 0, revision=4).status_code == 403
    current = c.get(path + "/capture").json()
    assert current["result"] == "pending" and current["previous"] == 3
    assert [x["action"] for x in current["history"]] == [
        "authorize",
        "withdraw",
        "authorize",
        "accept",
        "reject",
    ]


@pytest.mark.parametrize("demo,linked", [(True, True), (False, False)])
def test_excluded_sources(c, demo, linked):
    path = project(c, demo)
    build(c, path, linked)
    d = decide(c, path, "accept", 0, design=2, note="ok").json()
    assert d["blockers"]
    assert (
        decide(c, path, "authorize", 1, consent=True, group="test").status_code == 422
    )


def test_unrelated_or_restored_run(c):
    a, b = project(c), project(c)
    _, payload = build(c, a)
    assert c.put(b, json={**payload, "revision": 1}).status_code == 409
    assert c.get(b).json()["revision"] == 1
    assert c.post(a + "/history/2/restore?revision=3").is_success
    assert c.get(a + "/capture").json()["blockers"]
    assert (
        decide(c, a, "accept", 0, revision=4, design=2, note="test").status_code == 422
    )


def test_project_and_role_isolation(c):
    path = project(c)
    for role in ["field", "sales", "design", "lead", "admin"]:
        studio.app.dependency_overrides[studio.actor] = lambda role=role: dict(
            name="X", role=role, org="local", team=True
        )
        assert c.get(path + "/capture").status_code == (
            200 if role in ("admin", "lead") else 403
        )
        if role != "admin":
            for op in ["authorize", "export"]:
                assert decide(c, path, op, 0, revision=1).status_code == 403
    studio.app.dependency_overrides[studio.actor] = lambda: dict(
        name="X", role="admin", org="different", team=True
    )
    assert c.get(path + "/capture").status_code == 404
    assert decide(c, path, "reject", 0, revision=1, note="test").status_code == 409


def test_competing_reviews(c):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = project(c)
    build(c, path)
    ready = Barrier(2)

    def judge(action):
        ready.wait(timeout=5)
        return decide(c, path, action, 0, design=2, note="check").status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(judge, ["accept", "reject"])) == [200, 409]
    assert len(c.get(path + "/capture").json()["history"]) == 1


def test_estimate_and_uwb(c):
    from types import SimpleNamespace
    import capture

    path = project(c)
    build(c, path)
    from contextlib import contextmanager

    with contextmanager(studio.app.dependency_overrides[studio.session])() as s:
        p = s.get(studio.Project, path.split("/")[-1])
        p.info = {**p.info, "estimate": True}
        assert "需已知比例" in capture.summary(s, p)["blockers"]
        p.info = {**p.info, "estimate": False}
        run = s.get(capture.Run, p.state["run"])
        v = s.get(accounts.Revision, (p.id, 2))
        run = SimpleNamespace(
            details={
                **run.details,
                "intent": {
                    "method": "UWB",
                    "area": [[100, 200]],
                    "sites": [[280, 400]],
                    "height": 2.6,
                },
            }
        )
        item = json.loads(capture.dataset(p, run, v, [], {"group": "test"}))
        assert item["uwb"]["height"] == 2.6
        assert item["uwb"]["area"] == [
            [round(q / p.info["frame"][2], 5) for q in [100, 200]]
        ]
        assert item["routes"] == []
