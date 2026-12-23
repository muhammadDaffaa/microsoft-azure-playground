"""Traffic/DNS/diagnostics tests — TEST_STRATEGY cases 4, 12-16 + MVP
scenarios 1-7 at simcore/API level. Behaviour basis: Microsoft Learn via
docs/architecture/NETWORK_BEHAVIOR.md (checked 23 Dec 2026)."""
import copy
import os
import sys
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient

from app.main import app
from app.simcore import (dns_lookup, effective_routes_view, http_test,
                         nsg_trace, ping, simulate_request, tcp_test,
                         traceroute)
from tests.test_simcore import rule, topo

client = TestClient(app)


def with_nsg(t, rules, subnet="sn-app"):
    t["resources"].append({"id": "nsg-1", "type": "azure.networkSecurityGroup",
                           "config": {"rules": rules}})
    for r in t["resources"]:
        if r["id"] == subnet:
            r["config"]["nsg_id"] = "nsg-1"
    return t


# Scenario 1 + case 4: basic VNet connectivity, hop sequence asserted.
def test_scenario1_basic_vnet_ping():
    r = ping(topo(), "nic-a", "nic-b")
    assert r["outcome"] == "delivered"
    kinds = [e["kind"] for e in r["events"]]
    assert kinds[0] == "nsg-evaluation"          # outbound NIC->subnet
    assert "route-selection" in kinds
    assert "stateful-return" in kinds
    assert kinds[-1] == "outcome"
    assert all(e["packet"] and e["explanation"] for e in r["events"])
    assert r["snapshot_hash"] and r["engine_version"]


# Scenarios 2+3: NSG blocking named, then fix flips outcome.
def test_scenario2_3_nsg_block_then_fix():
    t = with_nsg(topo(), [rule("DenyWeb", 100, source="10.0.1.0/24")])
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "denied" and "DenyWeb" in r["explanation"]
    inbound = [e for e in r["events"] if e["kind"] == "nsg-evaluation"][-1]
    assert inbound["evaluated"]["trace"][0]["rule"]["name"] == "DenyWeb"
    assert len(inbound["evaluated"]["trace"]) == 1  # NIC NSG not evaluated
    # Fix: allow at higher priority -> delivered (default would also allow).
    t["resources"][-1]["config"]["rules"].insert(
        0, rule("AllowWeb", 90, access="Allow", source="10.0.1.0/24"))
    # priority 90 is invalid in Azure; use 100 allow + 200 deny instead.
    t["resources"][-1]["config"]["rules"] = [
        rule("AllowWeb", 100, access="Allow", source="10.0.1.0/24"),
        rule("DenyWeb", 200, source="10.0.1.0/24")]
    assert ping(t, "nic-a", "nic-b")["outcome"] == "delivered"


# Scenario 4: UDR via appliance changes path; route selection explained.
def test_scenario4_udr_via_appliance():
    t = topo()
    t["resources"] += [
        {"id": "sn-fw", "type": "azure.subnet", "parent_id": "vnet-a",
         "config": {"prefix": "10.0.3.0/24"}},
        {"id": "nva-1", "type": "azure.virtualAppliance", "parent_id": "sn-fw",
         "config": {"private_ip": "10.0.3.4", "forwarding": True}},
        {"id": "rt-1", "type": "azure.routeTable", "config": {"routes": [
            {"name": "ViaNva", "prefix": "10.0.2.0/24",
             "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.3.4"}]}},
    ]
    t["resources"][1]["config"]["route_table_id"] = "rt-1"
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "delivered"
    assert any("virtual appliance nva-1" in e["explanation"]
               for e in r["events"])
    view = effective_routes_view(t, "sn-web", "10.0.2.4")
    assert view["selection"]["route"]["source"] == "udr"


# Scenario 5 + case 12: CIDR overlap / invalid peering -> invalid-configuration.
def test_scenario5_cidr_overlap_invalid():
    t = topo()
    t["resources"].append({"id": "vnet-b", "type": "azure.virtualNetwork",
                           "config": {"address_spaces": ["10.0.128.0/17"]}})
    t["connections"].append({"id": "peer-1",
                             "type": "azure.virtualNetworkPeering",
                             "from": "vnet-a", "to": "vnet-b", "config": {}})
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "invalid-configuration"
    assert "overlap" in r["explanation"]


def hub_spoke(with_udr=False, forwarded=True):
    def vnet(vid, space, sn, prefix, nic, ip):
        return [{"id": vid, "type": "azure.virtualNetwork",
                 "config": {"address_spaces": [space]}},
                {"id": sn, "type": "azure.subnet", "parent_id": vid,
                 "config": {"prefix": prefix}},
                {"id": nic, "type": "azure.networkInterface", "parent_id": sn,
                 "config": {"private_ip": ip}}]
    resources = (vnet("vnet-hub", "10.0.0.0/16", "sn-hub", "10.0.1.0/24",
                      "nic-hub", "10.0.1.4")
                 + vnet("vnet-a", "10.1.0.0/16", "sn-a", "10.1.1.0/24",
                        "nic-a", "10.1.1.4")
                 + vnet("vnet-b", "10.2.0.0/16", "sn-b", "10.2.1.0/24",
                        "nic-b", "10.2.1.4"))
    resources.append({"id": "nva-hub", "type": "azure.virtualAppliance",
                      "parent_id": "sn-hub",
                      "config": {"private_ip": "10.0.1.10", "forwarding": True}})
    conns = [
        {"id": "peer-ha", "type": "azure.virtualNetworkPeering",
         "from": "vnet-hub", "to": "vnet-a",
         "config": {"allow_forwarded_traffic": forwarded}},
        {"id": "peer-hb", "type": "azure.virtualNetworkPeering",
         "from": "vnet-hub", "to": "vnet-b",
         "config": {"allow_forwarded_traffic": forwarded}},
    ]
    if with_udr:
        for rt, sn, prefix in (("rt-a", "sn-a", "10.2.0.0/16"),
                               ("rt-b", "sn-b", "10.1.0.0/16")):
            resources.append({"id": rt, "type": "azure.routeTable", "config": {
                "routes": [{"name": "ViaHub", "prefix": prefix,
                            "next_hop_type": "VirtualAppliance",
                            "next_hop_ip": "10.0.1.10"}]}})
            for r in resources:
                if r["id"] == sn:
                    r["config"]["route_table_id"] = rt
    return {"resources": resources, "connections": conns}


# Scenario 6 + case 13: non-transitive failure, then UDR+appliance success.
def test_scenario6_hub_spoke():
    r = ping(hub_spoke(), "nic-a", "nic-b")
    assert r["outcome"] == "no-route"
    assert "non-transitive" in r["explanation"]
    r = ping(hub_spoke(with_udr=True), "nic-a", "nic-b")
    assert r["outcome"] == "delivered", r["explanation"]
    r = ping(hub_spoke(with_udr=True, forwarded=False), "nic-a", "nic-b")
    assert r["outcome"] == "denied" and "forwarded traffic" in r["explanation"]


def hybrid(state="connected", prefixes=("192.168.10.0/24",)):
    t = topo()
    t["resources"] += [
        {"id": "gw-1", "type": "azure.vpnGateway", "parent_id": "vnet-a",
         "config": {}},
        {"id": "lng-1", "type": "azure.localNetworkGateway",
         "config": {"gateway_ip": "203.0.113.1",
                    "address_prefixes": list(prefixes)}},
        {"id": "onprem", "type": "hybrid.onPremisesNetwork",
         "config": {"address_prefixes": ["192.168.10.0/24"]}},
        {"id": "host-1", "type": "hybrid.host", "parent_id": "onprem",
         "config": {"private_ip": "192.168.10.5", "listening_ports": [22]}},
    ]
    t["connections"] = [{"id": "vpn-1", "type": "azure.vpnConnection",
                         "from": "gw-1", "to": "lng-1",
                         "config": {"state": state}}]
    return t


# Scenario 7 + case 14: hybrid tunnel, prefix removal, tunnel down.
def test_scenario7_hybrid_vpn():
    r = ping(hybrid(), "nic-a", "host-1")
    assert r["outcome"] == "delivered", r["explanation"]
    assert any(e["kind"] == "tunnel" for e in r["events"])
    assert ping(hybrid(), "host-1", "nic-a")["outcome"] == "delivered"
    r = ping(hybrid(state="disconnected"), "nic-a", "host-1")
    assert r["outcome"] == "no-route"
    r = ping(hybrid(prefixes=()), "nic-a", "host-1")
    assert r["outcome"] == "no-route"


# DNS: private zone link success/failure, custom server, HTTP compose.
def test_dns_and_http():
    t = topo()
    t["resources"].append({"id": "zone-1", "type": "azure.privateDnsZone",
                           "config": {"linked_vnet_ids": ["vnet-a"],
                                      "records": {"app.contoso.local": "10.0.2.4"}}})
    out = dns_lookup(t, "vnet-a", "app.contoso.local")
    assert out["answer"] == "10.0.2.4" and out["outcome"] == "resolved"
    out = dns_lookup(t, "vnet-other", "app.contoso.local")
    assert out["outcome"] == "dns-failure" and "not linked" in str(out["trace"])
    r = simulate_request(t, {"kind": "ping", "source": "nic-a",
                             "destination_host": "missing.contoso.local"})
    assert r["outcome"] == "dns-failure"
    for r_ in t["resources"]:
        if r_["id"] == "nic-b":
            r_["config"]["listening_ports"] = [80]
    r = http_test(t, "nic-a", "app.contoso.local")
    assert r["outcome"] == "delivered" and r["http_status"] == 200


# TCP listening vs refused; stopped destination; silent-drop timeout.
def test_tcp_and_destination_states():
    t = topo()
    for r in t["resources"]:
        if r["id"] == "nic-b":
            r["config"]["listening_ports"] = [443]
    assert tcp_test(t, "nic-a", "nic-b", 443)["outcome"] == "delivered"
    r = tcp_test(t, "nic-a", "nic-b", 22)
    assert r["outcome"] == "destination-unavailable" and "refused" in r["explanation"]
    t2 = topo()
    for r in t2["resources"]:
        if r["id"] == "nic-b":
            r["config"]["responds"] = False
    assert ping(t2, "nic-a", "nic-b")["outcome"] == "timeout"


# Cases 15/16: determinism, replay, snapshot immutability.
def test_determinism_replay_snapshot():
    t = hub_spoke(with_udr=True)
    a = ping(copy.deepcopy(t), "nic-a", "nic-b")
    b = ping(copy.deepcopy(t), "nic-a", "nic-b")
    assert a == b
    edited = copy.deepcopy(t)
    edited["resources"][0]["config"]["address_spaces"] = ["10.9.0.0/16"]
    c = ping(edited, "nic-a", "nic-b")
    assert c["snapshot_hash"] != a["snapshot_hash"]
    assert a["outcome"] == "delivered"  # stored run unchanged by later edits
    tr = traceroute(topo(), "nic-a", "nic-b")
    assert tr["hops"] and "modelled hops" in tr["note"]


# API contract: diagnostics endpoints, 422 findings, bounds.
def test_diagnostics_api():
    body = {"topology": topo(), "source": "nic-a", "destination": "nic-b"}
    r = client.post("/api/diagnostics/ping", json=body)
    assert r.status_code == 200 and r.json()["outcome"] == "delivered"
    r = client.post("/api/diagnostics/traceroute", json=body)
    assert r.status_code == 200 and r.json()["hops"]
    r = client.post("/api/diagnostics/effective-routes", json={
        "topology": topo(), "subnet_id": "sn-web",
        "destination_ip": "10.0.2.4"})
    assert r.status_code == 200
    assert r.json()["selection"]["route"]["next_hop_type"] == "VirtualNetwork"
    r = client.post("/api/diagnostics/nsg-trace", json={
        "topology": topo(), "endpoint_id": "nic-b", "direction": "inbound",
        "packet": {"protocol": "icmp", "src_ip": "10.0.1.4",
                   "dst_ip": "10.0.2.4", "src_port": None, "dst_port": None}})
    assert r.status_code == 200 and r.json()["decision"] == "allow"
    r = client.post("/api/diagnostics/dns", json={
        "topology": topo(), "source": "vnet-a",
        "destination_host": "nope.local"})
    assert r.status_code == 200 and r.json()["outcome"] == "dns-failure"
    r = client.post("/api/diagnostics/tcp", json=body)
    assert r.status_code == 422  # destination_port required
    bad = topo()
    bad["resources"][1]["config"]["prefix"] = "10.9.1.0/24"
    r = client.post("/api/diagnostics/ping", json={
        "topology": bad, "source": "nic-a", "destination": "nic-b"})
    assert r.status_code == 422 and "findings" in str(r.json())
    r = client.post("/api/diagnostics/ping", json={
        "topology": {"resources": [{}] * 201, "connections": []},
        "source": "a", "destination": "b"})
    assert r.status_code == 422
