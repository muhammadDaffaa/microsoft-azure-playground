"""Phase 0 foundations: registry, schema_version/legacy upgrade, guards."""
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
P = {"name": "phase0", "nodes": [
        {"id": "a", "service": "front-door", "az": 0},
        {"id": "b", "service": "app-service", "az": 1}],
     "edges": [["a", "b"]], "controls": {},
     "region_a": "indonesiacentral", "region_b": "southeastasia"}


def test_registry_honest_status():
    r = client.get("/api/registry")
    assert r.status_code == 200
    body = r.json()
    types = {t["type"]: t for t in body["types"]}
    # 125 catalog rows (live prod catalog recovered 30 Dec 2026) + 22 network types (18 MVP + firewall, private
    # endpoint, application gateway, load balancer; simcore-0.5.0).
    assert body["count"] == 125 + 23  # + azure.managedDisk (M3)
    assert types["azure.catalog.front-door"]["capabilities"] == \
        ["VISUAL", "CONFIGURABLE"]  # playable != network-SIMULATABLE
    catalog_only = [t for t in body["types"] if t["behaviour"] == "MISSING"
                    and t["catalog_id"]]
    assert len(catalog_only) == 78
    assert "SIMULATABLE" in types["azure.networkSecurityGroup"]["capabilities"]
    assert "SIMULATABLE" in types["azure.routeTable"]["capabilities"]
    # VM became SIMULATABLE with the traffic slice (endpoint/power/ports model).
    assert "SIMULATABLE" in types["azure.virtualMachine"]["capabilities"]
    assert "SIMULATABLE" in types["azure.privateDnsZone"]["capabilities"]
    assert "SIMULATABLE" not in types["azure.publicIpAddress"]["capabilities"]


def test_legacy_project_upgrades_edges_to_visual():
    r = client.post("/api/projects", json=P)  # no schema_version = legacy v1
    assert r.status_code == 201, r.text
    proj = r.json()
    assert proj["schema_version"] == 2
    assert proj["connections"][0]["kind"] == "visual"
    assert proj["connections"][0]["from"] == {"resource": "a"}
    assert any(f["code"] == "legacy-edges-visual" for f in proj["findings"])
    got = client.get(f"/api/projects/{proj['id']}").json()
    assert got["schema_version"] == 2 and got["connections"]
    dup = client.post(f"/api/projects/{proj['id']}/duplicate")
    assert dup.status_code == 201 and dup.json()["connections"]


def test_schema_version_and_connection_validation():
    assert client.post("/api/projects",
                       json={**P, "schema_version": 99}).status_code == 422
    bad = {**P, "schema_version": 2, "edges": [],
           "connections": [{"kind": "magic", "from": {"resource": "a"},
                            "to": {"resource": "b"}}]}
    assert client.post("/api/projects", json=bad).status_code == 422
    bad2 = {**P, "schema_version": 2, "edges": [],
            "connections": [{"kind": "connectivity",
                             "from": {"resource": "ghost"},
                             "to": {"resource": "b"}}]}
    assert client.post("/api/projects", json=bad2).status_code == 422
    ok = {**P, "schema_version": 2, "edges": [],
          "connections": [{"kind": "visual", "type": "visual-link",
                           "from": {"resource": "a"}, "to": {"resource": "b"}}]}
    assert client.post("/api/projects", json=ok).status_code == 201


def test_payload_bound(monkeypatch):
    monkeypatch.setenv("MAX_BODY_BYTES", "1024")
    big = {"name": "x", "graph": {"blob": "y" * 5000}}
    assert client.post("/api/designs", json=big).status_code == 413


def test_rate_limit(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_SIMULATE_PER_MIN", "3")
    headers = {"Cookie": "pg_session=rate-limit-test-token-00000001"}
    payload = {"nodes": [{"service": "front-door", "az": 0}], "mode": "flow"}
    codes = [client.post("/api/simulate", json=payload,
                         headers=headers).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and 429 in codes[3:]
