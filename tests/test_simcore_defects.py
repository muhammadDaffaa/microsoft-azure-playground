"""B1 defect regressions D1-D7 + UDP + snapshot-hash engine version.

Each test names the defect it pins. Behaviour basis: task spec B1
(Azure semantics per docs/architecture/NETWORK_BEHAVIOR.md).
"""
import hashlib
import json

from app.simcore import (ENGINE_VERSION, effective_routes, evaluate_nsg,
                         select_route, simulate_request, snapshot_hash)
from app.simcore import traffic as traffic_module
from app.simcore.topology import virtual_network_tag_prefixes


def rule(name, priority, direction="inbound", access="Deny", **kw):
    base = {"name": name, "priority": priority, "direction": direction,
            "protocol": "*", "source": "*", "destination": "*",
            "source_port": "*", "destination_port": "*", "access": access}
    return {**base, **kw}


def vnet(vid, space, sn, prefix, nic, ip, nic_cfg=None, sn_cfg=None):
    return [
        {"id": vid, "type": "azure.virtualNetwork",
         "config": {"address_spaces": [space]}},
        {"id": sn, "type": "azure.subnet", "parent_id": vid,
         "config": {"prefix": prefix, **(sn_cfg or {})}},
        {"id": nic, "type": "azure.networkInterface", "parent_id": sn,
         "config": {"private_ip": ip, **(nic_cfg or {})}},
    ]


def basic(nic_b_cfg=None, sn_b_cfg=None, extra=(), connections=()):
    """One VNet, web + app subnets/NICs."""
    resources = [
        {"id": "vnet-a", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.0.0.0/16"]}},
        {"id": "sn-web", "type": "azure.subnet", "parent_id": "vnet-a",
         "config": {"prefix": "10.0.1.0/24"}},
        {"id": "sn-app", "type": "azure.subnet", "parent_id": "vnet-a",
         "config": {"prefix": "10.0.2.0/24", **(sn_b_cfg or {})}},
        {"id": "nic-a", "type": "azure.networkInterface", "parent_id": "sn-web",
         "config": {"private_ip": "10.0.1.4"}},
        {"id": "nic-b", "type": "azure.networkInterface", "parent_id": "sn-app",
         "config": {"private_ip": "10.0.2.4", **(nic_b_cfg or {})}},
        *extra,
    ]
    return {"resources": resources, "connections": list(connections)}


def hub_spoke(peer_ha=None, peer_hb=None, nva_cfg=None, sn_hub_cfg=None):
    """Hub NVA + spokes A/B, UDRs via hub NVA both ways."""
    resources = (
        vnet("vnet-hub", "10.0.0.0/16", "sn-hub", "10.0.1.0/24",
             "nic-hub", "10.0.1.4", sn_cfg=sn_hub_cfg)
        + vnet("vnet-a", "10.1.0.0/16", "sn-a", "10.1.1.0/24",
               "nic-a", "10.1.1.4", sn_cfg={"route_table_id": "rt-a"})
        + vnet("vnet-b", "10.2.0.0/16", "sn-b", "10.2.1.0/24",
               "nic-b", "10.2.1.4", sn_cfg={"route_table_id": "rt-b"}))
    resources += [
        {"id": "nva-hub", "type": "azure.virtualAppliance", "parent_id": "sn-hub",
         "config": {"private_ip": "10.0.1.10", "forwarding": True,
                    **(nva_cfg or {})}},
        {"id": "rt-a", "type": "azure.routeTable", "config": {"routes": [
            {"name": "ViaHub", "prefix": "10.2.0.0/16",
             "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.1.10"}]}},
        {"id": "rt-b", "type": "azure.routeTable", "config": {"routes": [
            {"name": "ViaHub", "prefix": "10.1.0.0/16",
             "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.1.10"}]}},
    ]
    conns = [
        {"id": "peer-ha", "type": "azure.virtualNetworkPeering",
         "from": "vnet-hub", "to": "vnet-a",
         "config": peer_ha if peer_ha is not None
         else {"allow_forwarded_traffic": True}},
        {"id": "peer-hb", "type": "azure.virtualNetworkPeering",
         "from": "vnet-hub", "to": "vnet-b",
         "config": peer_hb if peer_hb is not None
         else {"allow_forwarded_traffic": True}},
    ]
    return {"resources": resources, "connections": conns}


def ping(t, source, destination):
    return simulate_request(t, {"kind": "ping", "source": source,
                                "destination": destination})


# ---------------------------------------------------------------- D1
def test_d1_vm_to_public_external_tcp443_delivered_no_return_walk():
    r = simulate_request(basic(), {"kind": "tcp", "source": "nic-a",
                                   "destination": "8.8.8.8",
                                   "destination_port": 443})
    assert r["outcome"] == "delivered", r["explanation"]
    assert not any(e["kind"] == "stateful-return" for e in r["events"])
    assert any("Internet" in e["explanation"] for e in r["events"])


def test_d1_external_inbound_to_nic_public_ip_resolved_and_nsg_gated():
    nsg = {"id": "nsg-app", "type": "azure.networkSecurityGroup",
           "config": {"rules": [rule("AllowHttps", 100, access="Allow",
                                     protocol="tcp", source="Internet",
                                     destination_port="443")]}}
    t = basic(nic_b_cfg={"public_ip": "20.0.0.5", "listening_ports": [443]},
              sn_b_cfg={"nsg_id": "nsg-app"}, extra=[nsg])
    r = simulate_request(t, {"kind": "tcp", "source": "203.0.113.9",
                             "destination": "20.0.0.5",
                             "destination_port": 443})
    assert r["outcome"] == "delivered", r["explanation"]
    # Same public IP, NSG without the allow: default DenyAllInBound.
    nsg["config"]["rules"] = []
    r = simulate_request(t, {"kind": "tcp", "source": "203.0.113.9",
                             "destination": "20.0.0.5",
                             "destination_port": 443})
    assert r["outcome"] == "denied" and "DenyAllInBound" in r["explanation"]


def test_d1_external_inbound_to_vm_config_public_ip():
    vm = {"id": "vm-b", "type": "azure.virtualMachine",
          "config": {"nic_id": "nic-b", "public_ip": "20.0.0.6",
                     "listening_ports": [22]}}
    nsg = {"id": "nsg-app", "type": "azure.networkSecurityGroup",
           "config": {"rules": [rule("AllowSsh", 100, access="Allow",
                                     protocol="tcp", destination_port="22")]}}
    t = basic(sn_b_cfg={"nsg_id": "nsg-app"}, extra=[vm, nsg])
    r = simulate_request(t, {"kind": "tcp", "source": "203.0.113.9",
                             "destination": "20.0.0.6",
                             "destination_port": 22})
    assert r["outcome"] == "delivered", r["explanation"]


def test_d1_external_to_private_without_public_ip_no_route():
    r = simulate_request(basic(), {"kind": "tcp", "source": "203.0.113.9",
                                   "destination": "nic-b",
                                   "destination_port": 443})
    assert r["outcome"] == "no-route", r["explanation"]


# ---------------------------------------------------------------- D2
def test_d2_virtual_network_tag_is_per_vnet():
    t = hub_spoke()
    hub = virtual_network_tag_prefixes(t, "vnet-hub")
    a = virtual_network_tag_prefixes(t, "vnet-a")
    assert set(hub) == {"10.0.0.0/16", "10.1.0.0/16", "10.2.0.0/16"}
    # Spoke A: own + peered hub only; unpeered spoke B excluded.
    assert set(a) == {"10.1.0.0/16", "10.0.0.0/16"}
    ctx_a = {"virtual_network_prefixes": a}
    pkt = {"protocol": "icmp", "src_ip": "10.2.1.4", "dst_ip": "10.1.1.4",
           "src_port": None, "dst_port": None}
    # B is not VirtualNetwork from A's perspective: default deny, and an
    # Internet-source rule is what would match it.
    out = evaluate_nsg([], "inbound", pkt, ctx_a)
    assert out["decision"] == "deny" and out["rule"]["name"] == "DenyAllInBound"
    allow_inet = [rule("AllowInet", 100, access="Allow", source="Internet")]
    assert evaluate_nsg(allow_inet, "inbound", pkt, ctx_a)["decision"] == "allow"


def test_d2_connected_onprem_in_virtual_network_tag_not_internet():
    t = gateway_transit_topology()
    hub = virtual_network_tag_prefixes(t, "vnet-hub")
    spoke = virtual_network_tag_prefixes(t, "vnet-spoke")
    assert "192.168.10.0/24" in hub          # direct VPN
    assert "192.168.10.0/24" in spoke        # via gateway transit
    ctx = {"virtual_network_prefixes": spoke}
    pkt = {"protocol": "icmp", "src_ip": "192.168.10.5",
           "dst_ip": "10.1.1.4", "src_port": None, "dst_port": None}
    out = evaluate_nsg([], "inbound", pkt, ctx)
    assert out["decision"] == "allow"
    assert out["rule"]["name"] == "AllowVnetInBound"
    # Internet tag must not match connected on-prem.
    deny_inet = [rule("DenyInet", 100, access="Deny", source="Internet")]
    out = evaluate_nsg(deny_inet, "inbound", pkt, ctx)
    assert out["rule"]["name"] != "DenyInet"


def test_d2_simulate_unpeered_spoke_source_is_not_virtual_network():
    # Deny VirtualNetwork-source inbound at B; traffic from unpeered A via
    # hub NVA must not match it (A is not in B's VirtualNetwork tag).
    nsg = {"id": "nsg-b", "type": "azure.networkSecurityGroup",
           "config": {"rules": [
               rule("DenyVnet", 100, source="VirtualNetwork"),
               rule("AllowAny", 200, access="Allow")]}}
    t = hub_spoke()
    t["resources"].append(nsg)
    for r in t["resources"]:
        if r["id"] == "sn-b":
            r["config"]["nsg_id"] = "nsg-b"
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "delivered", r["explanation"]


# ---------------------------------------------------------------- D3
def test_d3_forwarded_traffic_read_from_receiving_half():
    # Receiving halves (spokes) allow, sending half (hub) denies: delivered.
    t = hub_spoke(
        peer_ha={"from": {"allow_forwarded_traffic": False},
                 "to": {"allow_forwarded_traffic": True}},
        peer_hb={"from": {"allow_forwarded_traffic": False},
                 "to": {"allow_forwarded_traffic": True}})
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "delivered", r["explanation"]
    # Receiving half of B denies even though hub half allows: denied.
    t = hub_spoke(
        peer_ha={"from": {"allow_forwarded_traffic": True},
                 "to": {"allow_forwarded_traffic": True}},
        peer_hb={"from": {"allow_forwarded_traffic": True},
                 "to": {"allow_forwarded_traffic": False}})
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "denied" and "forwarded" in r["explanation"]


# ---------------------------------------------------------------- D4
def test_d4_nva_subnet_nsg_inbound_and_outbound_evaluated():
    deny_in = {"id": "nsg-hub", "type": "azure.networkSecurityGroup",
               "config": {"rules": [rule("DenyTransitIn", 100,
                                         source="10.1.0.0/16",
                                         destination="10.2.0.0/16")]}}
    t = hub_spoke(sn_hub_cfg={"nsg_id": "nsg-hub"})
    t["resources"].append(deny_in)
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "denied" and "DenyTransitIn" in r["explanation"]

    deny_out = {"id": "nsg-hub", "type": "azure.networkSecurityGroup",
                "config": {"rules": [rule("DenyTransitOut", 100,
                                          direction="outbound",
                                          source="10.1.0.0/16",
                                          destination="10.2.0.0/16")]}}
    t = hub_spoke(sn_hub_cfg={"nsg_id": "nsg-hub"})
    t["resources"].append(deny_out)
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "denied" and "DenyTransitOut" in r["explanation"]


def test_d4_appliance_nsg_evaluated_when_forwarding():
    nsg = {"id": "nsg-nva", "type": "azure.networkSecurityGroup",
           "config": {"rules": [rule("DenyAtAppliance", 100,
                                     source="10.1.0.0/16")]}}
    t = hub_spoke(nva_cfg={"nsg_id": "nsg-nva"})
    t["resources"].append(nsg)
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "denied" and "DenyAtAppliance" in r["explanation"]


# ---------------------------------------------------------------- D5
def gateway_transit_topology(use_remote=True, allow_transit=True):
    resources = (
        vnet("vnet-hub", "10.0.0.0/16", "sn-hub", "10.0.1.0/24",
             "nic-hub", "10.0.1.4")
        + vnet("vnet-spoke", "10.1.0.0/16", "sn-spoke", "10.1.1.0/24",
               "nic-spoke", "10.1.1.4"))
    resources += [
        {"id": "gw-1", "type": "azure.vpnGateway", "parent_id": "vnet-hub",
         "config": {}},
        {"id": "lng-1", "type": "azure.localNetworkGateway",
         "config": {"gateway_ip": "203.0.113.1",
                    "address_prefixes": ["192.168.10.0/24"]}},
        {"id": "onprem", "type": "hybrid.onPremisesNetwork",
         "config": {"address_prefixes": ["192.168.10.0/24"]}},
        {"id": "host-1", "type": "hybrid.host", "parent_id": "onprem",
         "config": {"private_ip": "192.168.10.5"}},
    ]
    conns = [
        {"id": "peer-hs", "type": "azure.virtualNetworkPeering",
         "from": "vnet-hub", "to": "vnet-spoke",
         "config": {"from": {"allow_gateway_transit": allow_transit},
                    "to": {"use_remote_gateways": use_remote}}},
        {"id": "vpn-1", "type": "azure.vpnConnection",
         "from": "gw-1", "to": "lng-1", "config": {"state": "connected"}},
    ]
    return {"resources": resources, "connections": conns}


def test_d5_gateway_transit_routes_and_traffic_both_ways():
    t = gateway_transit_topology()
    sel = select_route(effective_routes(t, "sn-spoke"), "192.168.10.5")
    assert sel["route"]["next_hop_type"] == "VirtualNetworkGateway", sel
    r = ping(t, "nic-spoke", "host-1")
    assert r["outcome"] == "delivered", r["explanation"]
    r = ping(t, "host-1", "nic-spoke")
    assert r["outcome"] == "delivered", r["explanation"]


def test_d5_gateway_transit_requires_both_halves():
    for kw in ({"use_remote": False}, {"allow_transit": False}):
        t = gateway_transit_topology(**kw)
        sel = select_route(effective_routes(t, "sn-spoke"), "192.168.10.5")
        assert sel["route"]["next_hop_type"] == "None", (kw, sel)
        assert ping(t, "nic-spoke", "host-1")["outcome"] == "no-route"
        assert ping(t, "host-1", "nic-spoke")["outcome"] == "no-route"


# ---------------------------------------------------------------- D6
def test_d6_udr_appliance_in_unpeered_vnet_no_route():
    resources = (
        vnet("vnet-a", "10.1.0.0/16", "sn-a", "10.1.1.0/24",
             "nic-a", "10.1.1.4", sn_cfg={"route_table_id": "rt-a"})
        + vnet("vnet-b", "10.2.0.0/16", "sn-b", "10.2.1.0/24",
               "nic-b", "10.2.1.4")
        + vnet("vnet-c", "10.3.0.0/16", "sn-c", "10.3.1.0/24",
               "nic-c", "10.3.1.4"))
    resources += [
        {"id": "nva-c", "type": "azure.virtualAppliance", "parent_id": "sn-c",
         "config": {"private_ip": "10.3.1.10", "forwarding": True}},
        {"id": "rt-a", "type": "azure.routeTable", "config": {"routes": [
            {"name": "ViaC", "prefix": "10.2.0.0/16",
             "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.3.1.10"}]}},
    ]
    # A peered with B (destination) but NOT with C (appliance).
    conns = [{"id": "peer-ab", "type": "azure.virtualNetworkPeering",
              "from": "vnet-a", "to": "vnet-b",
              "config": {"allow_forwarded_traffic": True}}]
    t = {"resources": resources, "connections": conns}
    r = ping(t, "nic-a", "nic-b")
    assert r["outcome"] == "no-route", r["explanation"]
    assert "peering" in r["explanation"]


# ---------------------------------------------------------------- D7
def _route(prefix, hop, source):
    return {"prefix": prefix, "next_hop_type": hop, "source": source,
            "next_hop_ip": None, "name": None}


def test_d7_bgp_more_specific_does_not_beat_virtual_network_system():
    routes = [_route("10.0.0.0/16", "VirtualNetwork", "system"),
              _route("10.0.1.0/24", "VirtualNetworkGateway", "bgp"),
              _route("0.0.0.0/0", "Internet", "system")]
    sel = select_route(routes, "10.0.1.4")
    assert sel["route"]["source"] == "system"
    assert sel["route"]["next_hop_type"] == "VirtualNetwork"
    # Peering VirtualNetwork route is protected the same way.
    routes[0] = _route("10.0.0.0/16", "VirtualNetwork", "peering")
    assert select_route(routes, "10.0.1.4")["route"]["source"] == "peering"
    # Same prefix: BGP still cannot override the VirtualNetwork route.
    routes = [_route("10.0.0.0/16", "VirtualNetwork", "system"),
              _route("10.0.0.0/16", "VirtualNetworkGateway", "bgp")]
    assert select_route(routes, "10.0.1.4")["route"]["source"] == "system"


def test_d7_udr_still_lpm_and_bgp_still_beats_none():
    routes = [_route("10.0.0.0/16", "VirtualNetwork", "system"),
              _route("10.0.1.0/24", "VirtualNetworkGateway", "bgp"),
              _route("10.0.1.0/25", "VirtualAppliance", "udr")]
    assert select_route(routes, "10.0.1.4")["route"]["source"] == "udr"
    # BGP more specific than the RFC1918 None system route still wins.
    routes = [_route("192.168.0.0/16", "None", "system"),
              _route("192.168.10.0/24", "VirtualNetworkGateway", "bgp"),
              _route("0.0.0.0/0", "Internet", "system")]
    sel = select_route(routes, "192.168.10.5")
    assert sel["route"]["source"] == "bgp"


# ---------------------------------------------------------------- UDP
def test_udp_kind_default_port_53_and_listening_check():
    t = basic(nic_b_cfg={"listening_ports": [53]})
    r = simulate_request(t, {"kind": "udp", "source": "nic-a",
                             "destination": "nic-b"})
    assert r["outcome"] == "delivered", r["explanation"]
    pkt = r["events"][0]["packet"]
    assert pkt["protocol"] == "udp" and pkt["dst_port"] == 53
    assert pkt["src_port"] is not None
    # Not listening on the requested UDP port: refused/unavailable.
    r = simulate_request(t, {"kind": "udp", "source": "nic-a",
                             "destination": "nic-b",
                             "destination_port": 123})
    assert r["outcome"] == "destination-unavailable"
    assert "UDP 123" in r["explanation"]
    # UDP to a public external resolver egresses like TCP (D1).
    r = simulate_request(basic(), {"kind": "udp", "source": "nic-a",
                                   "destination": "8.8.8.8"})
    assert r["outcome"] == "delivered", r["explanation"]


# ---------------------------------------------------------------- hash
def test_engine_version_and_snapshot_hash_includes_it(monkeypatch):
    assert ENGINE_VERSION == "simcore-0.4.0"
    t, req = basic(), {"kind": "ping", "source": "nic-a",
                       "destination": "nic-b"}
    old_style = hashlib.sha256(json.dumps(
        {"topology": t, "request": req}, sort_keys=True,
        separators=(",", ":"), default=str).encode()).hexdigest()
    assert snapshot_hash(t, req) != old_style
    before = snapshot_hash(t, req)
    with monkeypatch.context() as m:
        m.setattr(traffic_module, "ENGINE_VERSION", "simcore-9.9.9")
        assert snapshot_hash(t, req) != before
    r = ping(basic(), "nic-a", "nic-b")
    assert r["engine_version"] == "simcore-0.4.0"


def test_public_ip_bool_config_is_not_an_address_and_dns_kind():
    # Catalog config may carry public_ip as a bool flag; that is not an
    # address and must not open inbound Internet access by itself.
    t = basic(nic_b_cfg={"public_ip": True})
    r = simulate_request(t, {"kind": "tcp", "source": "203.0.113.9",
                             "destination": "nic-b", "destination_port": 443})
    assert r["outcome"] == "no-route"
    # kind=dns is a UDP/53-shaped request and must not crash on ports.
    t = basic(extra=[{"id": "zone-1", "type": "azure.privateDnsZone",
                      "config": {"linked_vnet_ids": ["vnet-a"],
                                 "records": {"app.local": "10.0.2.4"}}}])
    r = simulate_request(t, {"kind": "dns", "source": "nic-a",
                             "destination": "app.local"})
    assert r["outcome"] == "delivered", r["explanation"]
