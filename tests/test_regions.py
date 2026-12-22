import json, os, sys, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app
from app.regions import REGIONS, availability, communication, region_availability

c = TestClient(app)
CAT = {s["id"]: s for s in json.load(open(os.path.join(
    os.path.dirname(__file__), "..", "app", "catalog.json")))}


def test_world_regions_snapshot():
    assert len(REGIONS) == 60
    assert {r["area"] for r in REGIONS} == {
        "Americas", "Europe", "Middle East", "Africa", "Asia Pacific"}
    by = {r["id"]: r for r in REGIONS}
    assert by["indonesiacentral"]["az_count"] == 3
    assert by["indonesiacentral"]["paired"] is None
    assert by["eastus2"]["az_count"] == 4
    assert by["westus"]["az_count"] == 0
    assert "preview" in by["saudiarabiaeast"]["flags"]
    h = c.get("/health").json()
    assert h["regions"] == 60 and h["scenarios"] == 5
    assert c.get("/api/regions").json()["count"] == 60


def test_availability_model_honest_labels():
    indo = region_availability("indonesiacentral", list(CAT.values()))
    assert indo["counts"]["global"] == 5
    assert indo["counts"]["available"] >= 40
    assert indo["counts"]["missing"] >= 1  # unmapped stays MISSING
    west = {r["service"]: r for r in
            region_availability("westus", list(CAT.values()))["services"]}
    # foundational everywhere, mainstream demand-driven in alternate region
    assert west["virtual-network"]["status"] == "available"
    assert west["app-service"]["status"] == "demand"
    assert west["container-apps"]["status"] == "demand"  # strategic
    assert west["front-door"]["status"] == "global"
    assert west["route-server"]["status"] == "missing"
    r = c.get("/api/regions/indonesiacentral/availability").json()
    assert r["region"]["name"] == "Indonesia Central"
    assert "not per-product" in r["model"]
    assert c.get("/api/regions/nope/availability").status_code == 404


def test_multi_region_communication_and_lab():
    comm = communication("indonesiacentral", "southeastasia")
    assert comm["paired"] is False  # Indonesia Central paired = N/A
    assert {p["id"] for p in comm["paths"]} >= {"front-door", "global-peering", "vwan"}
    assert communication("southeastasia", "eastasia")["paired"] is True
    r = c.get("/api/regions/indonesiacentral/communication/southeastasia").json()
    assert r["secondary"]["name"] == "Southeast Asia"
    scn = c.get("/api/scenarios/multi-region").json()
    assert "correct" not in scn["decisions"][0]
    pred = [o for o in scn["decisions"][0]["options"] if o.startswith("B.")][0]
    run = c.post("/api/scenarios/multi-region/run",
                 json={"prediction": pred}).json()
    assert run["grading"]["correct"] is True
    assert run["outcome_key"] == "survives"
    assert any(p["id"] == "multi-region" for p in c.get("/api/presets").json()["presets"])
