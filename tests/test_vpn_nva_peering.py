"""M3 VPN/NVA canvas backend: gateway-subnet/LNG/peering-transit
validation (plain), tunnel state + NVA forwarding honoured by traffic,
LNG test-host hybrid path. Basis: Microsoft Learn VPN Gateway settings
(GatewaySubnet name, /27 or larger recommended), peering gateway
transit (useRemoteGateways rules) — checked 27 Dec 2026."""
import copy
import os
import sys
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.simcore import collect_issues, ping, validate_topology


def hybrid(state="connected", prefixes=("192.168.10.0/24",),
           gateway_subnet=True, subnet_prefix="10.0.255.0/27", sku="VpnGw1AZ"):
    resources = [
        {"id": "vnet-a", "type": "azure.virtualNetwork", "name": "vnet-a",
         "config": {"address_spaces": ["10.0.0.0/16"]}},
        {"id": "sn-web", "type": "azure.subnet", "parent_id": "vnet-a",
         "name": "sn-web", "config": {"prefix": "10.0.1.0/24"}},
        {"id": "nic-a", "type": "azure.networkInterface",
         "parent_id": "sn-web", "name": "nic-a",
         "config": {"private_ip": "10.0.1.4"}},
        {"id": "gw-1", "type": "azure.vpnGateway", "parent_id": "vnet-a",
         "name": "gw-1", "config": {"sku": sku}},
        {"id": "lng-1", "type": "azure.localNetworkGateway", "name": "lng-1",
         "config": {"gateway_ip": "203.0.113.1",
                    "address_prefixes": list(prefixes),
                    "test_host_ip": "192.168.10.5"}},
    ]
    if gateway_subnet:
        resources.append(
            {"id": "sn-gw", "type": "azure.subnet", "parent_id": "vnet-a",
             "name": "GatewaySubnet", "config": {"prefix": subnet_prefix}})
    return {"resources": resources,
            "connections": [{"id": "vpn-1", "type": "azure.vpnConnection",
                             "from": "gw-1", "to": "lng-1",
                             "config": {"state": state}}]}


def codes(issues):
    return [i["code"] for i in issues]


def test_hybrid_path_connected_delivered_both_ways():
    t = hybrid()
    assert validate_topology(copy.deepcopy(t)) == []
    assert collect_issues(copy.deepcopy(t)) == []
    r = ping(t, "nic-a", "192.168.10.5")
    assert r["outcome"] == "delivered", r["explanation"]
    assert any(e["kind"] == "tunnel" for e in r["events"])
    # Destination by LNG id resolves to its modelled test host.
    assert ping(hybrid(), "nic-a", "lng-1")["outcome"] == "delivered"
    assert ping(hybrid(), "lng-1", "nic-a")["outcome"] == "delivered"


def test_hybrid_path_disconnected_no_route_and_warning():
    t = hybrid(state="disconnected")
    assert ping(t, "nic-a", "192.168.10.5")["outcome"] == "no-route"
    issues = collect_issues(copy.deepcopy(t))
    assert "vpn-tunnel-disconnected" in codes(issues)
    assert all(i["severity"] == "warning" for i in issues)


def test_gateway_subnet_missing_and_small_are_warnings():
    issues = collect_issues(hybrid(gateway_subnet=False))
    hit = [i for i in issues if i["code"] == "gateway-subnet-missing"]
    assert hit and hit[0]["severity"] == "warning"
    assert "GatewaySubnet" in hit[0]["message"]
    # Warning only: modelled traffic still follows tunnel state.
    assert ping(hybrid(gateway_subnet=False),
                "nic-a", "192.168.10.5")["outcome"] == "delivered"
    issues = collect_issues(hybrid(subnet_prefix="10.0.255.0/28"))
    assert "gateway-subnet-small" in codes(issues)
    # Wrong name does not count as the gateway subnet.
    t = hybrid()
    for r in t["resources"]:
        if r["id"] == "sn-gw":
            r["name"] = "sn-gateway"
    assert "gateway-subnet-missing" in codes(collect_issues(t))


def test_lng_prefix_validation_plain():
    t = hybrid(prefixes=("192.168.10.5/24",))
    issues = validate_topology(t)
    assert any(i["code"] == "invalid-cidr" and "on-premises" in i["message"]
               for i in issues)
    t = hybrid(prefixes=())
    assert "lng-prefixes-missing" in codes(collect_issues(t))
    assert ping(t, "nic-a", "192.168.10.5")["outcome"] == "no-route"
    # Test host outside the advertised prefixes is an error.
    t = hybrid(prefixes=("192.168.20.0/24",))
    assert any("test host" in i["message"]
               for i in validate_topology(t))
    # LNG prefix overlapping the VNet is rejected on the connection.
    t = hybrid(prefixes=("10.0.9.0/24",))
    assert "connection-overlap" in codes(validate_topology(t))


def test_vpn_gateway_sku_and_connection_state_validated():
    assert validate_topology(hybrid(sku="VpnGw9")) != []
    t = hybrid(state="flapping")
    assert any("tunnel state" in i["message"]
               for i in validate_topology(t))


def nva_topology(forwarding=True):
    return {"resources": [
        {"id": "vnet-a", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.0.0.0/16"]}},
        {"id": "sn-web", "type": "azure.subnet", "parent_id": "vnet-a",
         "name": "sn-web",
         "config": {"prefix": "10.0.1.0/24", "route_table_id": "rt-1"}},
        {"id": "sn-app", "type": "azure.subnet", "parent_id": "vnet-a",
         "name": "sn-app", "config": {"prefix": "10.0.2.0/24"}},
        {"id": "sn-nva", "type": "azure.subnet", "parent_id": "vnet-a",
         "name": "sn-nva", "config": {"prefix": "10.0.3.0/24"}},
        {"id": "nic-a", "type": "azure.networkInterface",
         "parent_id": "sn-web", "config": {"private_ip": "10.0.1.4"}},
        {"id": "nic-b", "type": "azure.networkInterface",
         "parent_id": "sn-app", "config": {"private_ip": "10.0.2.4"}},
        {"id": "nva-1", "type": "azure.virtualAppliance",
         "parent_id": "sn-nva",
         "config": {"private_ip": "10.0.3.4", "forwarding": forwarding}},
        {"id": "rt-1", "type": "azure.routeTable", "config": {"routes": [
            {"name": "ViaNva", "prefix": "10.0.2.0/24",
             "next_hop_type": "VirtualAppliance",
             "next_hop_ip": "10.0.3.4"}]}},
    ], "connections": []}


def test_nva_forwarding_flag_honoured():
    r = ping(nva_topology(True), "nic-a", "nic-b")
    assert r["outcome"] == "delivered", r["explanation"]
    assert any("virtual appliance nva-1" in e["explanation"]
               for e in r["events"])
    r = ping(nva_topology(False), "nic-a", "nic-b")
    assert r["outcome"] == "destination-unavailable"
    assert "not forwarding" in r["explanation"]
    assert "nva-forwarding-off" in codes(collect_issues(nva_topology(False)))


def test_nva_ip_validation():
    t = nva_topology()
    for r in t["resources"]:
        if r["id"] == "nva-1":
            r["config"]["private_ip"] = "10.0.9.4"
    assert "ip-outside-subnet" in codes(validate_topology(t))
    t = nva_topology()
    for r in t["resources"]:
        if r["id"] == "nva-1":
            r["config"]["private_ip"] = "10.0.1.4"  # nic-a's address
    assert "ip-conflict" in codes(validate_topology(t))


def peering_topology(from_half=None, to_half=None, hub_gateway=False,
                     extra_peerings=()):
    resources = [
        {"id": "vnet-hub", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.0.0.0/16"]}},
        {"id": "vnet-spoke", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.1.0.0/16"]}},
        {"id": "vnet-other", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.2.0.0/16"]}},
    ]
    if hub_gateway:
        resources.append({"id": "gw-1", "type": "azure.vpnGateway",
                          "parent_id": "vnet-hub", "config": {}})
    cfg = {}
    if from_half is not None:
        cfg["from"] = from_half
    if to_half is not None:
        cfg["to"] = to_half
    conns = [{"id": "peer-hs", "type": "azure.virtualNetworkPeering",
              "from": "vnet-hub", "to": "vnet-spoke", "config": cfg}]
    conns += list(extra_peerings)
    return {"resources": resources, "connections": conns}


def test_peering_transit_conflicts_plain():
    # Both flags on one half.
    t = peering_topology(
        from_half={"allow_gateway_transit": True,
                   "use_remote_gateways": True})
    issues = validate_topology(t)
    assert "peering-gateway-transit-conflict" in codes(issues)
    assert any("one or the other" in i["message"] for i in issues)
    # Use remote gateways while owning a gateway.
    t = peering_topology(from_half={"use_remote_gateways": True},
                         hub_gateway=True)
    assert any("already has its own" in i["message"]
               for i in validate_topology(t))
    # Two peerings using remote gateways for the same VNet.
    t = peering_topology(
        to_half={"use_remote_gateways": True},
        extra_peerings=[{"id": "peer-os",
                         "type": "azure.virtualNetworkPeering",
                         "from": "vnet-other", "to": "vnet-spoke",
                         "config": {"to": {"use_remote_gateways": True}}}])
    assert any("only one peering" in i["message"]
               for i in validate_topology(t))
    # Incomplete transit is a plain warning, not a simulation blocker.
    t = peering_topology(to_half={"use_remote_gateways": True})
    assert validate_topology(copy.deepcopy(t)) == []
    issues = collect_issues(t)
    assert "peering-gateway-transit-incomplete" in codes(issues)
    # Correct directional pair: no conflict, no warning (hub has gateway).
    t = peering_topology(from_half={"allow_gateway_transit": True},
                         to_half={"use_remote_gateways": True},
                         hub_gateway=True)
    assert collect_issues(t) == [
        i for i in collect_issues(t)
        if i["code"] == "gateway-subnet-missing"]


def test_peering_flag_types_validated():
    t = peering_topology(from_half={"allow_forwarded_traffic": "yes"})
    assert any("must be true or false" in i["message"]
               for i in validate_topology(t))
