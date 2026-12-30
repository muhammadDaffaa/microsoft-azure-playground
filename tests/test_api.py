import os, sys, tempfile
os.environ["DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app
from app.simcore import ENGINE_VERSION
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
    h = c.get("/health").json(); assert h["scenarios"] == 5
    assert h["engine"] == ENGINE_VERSION == "simcore-0.9.0"
    assert h["checked_at"] == "2026-12-27"
    assert len(c.get("/api/components").json()["components"]) == 12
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
def test_projects_crud_and_validation():
    p = {"name":"My sim","nodes":[{"id":"a","service":"front-door","az":0,"x":50,"y":9},
                                  {"id":"b","service":"app-service","az":1,"x":17,"y":60}],
         "edges":[["a","b"]],"controls":{"waf":True},"region_a":"southeastasia",
         "region_b":"indonesiacentral","down_zones":[2],"attack":"sqli"}
    made = c.post("/api/projects", json=p); assert made.status_code == 201
    pid = made.json()["id"]
    got = c.get(f"/api/projects/{pid}").json()
    assert got["edges"] == [["a","b"]] and got["region_a"] == "southeastasia" and got["attack"] == "sqli"
    assert any(x["id"] == pid for x in c.get("/api/projects").json()["projects"])
    p["name"] = "My sim v2"
    assert c.put(f"/api/projects/{pid}", json=p).json()["name"] == "My sim v2"
    dup = c.post(f"/api/projects/{pid}/duplicate"); assert dup.status_code == 201
    assert dup.json()["name"].endswith("copy") and dup.json()["nodes"] == got["nodes"]
    # catalog-only / unknown / bad edge / bad region cannot become a simulation
    bad = dict(p, nodes=[{"id":"x","service":"nope","az":1}], edges=[])
    assert c.post("/api/projects", json=bad).status_code == 422
    cat_only = next(s["id"] for s in c.get("/api/catalog").json()["services"] if s["depth"] != "playable")
    bad = dict(p, nodes=[{"id":"x","service":cat_only,"az":1}], edges=[])
    assert c.post("/api/projects", json=bad).status_code == 422
    assert c.post("/api/projects", json=dict(p, edges=[["a","zzz"]])).status_code == 422
    assert c.post("/api/projects", json=dict(p, region_a="moon")).status_code == 422
    assert c.delete(f"/api/projects/{dup.json()['id']}").json()["deleted"] == dup.json()["id"]
    assert c.get(f"/api/projects/{dup.json()['id']}").status_code == 404
    # default hierarchy: MG -> Subscription -> RG, node rename + RG assignment
    assert got["hierarchy"]["management_groups"][0]["name"] == "Tenant Root Group"
    assert got["nodes"][1]["resource_group_id"] == "rg-app-prod"  # compute role default
def test_project_hierarchy_rename_roundtrip():
    hier = {"management_groups":[{"id":"mg1","name":"Contoso","parent_id":None},
                                 {"id":"mg2","name":"Landing Zones","parent_id":"mg1"}],
            "subscriptions":[{"id":"sub1","name":"Prod MY","management_group_id":"mg2"}],
            "resource_groups":[{"id":"rg1","name":"rg-web-my","subscription_id":"sub1",
                                "region_id":"malaysiawest"}]}
    p = {"name":"Real world","hierarchy":hier,
         "nodes":[{"id":"a","service":"application-gateway-v2","az":1,
                   "name":"appgw-prod-my-01","resource_group_id":"rg1"}],
         "edges":[],"controls":{},"region_a":"southeastasia","region_b":"indonesiacentral"}
    made = c.post("/api/projects", json=p); assert made.status_code == 201, made.text
    got = c.get(f"/api/projects/{made.json()['id']}").json()
    assert got["hierarchy"] == hier
    assert got["nodes"][0]["name"] == "appgw-prod-my-01"
    assert got["nodes"][0]["resource_group_id"] == "rg1"
    dup = c.post(f"/api/projects/{made.json()['id']}/duplicate").json()
    assert dup["hierarchy"] == hier and dup["nodes"][0]["name"] == "appgw-prod-my-01"
    # broken references / cycle / blank rename cannot save
    bad = dict(p, nodes=[dict(p["nodes"][0], resource_group_id="rg-nope")])
    assert c.post("/api/projects", json=bad).status_code == 422
    bad = dict(p, nodes=[dict(p["nodes"][0], name="  ")])
    assert c.post("/api/projects", json=bad).status_code == 422
    # RG region: missing defaults to project Region A, unknown region rejected
    no_region = {"management_groups":hier["management_groups"],
                 "subscriptions":hier["subscriptions"],
                 "resource_groups":[{"id":"rg1","name":"rg-web-my","subscription_id":"sub1"}]}
    got2 = c.post("/api/projects", json=dict(p, hierarchy=no_region)).json()
    assert got2["hierarchy"]["resource_groups"][0]["region_id"] == "southeastasia"
    bad_region = {"management_groups":hier["management_groups"],
                  "subscriptions":hier["subscriptions"],
                  "resource_groups":[{"id":"rg1","name":"rg-web-my","subscription_id":"sub1",
                                      "region_id":"moon"}]}
    assert c.post("/api/projects", json=dict(p, hierarchy=bad_region)).status_code == 422
    cyc = {"management_groups":[{"id":"a","name":"A","parent_id":"b"},
                                {"id":"b","name":"B","parent_id":"a"}],
           "subscriptions":[{"id":"s","name":"S","management_group_id":"a"}],
           "resource_groups":[{"id":"r","name":"R","subscription_id":"s"}]}
    assert c.post("/api/projects", json=dict(p, hierarchy=cyc)).status_code == 422


def test_project_landing_zone_setup_and_awaf():
    # ① Setup: MG -> Subscription -> RG chain + AWAF mode persists;
    # AWAF Prevention is authoritative for the waf control.
    hier = {"management_groups":[{"id":"mg1","name":"Contoso","parent_id":None},
                                 {"id":"mg2","name":"Landing Zones","parent_id":"mg1"}],
            "subscriptions":[{"id":"sub1","name":"Prod MY","management_group_id":"mg2"}],
            "resource_groups":[{"id":"rg1","name":"rg-web-my","subscription_id":"sub1",
                                "region_id":"malaysiawest"}]}
    setup = {"management_group_id":"mg2","subscription_id":"sub1",
             "resource_group_id":"rg1","awaf_mode":"Detection"}
    p = {"name":"Setup first","hierarchy":hier,"setup":setup,
         "nodes":[{"id":"a","service":"application-gateway-v2","az":1,
                   "resource_group_id":"rg1",
                   "config":{"sku":"WAF_v2","waf_mode":"Detection"}}],
         "edges":[],"controls":{"waf":True},
         "region_a":"malaysiawest","region_b":"indonesiacentral"}
    made = c.post("/api/projects", json=p); assert made.status_code == 201, made.text
    got = c.get(f"/api/projects/{made.json()['id']}").json()
    assert got["setup"] == setup
    assert got["controls"]["waf"] is False  # Detection logs, does not block
    dup = c.post(f"/api/projects/{made.json()['id']}/duplicate").json()
    assert dup["setup"] == setup
    # AWAF Prevention flips the control on
    prev = dict(p, setup=dict(setup, awaf_mode="Prevention"), controls={"waf":False})
    assert c.post("/api/projects", json=prev).json()["controls"]["waf"] is True
    # broken setup chain / bad AWAF mode cannot save
    bad = dict(p, setup=dict(setup, management_group_id="mg1"))  # sub not under mg1
    assert c.post("/api/projects", json=bad).status_code == 422
    bad = dict(p, setup=dict(setup, resource_group_id="rg-nope"))
    assert c.post("/api/projects", json=bad).status_code == 422
    bad = dict(p, setup=dict(setup, awaf_mode="BlockEverything"))
    assert c.post("/api/projects", json=bad).status_code == 422
    # no setup sent -> derived workload chain + AWAF from controls
    derived = c.post("/api/projects", json={
        "name":"Derived","nodes":[],"edges":[],"controls":{"waf":True}}).json()
    assert derived["setup"] == {"management_group_id":"mg-landing-zones",
        "subscription_id":"sub-production","resource_group_id":"rg-app-prod",
        "awaf_mode":"Prevention"}

def test_cutover_root_workspace_only_legacy_urls_redirect():
    # frontend/dist exists in repo checkout; root must serve workspace bundle
    r = c.get("/")
    assert r.status_code == 200 and "/workspace/assets/" in r.text
    # Legacy page URLs redirect to the current UI at / (owner decision
    # 23 Dec 2026), with or without a trailing slash.
    for path in ("/classic", "/classic/", "/workspace", "/workspace/"):
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 307, path
        assert r.headers["location"] == "/", path
    # The asset mount must survive: root bundle loads /workspace/assets/*,
    # so asset paths are served (404 here), never redirected.
    r = c.get("/workspace/assets/does-not-exist.js", follow_redirects=False)
    assert r.status_code == 404
    # Official icons stay served for the workspace frontend.
    assert c.get("/static/icons/NOTICE.txt").status_code == 200
