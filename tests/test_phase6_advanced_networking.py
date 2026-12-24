"""Phase 6 Advanced Networking acceptance set (24 Dec 2026).

Canvas now authors what simcore already evaluated: VNet peering
connections + route tables with UDRs. Locked behaviour: peering carries
spoke<->hub, peering is non-transitive spoke<->spoke, UDR via hub
appliance + forwarded traffic fixes it, a decisive UDR None drops, and
route/peering shape errors are validation findings, never silent.
"""
import copy

from app.simcore import ping, tcp_test, validate_topology
from tests.test_simcore import topo
from tests.test_traffic import hub_spoke


def test_peering_spoke_to_hub_delivered():
    r = tcp_test(hub_spoke(), "nic-a", "nic-hub", 443)
    assert r["outcome"] == "delivered", r["explanation"]
    assert r["network_decision"] == "NETWORK_ALLOWED"


def test_peering_non_transitive_then_udr_forwarded_fixes():
    assert ping(hub_spoke(), "nic-a", "nic-b")["outcome"] == "no-route"
    assert ping(hub_spoke(with_udr=True), "nic-a", "nic-b")["outcome"] \
        == "delivered"
    denied = ping(hub_spoke(with_udr=True, forwarded=False), "nic-a", "nic-b")
    assert denied["outcome"] == "denied"
    assert "forwarded traffic" in denied["explanation"]


def test_peering_access_off_blocks():
    t = hub_spoke()
    t["connections"][0]["config"]["allow_virtual_network_access"] = False
    assert tcp_test(t, "nic-a", "nic-hub", 443)["outcome"] != "delivered"


def test_udr_none_is_decisive_and_removal_flips():
    t = topo()
    t["resources"].append({"id": "rt-1", "type": "azure.routeTable", "config": {
        "routes": [{"name": "DropApp", "prefix": "10.0.2.0/24",
                    "next_hop_type": "None"}]}})
    for r in t["resources"]:
        if r["id"] == "sn-web":
            r["config"]["route_table_id"] = "rt-1"
    assert tcp_test(t, "nic-a", "nic-b", 443)["outcome"] != "delivered"
    t2 = copy.deepcopy(t)
    t2["resources"][-1]["config"]["routes"] = []
    assert tcp_test(t2, "nic-a", "nic-b", 443)["outcome"] == "delivered"


def test_route_shape_findings():
    t = topo()
    t["resources"].append({"id": "rt-1", "type": "azure.routeTable", "config": {
        "routes": [
            {"name": "BadHop", "prefix": "10.9.0.0/16",
             "next_hop_type": "Teleport"},
            {"name": "NoIp", "prefix": "10.8.0.0/16",
             "next_hop_type": "VirtualAppliance"},
            {"name": "Dup1", "prefix": "10.7.0.0/16",
             "next_hop_type": "Internet"},
            {"name": "Dup2", "prefix": "10.7.0.0/16",
             "next_hop_type": "None"},
            {"name": "BadPrefix", "prefix": "10.6.0.0/33",
             "next_hop_type": "Internet"},
        ]}})
    codes = [f["code"] for f in validate_topology(t)]
    assert codes.count("invalid-config") >= 3  # hop, appliance IP, duplicate
    assert "invalid-cidr" in codes


def test_peering_self_loop_finding():
    t = topo()
    t["connections"].append({"id": "peer-self",
                             "type": "azure.virtualNetworkPeering",
                             "from": "vnet-a", "to": "vnet-a", "config": {}})
    assert "invalid-config" in {f["code"] for f in validate_topology(t)}
