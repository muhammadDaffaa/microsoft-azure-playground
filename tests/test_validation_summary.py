"""M2 validation summary: collect_issues + POST /api/validate-topology.

One call returns every design issue (invalid IPs/CIDRs, overlaps,
duplicate IPs, missing parents/associations/connections, NSG rule
issues, peering same-VNet, route issues, invalid config), reusing
validate_topology + NSG validate_rules. Read-only, never repairs.
"""
import copy, os, sys, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app
from app.simcore import collect_issues

c = TestClient(app)

CLEAN = {"resources": [
    {"id": "v", "type": "azure.virtualNetwork",
     "config": {"address_spaces": ["10.0.0.0/16"]}},
    {"id": "s", "type": "azure.subnet", "parent_id": "v",
     "config": {"prefix": "10.0.1.0/24", "nsg_id": "n"}},
    {"id": "a", "type": "azure.networkInterface", "parent_id": "s",
     "config": {"private_ip": "10.0.1.4"}},
    {"id": "n", "type": "azure.networkSecurityGroup", "config": {"rules": []}},
], "connections": []}

BROKEN = {"resources": [
    {"id": "v", "type": "azure.virtualNetwork",
     "config": {"address_spaces": ["10.0.0.0/16", "bogus"]}},
    {"id": "s1", "type": "azure.subnet", "parent_id": "v",
     "config": {"prefix": "10.0.1.0/24", "nsg_id": "ghost"}},
    {"id": "s2", "type": "azure.subnet", "parent_id": "v",
     "config": {"prefix": "10.0.1.128/25"}},
    {"id": "orphan", "type": "azure.subnet", "parent_id": "gone",
     "config": {"prefix": "10.9.0.0/24"}},
    {"id": "a", "type": "azure.networkInterface", "parent_id": "s1",
     "config": {"private_ip": "10.0.1.4", "power_state": "melting"}},
    {"id": "b", "type": "azure.networkInterface", "parent_id": "s1",
     "config": {"private_ip": "10.0.1.4"}},
    {"id": "badip", "type": "azure.networkInterface", "parent_id": "s1",
     "config": {"private_ip": "999.0.0.1"}},
    {"id": "n", "type": "azure.networkSecurityGroup", "config": {"rules": [
        {"name": "x", "priority": 50, "direction": "inbound",
         "access": "Allow", "protocol": "tcp", "source": "bad",
         "destination": "*", "source_port": "*", "destination_port": "99999"},
        {"name": "y", "priority": 100, "direction": "inbound",
         "access": "Deny", "protocol": "*", "source": "*",
         "destination": "*", "source_port": "*", "destination_port": "*"},
        {"name": "z", "priority": 100, "direction": "inbound",
         "access": "Deny", "protocol": "*", "source": "*",
         "destination": "*", "source_port": "*", "destination_port": "*"},
    ]}},
    {"id": "rt", "type": "azure.routeTable", "config": {"routes": [
        {"name": "r1", "prefix": "0.0.0.0/0",
         "next_hop_type": "VirtualAppliance", "next_hop_ip": "nope"},
        {"name": "r2", "prefix": "not-a-cidr", "next_hop_type": "None"},
    ]}},
], "connections": [
    {"id": "p", "type": "azure.virtualNetworkPeering",
     "from": "v", "to": "v", "config": {}},
    {"id": "q", "type": "azure.virtualNetworkPeering",
     "from": "v", "to": "missing-vnet", "config": {}},
]}


def test_clean_design_has_no_issues():
    assert collect_issues(copy.deepcopy(CLEAN)) == []
    r = c.post("/api/validate-topology", json={"topology": CLEAN})
    assert r.status_code == 200, r.text
    assert r.json() == {"valid": True, "issues": []}


def test_broken_design_collects_every_category_at_once():
    topo = copy.deepcopy(BROKEN)
    issues = collect_issues(topo)
    assert topo == BROKEN  # read-only: no silent repair
    codes = {i["code"] for i in issues}
    assert {
        "invalid-cidr",          # bogus address space + route prefix
        "subnet-overlap",        # s1 vs s2
        "parent-missing",        # orphan subnet
        "association-missing",   # nsg_id ghost
        "ip-conflict",           # duplicate 10.0.1.4
        "invalid-ip",            # 999.0.0.1 + route next hop
        "invalid-config",        # power_state + peering same-VNet
        "nsg-rule-invalid",      # priority/source/port/duplicate priority
        "connection-endpoint-missing",
    } <= codes
    # Peering to itself: root cause once, no self-overlap duplicate.
    assert not [i for i in issues
                if i["code"] == "connection-overlap"
                and i["resource_id"] == "p"]
    assert all(i["severity"] == "error" and i["message"] for i in issues)


def test_endpoint_returns_issues_not_422_and_bounds_payload():
    r = c.post("/api/validate-topology", json={"topology": BROKEN})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["valid"] is False and len(body["issues"]) >= 10
    big = {"resources": [{"id": str(i)} for i in range(201)],
           "connections": []}
    assert c.post("/api/validate-topology",
                  json={"topology": big}).status_code == 422
