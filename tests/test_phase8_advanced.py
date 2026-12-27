"""Phase 8: project version history (owner-scoped, restore undoable)."""
import os, sys, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
os.environ["PUBLIC_SESSIONS"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app

def _project(name):
    return {"name": name, "schema_version": 3,
            "topology": {"resources": [], "connections": []}, "layout": {}}

def test_revision_snapshot_list_restore_and_isolation():
    a, b = TestClient(app), TestClient(app)
    pid = a.post("/api/projects", json=_project("v1")).json()["id"]
    assert a.get(f"/api/projects/{pid}/revisions").json()["count"] == 0
    a.put(f"/api/projects/{pid}", json=_project("v2"))
    revs = a.get(f"/api/projects/{pid}/revisions").json()["revisions"]
    assert len(revs) == 1 and revs[0]["name"] == "v1"
    assert revs[0]["resource_count"] == 0 and revs[0]["created_at"] > 0
    # other session cannot see or restore
    assert b.get(f"/api/projects/{pid}/revisions").status_code == 404
    assert b.post(f"/api/projects/{pid}/revisions/{revs[0]['id']}/restore").status_code == 404
    r = a.post(f"/api/projects/{pid}/revisions/{revs[0]['id']}/restore")
    assert r.status_code == 200 and r.json()["name"] == "v1"
    # restore returns the new save-conflict token, matching the project
    assert r.json()["updated_at"] == a.get(f"/api/projects/{pid}").json()["updated_at"]
    assert a.get(f"/api/projects/{pid}").json()["name"] == "v1"
    # restore snapshotted v2, so it is itself undoable
    names = [x["name"] for x in a.get(f"/api/projects/{pid}/revisions").json()["revisions"]]
    assert names[0] == "v2"
