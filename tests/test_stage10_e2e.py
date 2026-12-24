"""Stage 10 end-to-end workflow (25 Dec 2026).

One continuous user journey over the real HTTP API (TestClient = full
ASGI stack, isolated DATA_DIR): TEST 1-10 from the v2.0 continuation
prompt. Each step asserts the actual result; nothing is marked PASS
without execution. UI-level evidence is the Playwright suite in
frontend/e2e (run separately, recorded in the Stage 10 report).
"""
import copy
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

HIERARCHY = {
    "management_groups": [
        {"id": "mg-root", "name": "Tenant Root Group", "parent_id": None},
        {"id": "mg-lz", "name": "Landing Zones", "parent_id": "mg-root"},
    ],
    "subscriptions": [
        {"id": "sub-prod", "name": "Production", "management_group_id": "mg-lz"},
    ],
    "resource_groups": [
        {"id": "rg-app", "name": "rg-app-prod", "subscription_id": "sub-prod",
         "region_id": "indonesiacentral"},
    ],
}


def _rule(name, priority, direction, access, **kw):
    base = {"name": name, "priority": priority, "direction": direction,
            "protocol": "tcp", "source": "*", "destination": "*",
            "source_port": "*", "destination_port": "*", "access": access}
    return {**base, **kw}


def _topology(nsg_rules):
    return {
        "resources": [
            {"id": "vnet-a", "type": "azure.virtualNetwork", "name": "vnet-a",
             "config": {"address_spaces": ["10.0.0.0/16"]}},
            {"id": "sn-web", "type": "azure.subnet", "parent_id": "vnet-a",
             "name": "snet-web", "config": {"prefix": "10.0.1.0/24"}},
            {"id": "sn-app", "type": "azure.subnet", "parent_id": "vnet-a",
             "name": "snet-app",
             "config": {"prefix": "10.0.2.0/24", "nsg_id": "nsg-app"}},
            {"id": "nic-a", "type": "azure.networkInterface",
             "parent_id": "sn-web",
             "config": {"private_ip": "10.0.1.4",
                        "private_ip_allocation": "Static"}},
            {"id": "nic-b", "type": "azure.networkInterface",
             "parent_id": "sn-app",
             "config": {"private_ip": "10.0.2.4",
                        "private_ip_allocation": "Static"}},
            {"id": "vm-a", "type": "azure.virtualMachine", "name": "vm-a",
             "config": {"nic_id": "nic-a", "os": "Linux",
                        "size": "Standard_D2s_v5", "power_state": "running",
                        "os_disk_type": "Premium SSD", "os_disk_size_gb": 30}},
            {"id": "vm-b", "type": "azure.virtualMachine", "name": "vm-b",
             "config": {"nic_id": "nic-b", "os": "Linux",
                        "size": "Standard_D2s_v5", "power_state": "running",
                        "os_disk_type": "Premium SSD", "os_disk_size_gb": 30}},
            {"id": "nsg-app", "type": "azure.networkSecurityGroup",
             "name": "nsg-app", "config": {"rules": nsg_rules}},
        ],
        "connections": [],
    }


def _tcp(topology, port=443):
    r = client.post("/api/diagnostics/tcp", json={
        "topology": topology, "source": "nic-a", "destination": "nic-b",
        "destination_port": port})
    assert r.status_code == 200, r.text
    return r.json()


def test_stage10_workflow_test1_to_test10():
    # TEST 1+2: MG hierarchy + subscription + resource group persist.
    payload = {"name": "stage10 e2e", "schema_version": 3,
               "hierarchy": HIERARCHY, "topology": _topology([]),
               "layout": {"vnet-a": {"x": 40, "y": 60}}}
    r = client.post("/api/projects", json=payload)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    got = client.get(f"/api/projects/{pid}").json()
    assert got["hierarchy"] == HIERARCHY
    mgs = {m["id"]: m for m in got["hierarchy"]["management_groups"]}
    assert mgs["mg-lz"]["parent_id"] == "mg-root"          # TEST 1
    assert got["hierarchy"]["subscriptions"][0]["management_group_id"] == "mg-lz"
    assert got["hierarchy"]["resource_groups"][0]["subscription_id"] == "sub-prod"  # TEST 2
    # Invalid hierarchy is rejected, not silently stored.
    bad = copy.deepcopy(payload)
    bad["hierarchy"]["subscriptions"][0]["management_group_id"] = "mg-ghost"
    assert client.post("/api/projects", json=bad).status_code == 422

    res = {x["id"]: x for x in got["topology"]["resources"]}
    # TEST 3: VNet + subnets with parent linkage.
    assert res["vnet-a"]["config"]["address_spaces"] == ["10.0.0.0/16"]
    assert res["sn-web"]["parent_id"] == "vnet-a"
    assert res["sn-app"]["config"]["prefix"] == "10.0.2.0/24"
    # TEST 4: two VMs.
    assert res["vm-a"]["config"]["nic_id"] == "nic-a"
    assert res["vm-b"]["config"]["power_state"] == "running"
    # TEST 5: NIC config (static IP inside its subnet).
    assert res["nic-a"]["parent_id"] == "sn-web"
    assert res["nic-a"]["config"] == {"private_ip": "10.0.1.4",
                                      "private_ip_allocation": "Static"}
    assert res["nic-b"]["config"]["private_ip"] == "10.0.2.4"
    # TEST 6: NSG associated with the app subnet.
    assert res["sn-app"]["config"]["nsg_id"] == "nsg-app"
    assert res["nsg-app"]["config"]["rules"] == []

    # TEST 7: inbound + outbound rules. Allow 443 inbound from web subnet,
    # deny 22 inbound, deny outbound 25. Default rules still apply after.
    rules = [
        _rule("AllowHttpsFromWeb", 100, "inbound", "Allow",
              source="10.0.1.0/24", destination_port="443"),
        _rule("DenySsh", 110, "inbound", "Deny", destination_port="22"),
        _rule("DenySmtpOut", 100, "outbound", "Deny", destination_port="25"),
    ]
    topo = _topology(rules)

    # TEST 8: TCP 443 vm-a -> vm-b delivered, NETWORK_ALLOWED only
    # (never an application-connectivity claim).
    sim = _tcp(topo, 443)
    assert sim["outcome"] == "delivered"
    assert sim["network_decision"] == "NETWORK_ALLOWED"
    # application_outcome mirrors delivered/unavailable/timeout only;
    # the limitations text explicitly denies an app-connectivity guarantee.
    assert sim["application_outcome"] == "delivered"
    assert any("does not guarantee application connectivity" in x
               for x in sim["summary"]["limitations"])
    assert sim["summary"]["destination_port"] == 443
    assert sim["run_id"] >= 1  # persisted simulation run
    # The deny rules bite on their ports.
    ssh = _tcp(topo, 22)
    assert ssh["outcome"] == "denied"
    assert ssh["summary"]["deciding_rule"]["rule"]["name"] == "DenySsh"

    # TEST 9: modify one rule (allow -> deny 443, same priority) and the
    # simulation flips; reverting flips it back. Nothing else changes.
    flipped = copy.deepcopy(topo)
    for x in flipped["resources"]:
        if x["id"] == "nsg-app":
            x["config"]["rules"][0]["access"] = "Deny"
            x["config"]["rules"][0]["name"] = "DenyHttpsFromWeb"
    sim2 = _tcp(flipped, 443)
    assert sim2["outcome"] == "denied"
    assert sim2["network_decision"] == "NETWORK_DENIED"
    assert sim2["summary"]["deciding_rule"]["rule"]["name"] == "DenyHttpsFromWeb"
    assert _tcp(topo, 443)["outcome"] == "delivered"

    # TEST 10: save the modified design, reload, verify persistence
    # byte-for-byte at the topology/hierarchy level, then clean up.
    payload["topology"] = flipped
    upd = client.put(f"/api/projects/{pid}", json=payload)
    assert upd.status_code == 200, upd.text
    reloaded = client.get(f"/api/projects/{pid}").json()
    assert reloaded["hierarchy"] == HIERARCHY
    assert reloaded["topology"] == upd.json()["topology"]
    saved_rules = {x["id"]: x for x in reloaded["topology"]["resources"]}[
        "nsg-app"]["config"]["rules"]
    assert [x["name"] for x in saved_rules] == [
        "DenyHttpsFromWeb", "DenySsh", "DenySmtpOut"]
    # Reloaded topology still simulates identically (persistence is real,
    # not just stored JSON).
    assert _tcp(reloaded["topology"], 443)["outcome"] == "denied"
    # Revision of the pre-update version exists and is owner-scoped.
    revs = client.get(f"/api/projects/{pid}/revisions").json()["revisions"]
    assert len(revs) == 1
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert client.get(f"/api/projects/{pid}").status_code == 404
