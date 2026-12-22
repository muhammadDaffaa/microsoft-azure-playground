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
    cat = c.get("/api/catalog").json()["services"]
    # scope derives from validated az_model only; catalog-only stays MISSING
    assert all(x["scope"] == ("global" if x["az_model"].startswith("nonregional") else "regional")
               for x in cat if x["depth"] == "playable")
    assert all(x["scope"] == "missing" for x in cat if x["depth"] != "playable")
    assert c.get("/api/catalog/application-gateway-v2").json()["scope"] == "regional"
    assert c.get("/api/catalog/nope").status_code == 404
def test_design_roundtrip_and_validate():
    g = {"nodes":[{"service":"virtual-machines","az":2}],"controls":{}}
    d = c.post("/api/designs", json={"name":"t","graph":g}).json()
    assert c.get(f"/api/designs/{d['id']}").json()["graph"] == g
    f = c.post("/api/validate", json=g).json()["findings"]
    assert any("single AZ" in x["msg"] for x in f)
def test_scenarios_components_runs():
    h = c.get("/health").json(); assert h["scenarios"] == 5 and h["engine"] == "dynamic-v2"
    assert len(c.get("/api/components").json()["components"]) == 10
    scn = c.get("/api/scenarios/az2-down-web").json()
    assert "correct" not in scn["decisions"][0]  # no answer leak pre-prediction
    pred = scn["decisions"][0]["options"][1]
    r = c.post("/api/scenarios/az2-down-web/run", json={"prediction": pred}).json()
    assert r["grading"]["correct"] is True and r["run_id"] >= 1
    assert c.get("/api/runs").json()["runs"][0]["scenario_id"] == "az2-down-web"
    sim = c.post("/api/simulate", json={"nodes":[{"id":"a","service":"app-service","az":1}],
                                        "mode":"attack","attack":"sqli","controls":{"waf":True}}).json()
    assert sim["outcome"]["blocked"] is True
    assert c.post("/api/simulate", json={"nodes":[],"mode":"attack","attack":"nope"}).status_code == 422
    lz = c.get("/api/scenarios/azure-landing-zone").json()
    assert lz["title"] == "Azure Landing Zone" and "correct" not in lz["decisions"][0]
    assert any(p["id"] == "landing-zone" for p in c.get("/api/presets").json()["presets"])
