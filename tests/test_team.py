import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
import studio, accounts
from sqlalchemy.orm import Session


@pytest.fixture
def team(tmp_path):
    db = create_engine("sqlite:///" + str(tmp_path / "team.db"))
    studio.Base.metadata.create_all(db)
    accounts.Base.metadata.create_all(db)
    with Session(db) as s:
        accounts.insert(
            s,
            accounts.Create(name="owner", password="only-fake-test-123", role="admin"),
            "local",
        )

    def override():
        with Session(db) as s:
            yield s

    studio.app.dependency_overrides[studio.session] = override
    yield TestClient(studio.app, headers={"X-Studio": "1"})
    studio.app.dependency_overrides.clear()
    db.dispose()


def test_roles_and_restore(team):
    c = team
    assert c.get("/api/projects").status_code == 401
    cred = {"name": "owner", "password": "only-fake-test-123"}
    assert c.post("/api/login", json=cred).status_code == 200
    assert (
        c.post(
            "/api/team", json={**cred, "role": "field", "name": "worker"}
        ).status_code
        == 200
    )
    p = c.post("/api/projects", data={"name": "sample", "demo": "true"}).json()
    path = "/api/projects/" + p["id"]
    state = dict(
        points=[dict(id="B", kind="BL", floor="全景", xy=[90, 200])],
        intent={},
        reason="save",
        revision=1,
    )
    assert c.put(path, json=state).status_code == 200
    assert c.post(path + "/history/2/approve").status_code == 200
    assert (
        c.post(path + "/history/1/restore?revision=2").json()["state"]["points"] == []
    )
    assert len(c.get(path + "/history").json()) == 3
    assert c.post("/api/logout").status_code == 200
    assert c.get(path + "/map").status_code == 401
    assert c.post("/api/login", json={**cred, "name": "worker"}).status_code == 200
    assert c.get("/api/team").status_code == 403
    assert c.post(path + "/history/2/restore?revision=3").status_code == 403
    assert c.post(path + "/plan", json={}).status_code == 403
    assert c.put(path, json={**state, "revision": 3}).status_code == 200
    assert c.post(path + "/experience?base=2&revision=4").status_code == 403
    assert c.delete(path + "/experience").status_code == 403
