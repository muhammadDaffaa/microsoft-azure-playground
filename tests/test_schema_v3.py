"""Project schema v3: nested topology + layout, additive over v1/v2."""
import copy
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
from fastapi.testclient import TestClient

from app.main import PROJECT_SCHEMA_VERSION, app

client = TestClient(app)

V3 = {
    "name": "hub-spoke v3",
    "schema_version": 3,
    "topology": {
        "resources": [
            {"id": "vnet-hub", "type": "azure.virtualNetwork", "name": "vnet-hub",
             "config": {"address_spaces": ["10.0.0.0/16"]}},
            {"id": "sn-web", "type": "azure.subnet", "parent_id": "vnet-hub",
             "name": "snet-web",
             "config": {"prefix": "10.0.1.0/24", "nsg_id": "nsg-web",
                        "route_table_id": "rt-web"}},
            {"id": "nic-web", "type": "azure.networkInterface",
             "parent_id": "sn-web", "config": {"private_ip": "10.0.1.4"}},
            {"id": "vm-web", "type": "azure.virtualMachine",
             "config": {"nic_id": "nic-web", "power_state": "running"}},
            {"id": "nsg-web", "type": "azure.networkSecurityGroup",
             "config": {"rules": []}},
            {"id": "rt-web", "type": "azure.routeTable",
             "config": {"routes": [], "propagate_gateway_routes": True}},
            {"id": "vnet-spoke", "type": "azure.virtualNetwork",
             "config": {"address_spaces": ["10.1.0.0/16"]}},
            {"id": "peer-hub-spoke", "type": "azure.virtualNetworkPeering",
             "config": {"allow_virtual_network_access": True}},
            {"id": "app", "type": "azure.catalog.app-service", "config": {}},
        ],
        "connections": [
            {"id": "peer-1", "type": "azure.virtualNetworkPeering",
             "from": "vnet-hub", "to": "vnet-spoke", "config": {}},
            {"id": "assoc-nsg", "type": "association",
             "from": "sn-web", "to": "nsg-web"},
        ],
    },
    "layout": {"vnet-hub": {"x": 40, "y": 60}, "sn-web": {"x": 80.5, "y": 120},
               "nic-web": {"x": 120, "y": 180}},
}


def _by_id(topology):
    return {r["id"]: r for r in topology["resources"]}


def test_v3_nested_save_reload_parent_preserved():
    assert PROJECT_SCHEMA_VERSION == 3
    r = client.post("/api/projects", json=V3)
    assert r.status_code == 201, r.text
    proj = r.json()
    assert proj["schema_version"] == 3
    # Legacy fields present-but-empty so the old UI does not crash.
    assert proj["nodes"] == [] and proj["edges"] == [] \
        and proj["connections"] == []
    got = client.get(f"/api/projects/{proj['id']}")
    assert got.status_code == 200, got.text
    got = got.json()
    assert got["schema_version"] == 3
    assert got["topology"] == proj["topology"]
    assert got["layout"] == V3["layout"]
    res = _by_id(got["topology"])
    assert res["sn-web"]["parent_id"] == "vnet-hub"
    assert res["nic-web"]["parent_id"] == "sn-web"
    assert res["vnet-hub"]["parent_id"] is None
    assert res["sn-web"]["config"]["nsg_id"] == "nsg-web"
    conns = {c["id"]: c for c in got["topology"]["connections"]}
    assert conns["peer-1"]["from"] == "vnet-hub"
    assert conns["peer-1"]["to"] == "vnet-spoke"
    assert conns["assoc-nsg"]["config"] == {}  # defaulted


def test_v3_export_reimport_roundtrip():
    made = client.post("/api/projects", json=V3).json()
    exported = client.get(f"/api/projects/{made['id']}").json()
    # Client-side export/import: re-POST the GET payload verbatim
    # (extra id/timestamps are ignored by the model).
    r = client.post("/api/projects", json=exported)
    assert r.status_code == 201, r.text
    again = client.get(f"/api/projects/{r.json()['id']}").json()
    assert again["schema_version"] == 3
    assert again["topology"] == exported["topology"]
    assert again["layout"] == exported["layout"]
    assert again["name"] == exported["name"]


def test_v3_update_and_duplicate():
    made = client.post("/api/projects", json=V3).json()
    changed = copy.deepcopy(V3)
    changed["name"] = "hub-spoke v3 renamed"
    changed["layout"]["vnet-hub"] = {"x": 1, "y": 2}
    r = client.put(f"/api/projects/{made['id']}", json=changed)
    assert r.status_code == 200, r.text
    assert r.json()["layout"]["vnet-hub"] == {"x": 1, "y": 2}
    dup = client.post(f"/api/projects/{made['id']}/duplicate")
    assert dup.status_code == 201, dup.text
    dup = dup.json()
    assert dup["id"] != made["id"] and dup["name"].endswith(" copy")
    assert dup["schema_version"] == 3
    assert dup["topology"] == changed["topology"] or \
        _by_id(dup["topology"])["nic-web"]["parent_id"] == "sn-web"
    assert dup["layout"] == changed["layout"]
    got = client.get(f"/api/projects/{dup['id']}").json()
    assert got["topology"] == dup["topology"] and got["layout"] == dup["layout"]


def test_v3_validation_rejects():
    def bad(mutate):
        payload = copy.deepcopy(V3)
        mutate(payload)
        return client.post("/api/projects", json=payload).status_code

    # Unknown resource type (not in registry).
    assert bad(lambda p: p["topology"]["resources"][0].update(
        type="azure.notARealThing")) == 422
    assert bad(lambda p: p["topology"]["resources"][0].update(
        type="virtualNetwork")) == 422  # undotted legacy name
    # Duplicate resource / connection ids.
    assert bad(lambda p: p["topology"]["resources"].append(
        dict(p["topology"]["resources"][0]))) == 422
    assert bad(lambda p: p["topology"]["connections"].append(
        dict(p["topology"]["connections"][0]))) == 422
    # Parent MISSING / parent cycle.
    assert bad(lambda p: p["topology"]["resources"][1].update(
        parent_id="ghost")) == 422
    assert bad(lambda p: p["topology"]["resources"][0].update(
        parent_id="sn-web")) == 422
    # Connection endpoint MISSING / self-connection.
    assert bad(lambda p: p["topology"]["connections"][0].update(
        to="ghost")) == 422
    assert bad(lambda p: p["topology"]["connections"][0].update(
        to="vnet-hub")) == 422
    # config must be an object (resource and connection).
    assert bad(lambda p: p["topology"]["resources"][0].update(
        config=["10.0.0.0/16"])) == 422
    assert bad(lambda p: p["topology"]["connections"][0].update(
        config="peered")) == 422
    # Layout for unknown resource / non-numeric position.
    assert bad(lambda p: p["layout"].update(ghost={"x": 1, "y": 2})) == 422
    assert bad(lambda p: p["layout"].update(**{"vnet-hub": {"x": "40"}})) == 422
    # v3 without topology; topology under a legacy version; legacy fields
    # mixed into v3.
    assert client.post("/api/projects", json={
        "name": "no topo", "schema_version": 3}).status_code == 422
    assert bad(lambda p: p.update(schema_version=2)) == 422
    assert bad(lambda p: p.update(nodes=[
        {"id": "a", "service": "front-door", "az": 0}])) == 422


def test_v3_limits():
    resources = [{"id": f"r{i}", "type": "azure.virtualNetwork", "config": {}}
                 for i in range(201)]
    r = client.post("/api/projects", json={
        "name": "too many resources", "schema_version": 3,
        "topology": {"resources": resources, "connections": []}, "layout": {}})
    assert r.status_code == 422, r.text
    resources = resources[:200]  # exactly at the limit is accepted
    connections = [{"id": f"c{i}", "type": "azure.virtualNetworkPeering",
                    "from": "r0", "to": "r1", "config": {}}
                   for i in range(401)]
    r = client.post("/api/projects", json={
        "name": "too many connections", "schema_version": 3,
        "topology": {"resources": resources, "connections": connections},
        "layout": {}})
    assert r.status_code == 422, r.text
    r = client.post("/api/projects", json={
        "name": "at limit", "schema_version": 3,
        "topology": {"resources": resources,
                     "connections": connections[:400]}, "layout": {}})
    assert r.status_code == 201, r.text


def test_v1_v2_still_work_and_stay_v2():
    v2 = {"name": "legacy v2", "schema_version": 2,
          "nodes": [{"id": "a", "service": "front-door", "az": 0},
                    {"id": "b", "service": "app-service", "az": 1}],
          "edges": [],
          "connections": [{"id": "c1", "kind": "visual", "type": "visual-link",
                           "from": {"resource": "a"},
                           "to": {"resource": "b"}, "config": {}}],
          "controls": {}, "region_a": "indonesiacentral",
          "region_b": "southeastasia"}
    r = client.post("/api/projects", json=v2)
    assert r.status_code == 201, r.text
    assert r.json()["schema_version"] == 2  # not relabelled v3
    got = client.get(f"/api/projects/{r.json()['id']}").json()
    assert got["schema_version"] == 2 and got["connections"][0]["id"] == "c1"
    assert "topology" not in got
    dup = client.post(f"/api/projects/{r.json()['id']}/duplicate")
    assert dup.status_code == 201 and dup.json()["schema_version"] == 2

    v1 = {k: v for k, v in v2.items() if k not in ("schema_version",
                                                   "connections")}
    v1["edges"] = [["a", "b"]]
    r = client.post("/api/projects", json=v1)
    assert r.status_code == 201, r.text
    assert r.json()["schema_version"] == 2
    assert r.json()["connections"][0]["kind"] == "visual"
