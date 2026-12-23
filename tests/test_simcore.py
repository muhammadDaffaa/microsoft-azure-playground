"""Simcore slice tests — mapped to docs/engineering/TEST_STRATEGY.md cases
1-3, 5-11 + determinism. Behaviour basis: Microsoft Learn via
docs/architecture/NETWORK_BEHAVIOR.md (checked 23 Dec 2026)."""
import copy

import pytest

from app.simcore import (allocate_ip, effective_routes, evaluate_flow,
                         evaluate_nsg, is_reserved, parse_network, select_route,
                         validate_rules, validate_topology)

CTX = {"virtual_network_prefixes": ["10.0.0.0/16", "10.1.0.0/16"]}


def topo():
    return {
        "resources": [
            {"id": "vnet-a", "type": "azure.virtualNetwork",
             "config": {"address_spaces": ["10.0.0.0/16"]}},
            {"id": "sn-web", "type": "azure.subnet", "parent_id": "vnet-a",
             "config": {"prefix": "10.0.1.0/24"}},
            {"id": "sn-app", "type": "azure.subnet", "parent_id": "vnet-a",
             "config": {"prefix": "10.0.2.0/24"}},
            {"id": "nic-a", "type": "azure.networkInterface", "parent_id": "sn-web",
             "config": {"private_ip": "10.0.1.4"}},
            {"id": "nic-b", "type": "azure.networkInterface", "parent_id": "sn-app",
             "config": {"private_ip": "10.0.2.4"}},
        ],
        "connections": [],
    }


def rule(name, priority, direction="inbound", access="Deny", **kw):
    base = {"name": name, "priority": priority, "direction": direction,
            "protocol": "*", "source": "*", "destination": "*",
            "source_port": "*", "destination_port": "*", "access": access}
    return {**base, **kw}


# Case 1: CIDR math + reserved addresses excluded from allocation.
def test_cidr_and_reserved_allocation():
    assert str(parse_network("10.0.1.0/24")) == "10.0.1.0/24"
    with pytest.raises(ValueError, match="host bits"):
        parse_network("10.0.1.5/24")
    with pytest.raises(ValueError):
        parse_network("not-a-cidr")
    assert allocate_ip("10.0.1.0/24") == "10.0.1.4"  # .0-.3 reserved
    assert allocate_ip("10.0.1.0/24", used=["10.0.1.4"]) == "10.0.1.5"
    assert is_reserved("10.0.1.1", "10.0.1.0/24")
    assert is_reserved("10.0.1.255", "10.0.1.0/24")
    assert not is_reserved("10.0.1.4", "10.0.1.0/24")


# Case 2: invalid subnet rejected with reason.
def test_invalid_subnet_findings():
    t = topo()
    t["resources"][1]["config"]["prefix"] = "10.9.1.0/24"  # outside VNet
    codes = {f["code"] for f in validate_topology(t)}
    assert "subnet-outside-vnet" in codes
    t = topo()
    t["resources"][2]["config"]["prefix"] = "10.0.1.128/25"  # sibling overlap
    assert "subnet-overlap" in {f["code"] for f in validate_topology(t)}
    t = topo()
    t["resources"][3]["config"]["private_ip"] = "10.0.1.1"  # reserved
    assert "ip-reserved" in {f["code"] for f in validate_topology(t)}
    t = topo()
    t["resources"][4]["config"]["private_ip"] = "10.0.1.4"  # conflict + outside
    codes = {f["code"] for f in validate_topology(t)}
    assert {"ip-conflict", "ip-outside-subnet"} <= codes
    assert validate_topology(topo()) == []


# Case 3: overlapping spaces rejected for peering/VPN.
def test_peering_overlap_rejected():
    t = topo()
    t["resources"].append({"id": "vnet-b", "type": "azure.virtualNetwork",
                           "config": {"address_spaces": ["10.0.128.0/17"]}})
    t["connections"].append({"id": "peer-1", "type": "azure.virtualNetworkPeering",
                             "from": "vnet-a", "to": "vnet-b", "config": {}})
    assert "connection-overlap" in {f["code"] for f in validate_topology(t)}


# Cases 5/6: inbound deny named + NIC not evaluated; default allow path.
def test_nsg_inbound_deny_and_default_allow():
    pkt = {"protocol": "icmp", "src_ip": "10.0.1.4", "dst_ip": "10.0.2.4",
           "src_port": None, "dst_port": None}
    deny = [rule("DenyWeb", 100, source="10.0.1.0/24")]
    out = evaluate_flow(deny, [], "inbound", pkt, CTX)
    assert out["decision"] == "deny"
    assert out["trace"][0]["rule"]["name"] == "DenyWeb"
    assert len(out["trace"]) == 1 and "not evaluated" in out["explanation"]
    # No custom rules: AllowVnetInBound (65000) allows intra-VNet.
    out = evaluate_flow([], [], "inbound", pkt, CTX)
    assert out["decision"] == "allow"
    assert out["trace"][0]["rule"]["name"] == "AllowVnetInBound"
    # Internet source hits DenyAllInBound.
    pkt_inet = {**pkt, "src_ip": "203.0.113.9"}
    out = evaluate_nsg([], "inbound", pkt_inet, CTX)
    assert out["decision"] == "deny" and out["rule"]["name"] == "DenyAllInBound"
    # Custom allow overrides the default deny for that port.
    allow_ssh = [rule("AllowSSH", 100, access="Allow", protocol="tcp",
                      destination_port="22")]
    pkt_ssh = {"protocol": "tcp", "src_ip": "203.0.113.9", "dst_ip": "10.0.2.4",
               "src_port": 50000, "dst_port": 22}
    assert evaluate_nsg(allow_ssh, "inbound", pkt_ssh, CTX)["decision"] == "allow"


# Case 7: outbound deny, NIC evaluated first.
def test_nsg_outbound_order():
    pkt = {"protocol": "tcp", "src_ip": "10.0.1.4", "dst_ip": "203.0.113.9",
           "src_port": 50000, "dst_port": 443}
    nic_deny = [rule("DenyHttpsOut", 100, direction="outbound",
                     protocol="tcp", destination_port="443")]
    out = evaluate_flow([], nic_deny, "outbound", pkt, CTX)
    assert out["decision"] == "deny"
    assert out["trace"][0]["scope"] == "nic" and len(out["trace"]) == 1
    # Default outbound: internet allowed.
    assert evaluate_flow([], [], "outbound", pkt, CTX)["decision"] == "allow"


# Case 8: priority order + duplicate priority rejected.
def test_nsg_priority():
    pkt = {"protocol": "tcp", "src_ip": "203.0.113.9", "dst_ip": "10.0.2.4",
           "src_port": 50000, "dst_port": 80}
    rules = [rule("AllowLater", 200, access="Allow"),
             rule("DenyFirst", 100, access="Deny")]
    assert evaluate_nsg(rules, "inbound", pkt, CTX)["rule"]["name"] == "DenyFirst"
    assert validate_rules([rule("A", 100), rule("B", 100)])
    assert validate_rules([rule("A", 99)])
    assert validate_rules([rule("A", 65000)])  # reserved for defaults
    assert validate_rules([rule("A", 100, access="Allow")]) == []


# Case 9: subnet + NIC both must allow; stateful return.
def test_nsg_both_must_allow_and_stateful():
    pkt = {"protocol": "icmp", "src_ip": "10.0.1.4", "dst_ip": "10.0.2.4",
           "src_port": None, "dst_port": None}
    allow = [rule("AllowAll", 100, access="Allow")]
    deny = [rule("DenyAll", 100, access="Deny")]
    assert evaluate_flow(allow, allow, "inbound", pkt, CTX)["decision"] == "allow"
    assert evaluate_flow(allow, deny, "inbound", pkt, CTX)["decision"] == "deny"
    assert evaluate_flow(deny, allow, "inbound", pkt, CTX)["decision"] == "deny"
    assert evaluate_flow(None, None, "inbound", pkt, CTX)["decision"] == "allow"
    out = evaluate_flow(deny, deny, "inbound", pkt, CTX, established=True)
    assert out["decision"] == "allow" and out["stateful_return"] is True


# Case 10/11: UDR LPM, precedence, missing route.
def test_routing_lpm_precedence_and_no_route():
    t = topo()
    routes = effective_routes(t, "sn-web")
    sel = select_route(routes, "10.0.2.4")
    assert sel["route"]["next_hop_type"] == "VirtualNetwork"
    sel = select_route(routes, "192.168.10.5")  # RFC1918 -> None system route
    assert sel["route"]["next_hop_type"] == "None"
    assert "no route" in sel["explanation"]
    sel = select_route(routes, "203.0.113.9")
    assert sel["route"]["next_hop_type"] == "Internet"
    # UDR more specific than system None wins by longest prefix.
    t["resources"].append({"id": "rt-1", "type": "azure.routeTable", "config": {
        "routes": [{"name": "ToOnPrem", "prefix": "192.168.10.0/24",
                    "next_hop_type": "VirtualAppliance",
                    "next_hop_ip": "10.0.3.4"}]}})
    t["resources"][1]["config"]["route_table_id"] = "rt-1"
    sel = select_route(effective_routes(t, "sn-web"), "192.168.10.5")
    assert sel["route"]["source"] == "udr"
    assert sel["route"]["next_hop_ip"] == "10.0.3.4"
    # Same prefix: UDR beats BGP beats system.
    same = [{"prefix": "10.1.0.0/16", "next_hop_type": "None", "source": "system"},
            {"prefix": "10.1.0.0/16", "next_hop_type": "VirtualNetworkGateway",
             "source": "bgp"},
            {"prefix": "10.1.0.0/16", "next_hop_type": "VirtualAppliance",
             "source": "udr"}]
    assert select_route(same, "10.1.0.5")["route"]["source"] == "udr"
    assert select_route(same[:2], "10.1.0.5")["route"]["source"] == "bgp"
    # Duplicate UDR prefix rejected.
    t["resources"][-1]["config"]["routes"].append(
        {"prefix": "192.168.10.0/24", "next_hop_type": "Internet"})
    with pytest.raises(ValueError, match="duplicate UDR"):
        effective_routes(t, "sn-web")


def test_routing_peering_and_gateway_propagation():
    t = topo()
    t["resources"] += [
        {"id": "vnet-b", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.1.0.0/16"]}},
        {"id": "lng-1", "type": "azure.localNetworkGateway",
         "config": {"address_prefixes": ["192.168.10.0/24"]}},
        {"id": "gw-1", "type": "azure.vpnGateway", "parent_id": "vnet-a",
         "config": {}},
    ]
    t["connections"] = [
        {"id": "peer-1", "type": "azure.virtualNetworkPeering",
         "from": "vnet-a", "to": "vnet-b", "config": {}},
        {"id": "vpn-1", "type": "azure.vpnConnection",
         "from": "gw-1", "to": "lng-1", "config": {"state": "connected"}},
    ]
    routes = effective_routes(t, "sn-web")
    assert select_route(routes, "10.1.0.5")["route"]["source"] == "peering"
    assert select_route(routes, "192.168.10.5")["route"]["source"] == "gateway"
    # Tunnel down: gateway route withdrawn, falls back to None.
    t["connections"][1]["config"]["state"] = "disconnected"
    sel = select_route(effective_routes(t, "sn-web"), "192.168.10.5")
    assert sel["route"]["next_hop_type"] == "None"
    # Propagate-gateway-routes off suppresses even when connected.
    t["connections"][1]["config"]["state"] = "connected"
    t["resources"].append({"id": "rt-1", "type": "azure.routeTable",
                           "config": {"routes": [],
                                      "propagate_gateway_routes": False}})
    t["resources"][1]["config"]["route_table_id"] = "rt-1"
    sel = select_route(effective_routes(t, "sn-web"), "192.168.10.5")
    assert sel["route"]["next_hop_type"] == "None"


def test_determinism():
    t = topo()
    a = effective_routes(copy.deepcopy(t), "sn-web")
    b = effective_routes(copy.deepcopy(t), "sn-web")
    assert a == b
    pkt = {"protocol": "icmp", "src_ip": "10.0.1.4", "dst_ip": "10.0.2.4",
           "src_port": None, "dst_port": None}
    assert evaluate_flow([], [], "inbound", pkt, CTX) == \
        evaluate_flow([], [], "inbound", pkt, CTX)
    assert validate_topology(copy.deepcopy(t)) == validate_topology(t)
