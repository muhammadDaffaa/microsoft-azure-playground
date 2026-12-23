"""Anonymous session isolation (public deployment, no login).

Run standalone: PUBLIC_SESSIONS=1 python3 tests/test_public_sessions.py
Two TestClients = two browsers; neither may see/overwrite the other's
projects or designs. Also runnable under pytest if env is set first.
"""
import os, sys, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
os.environ["PUBLIC_SESSIONS"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app

P = {"name": "Alice sim",
     "nodes": [{"id": "a", "service": "front-door", "az": 0, "x": 50, "y": 9}],
     "edges": [], "controls": {}, "region_a": "indonesiacentral",
     "region_b": "southeastasia", "down_zones": [], "attack": "sqli"}


def test_session_isolation():
    a, b = TestClient(app), TestClient(app)
    made = a.post("/api/projects", json=P)
    assert made.status_code == 201, made.text
    assert "pg_session" in a.cookies  # anonymous cookie issued, no login
    pid = made.json()["id"]
    assert [x["id"] for x in a.get("/api/projects").json()["projects"]] == [pid]
    # Other browser: list empty, direct read/update/delete/duplicate 404
    assert b.get("/api/projects").json()["projects"] == []
    assert b.get(f"/api/projects/{pid}").status_code == 404
    assert b.put(f"/api/projects/{pid}", json=dict(P, name="hijack")).status_code == 404
    assert b.post(f"/api/projects/{pid}/duplicate").status_code == 404
    assert b.delete(f"/api/projects/{pid}").status_code == 404
    # Owner untouched; same-name project in other session is separate
    assert a.get(f"/api/projects/{pid}").json()["name"] == "Alice sim"
    other = b.post("/api/projects", json=P).json()
    assert other["id"] != pid
    assert [x["id"] for x in b.get("/api/projects").json()["projects"]] == [other["id"]]
    # Designs scoped the same way
    d = a.post("/api/designs", json={"name": "d1", "graph": {"nodes": []}}).json()
    assert b.get("/api/designs").json()["designs"] == []
    assert b.get(f"/api/designs/{d['id']}").status_code == 404
    # Runs scoped
    scn = a.get("/api/scenarios/az2-down-web").json()
    pred = scn["decisions"][0]["options"][1]
    assert a.post("/api/scenarios/az2-down-web/run",
                  json={"prediction": pred}).status_code == 200
    assert len(a.get("/api/runs").json()["runs"]) == 1
    assert b.get("/api/runs").json()["runs"] == []


if __name__ == "__main__":
    test_session_isolation()
    print("session isolation OK")
