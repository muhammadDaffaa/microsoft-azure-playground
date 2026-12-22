import os, sys, tempfile
os.environ["DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
def test_health_catalog():
    h = c.get("/health").json(); assert h["status"] == "ok" and h["playable"] >= 40
    assert c.get("/api/catalog", params={"depth":"playable"}).json()["count"] == h["playable"]
    assert c.get("/api/catalog/front-door").json()["az_model"] == "nonregional-global"
    assert c.get("/api/catalog/nope").status_code == 404
def test_design_roundtrip_and_validate():
    g = {"nodes":[{"service":"virtual-machines","az":2}],"controls":{}}
    d = c.post("/api/designs", json={"name":"t","graph":g}).json()
    assert c.get(f"/api/designs/{d['id']}").json()["graph"] == g
    f = c.post("/api/validate", json=g).json()["findings"]
    assert any("single AZ" in x["msg"] for x in f)
