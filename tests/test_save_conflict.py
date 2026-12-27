"""M2-1 optimistic concurrency: stale PUT -> 409, never silent overwrite."""
import os, sys, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)
P = {"name": "Conflict lab", "schema_version": 3,
     "topology": {"resources": [], "connections": []}, "layout": {}}


def test_save_conflict_flow():
    made = c.post("/api/projects", json=P)
    assert made.status_code == 201, made.text
    pid, t0 = made.json()["id"], made.json()["updated_at"]
    assert t0

    # Correct token: update succeeds and returns the new token.
    ok = c.put(f"/api/projects/{pid}",
               json=dict(P, name="v2", expected_updated_at=t0))
    assert ok.status_code == 200, ok.text
    t1 = ok.json()["updated_at"]
    assert t1 > t0
    # Transport field is never stored in the document.
    assert "expected_updated_at" not in c.get(f"/api/projects/{pid}").json()

    # Stale token (another tab still holding t0): 409 + current revision,
    # stored project untouched.
    stale = c.put(f"/api/projects/{pid}",
                  json=dict(P, name="stale overwrite", expected_updated_at=t0))
    assert stale.status_code == 409, stale.text
    detail = stale.json()["detail"]
    assert detail["code"] == "save-conflict"
    assert detail["current_updated_at"] == t1
    assert detail["current_name"] == "v2"
    assert c.get(f"/api/projects/{pid}").json()["name"] == "v2"

    # If-Match header works as the token too (quoted or bare).
    hdr = c.put(f"/api/projects/{pid}", json=dict(P, name="v3"),
                headers={"If-Match": f'"{t1}"'})
    assert hdr.status_code == 200, hdr.text
    t2 = hdr.json()["updated_at"]
    assert c.put(f"/api/projects/{pid}", json=dict(P, name="x"),
                 headers={"If-Match": str(t1)}).status_code == 409

    # Legacy client without any token: still allowed (backward compat).
    legacy = c.put(f"/api/projects/{pid}", json=dict(P, name="legacy v4"))
    assert legacy.status_code == 200, legacy.text
    assert legacy.json()["updated_at"] > t2

    # Conflict check happens before revision snapshot: the stale attempts
    # above added no revisions (only v2, v3, legacy saves snapshot).
    revs = c.get(f"/api/projects/{pid}/revisions").json()
    assert revs["count"] == 3, revs

    # Unknown project with a token is 404, not 409.
    assert c.put("/api/projects/999999",
                 json=dict(P, expected_updated_at=t0)).status_code == 404
