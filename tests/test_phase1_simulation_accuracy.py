"""Phase 1 simulation accuracy (28 Dec 2026): protocol Any
normalisation completion, service-endpoint routes, arm_type registry.

Basis (Microsoft Learn, checked 28 Dec 2026):
- NSG rule protocol: TCP/UDP/ICMP/Any; ARM spelling of Any is "*".
- Azure Firewall network rules accept protocol Any (ARM: protocols
  array, e.g. ["Any"], ["TCP", "UDP"]).
- "Azure virtual network traffic routing": service-endpoint routes
  (next hop VirtualNetworkServiceEndpoint, only on the subnet where
  the endpoint is enabled) are preferred over more specific BGP
  routes and "can't be overridden, even when you use a route table".
- "Azure virtual network service endpoints": supported services are
  named Microsoft.* (Microsoft.Storage, Microsoft.Sql, ...);
  "Service endpoint routes override any BGP or user-defined routes
  (UDRs) for the address prefix match of an Azure service."
  Service prefixes are Microsoft-managed public IPs: this model
  never invents them, so an endpoint matches only modelled prefixes
  (entry prefixes or topology service_tag_prefixes); unmodelled =
  placeholder route + explicit note, never a guessed match.
- ARM types: Microsoft Learn Bicep/ARM template references per type.
"""
import pytest

from app.registry import build_registry
from app.simcore import simulate_request
from app.simcore.firewall import (evaluate_firewall_rules,
                                  validate_firewall_rules)
from app.simcore.routing import effective_routes, select_route
from app.simcore.topology import validate_topology

STORAGE_PREFIX = "203.0.113.0/24"  # TEST-NET-3, modelled only
STORAGE_IP = "203.0.113.10"


def topology(service_endpoints=None, routes=None, modelled=None,
             extra_subnet=None):
    subnet_cfg = {"prefix": "10.0.1.0/24"}
    if service_endpoints is not None:
        subnet_cfg["service_endpoints"] = service_endpoints
    if routes is not None:
        subnet_cfg["route_table_id"] = "rt-1"
    resources = [
        {"id": "vnet-1", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.0.0.0/16"]}},
        {"id": "sn-1", "type": "azure.subnet", "parent_id": "vnet-1",
         "config": subnet_cfg},
        {"id": "nic-1", "type": "azure.networkInterface",
         "parent_id": "sn-1", "config": {"private_ip": "10.0.1.4"}},
    ]
    if extra_subnet:
        resources.append(extra_subnet)
    if routes is not None:
        resources.append({"id": "rt-1", "type": "azure.routeTable",
                          "config": {"routes": routes}})
    topo = {"resources": resources, "connections": []}
    if modelled:
        topo["service_tag_prefixes"] = modelled
    return topo


def udr(prefix, hop="VirtualAppliance", ip="10.0.1.10"):
    return {"name": "force-nva", "prefix": prefix,
            "next_hop_type": hop, "next_hop_ip": ip}


# ------------------------------------------------- protocol Any (firewall)

@pytest.mark.parametrize("proto", ["Any", "any", "ANY", "*", ["Any"],
                                   ["any"], ["TCP", "UDP"]])
def test_firewall_protocol_any_and_list_forms_validate(proto):
    rule = {"name": "r", "priority": 100, "action": "Allow",
            "protocol": proto, "source": "*", "destination": "*",
            "destination_port": "*"}
    assert validate_firewall_rules([rule]) == []


@pytest.mark.parametrize("proto", ["Any", ["Any"], ["TCP", "UDP"], "tcp"])
def test_firewall_protocol_any_matches_tcp(proto):
    rule = {"name": "r", "priority": 100, "action": "Allow",
            "protocol": proto, "source": "*", "destination": "*",
            "destination_port": "*"}
    packet = {"protocol": "tcp", "src_ip": "10.0.1.4",
              "dst_ip": STORAGE_IP, "dst_port": 443}
    assert evaluate_firewall_rules([rule], packet)["decision"] == "allow"


def test_firewall_protocol_list_without_packet_protocol_denies():
    rule = {"name": "r", "priority": 100, "action": "Allow",
            "protocol": ["UDP"], "source": "*", "destination": "*",
            "destination_port": "*"}
    packet = {"protocol": "tcp", "src_ip": "10.0.1.4",
              "dst_ip": STORAGE_IP, "dst_port": 443}
    assert evaluate_firewall_rules([rule], packet)["decision"] == "deny"
    bad = dict(rule, protocol=["SCTP"])
    assert validate_firewall_rules([bad])


# ------------------------------------------------------- service endpoints

def test_service_endpoint_route_only_on_enabled_subnet():
    topo = topology(
        service_endpoints=[{"service": "Microsoft.Storage",
                            "prefixes": [STORAGE_PREFIX]}],
        extra_subnet={"id": "sn-2", "type": "azure.subnet",
                      "parent_id": "vnet-1",
                      "config": {"prefix": "10.0.2.0/24"}})
    routes = effective_routes(topo, "sn-1")
    se = [r for r in routes
          if r["next_hop_type"] == "VirtualNetworkServiceEndpoint"]
    assert len(se) == 1
    assert se[0]["prefix"] == STORAGE_PREFIX
    assert se[0]["source"] == "service-endpoint"
    assert se[0]["service"] == "Microsoft.Storage"
    other = effective_routes(topo, "sn-2")
    assert not [r for r in other
                if r["next_hop_type"] == "VirtualNetworkServiceEndpoint"]


def test_service_endpoint_string_form_uses_modelled_tag_prefixes():
    topo = topology(service_endpoints=["Microsoft.Storage"],
                    modelled={"Storage": [STORAGE_PREFIX]})
    sel = select_route(effective_routes(topo, "sn-1"), STORAGE_IP)
    assert sel["route"]["next_hop_type"] == "VirtualNetworkServiceEndpoint"


def test_service_endpoint_beats_default_and_specific_udr():
    # Learn: SE routes override any UDR for the service prefix match,
    # even a more specific UDR and a 0.0.0.0/0 forced tunnel.
    topo = topology(
        service_endpoints=[{"service": "Microsoft.Storage",
                            "prefixes": [STORAGE_PREFIX]}],
        routes=[udr("0.0.0.0/0"), udr("203.0.113.0/25")])
    sel = select_route(effective_routes(topo, "sn-1"), STORAGE_IP)
    assert sel["route"]["next_hop_type"] == "VirtualNetworkServiceEndpoint"
    assert "cannot be overridden" in sel["explanation"]


def test_service_endpoint_unmodelled_prefixes_match_nothing():
    topo = topology(service_endpoints=["Microsoft.Storage"],
                    routes=[udr("0.0.0.0/0")])
    routes = effective_routes(topo, "sn-1")
    placeholder = [r for r in routes if r["source"] == "service-endpoint"]
    assert placeholder and placeholder[0]["modelled_prefixes"] == []
    sel = select_route(routes, STORAGE_IP)
    # Honest: no invented Storage prefixes, so the UDR still decides
    # and the explanation names the unmodelled endpoint.
    assert sel["route"]["source"] == "udr"
    assert "Microsoft.Storage" in sel["explanation"]
    assert "no modelled prefixes" in sel["explanation"]


def test_service_endpoint_validation_unknown_and_duplicate():
    topo = topology(service_endpoints=["Microsoft.Nope",
                                       "Microsoft.Storage",
                                       "Microsoft.Storage"])
    findings = validate_topology(topo)
    text = " ".join(f["message"] for f in findings)
    assert "Microsoft.Nope" in text
    assert "duplicate" in text.lower()


def test_service_endpoint_traffic_egresses_to_service():
    topo = topology(
        service_endpoints=[{"service": "Microsoft.Storage",
                            "prefixes": [STORAGE_PREFIX]}],
        routes=[udr("0.0.0.0/0")])
    out = simulate_request(topo, {"kind": "tcp", "source": "nic-1",
                                  "destination": STORAGE_IP,
                                  "destination_port": 443})
    assert out["outcome"] == "delivered", out
    hops = [e for e in out["events"] if e["kind"] == "hop"]
    assert any("service endpoint" in e["explanation"].lower() for e in hops)


# ------------------------------------------------------------- arm_type

EXPECTED_ARM = {
    "azure.virtualNetwork": "Microsoft.Network/virtualNetworks",
    "azure.subnet": "Microsoft.Network/virtualNetworks/subnets",
    "azure.virtualMachine": "Microsoft.Compute/virtualMachines",
    "azure.managedDisk": "Microsoft.Compute/disks",
    "azure.networkInterface": "Microsoft.Network/networkInterfaces",
    "azure.publicIpAddress": "Microsoft.Network/publicIPAddresses",
    "azure.networkSecurityGroup":
        "Microsoft.Network/networkSecurityGroups",
    "azure.applicationSecurityGroup":
        "Microsoft.Network/applicationSecurityGroups",
    "azure.routeTable": "Microsoft.Network/routeTables",
    "azure.virtualNetworkPeering":
        "Microsoft.Network/virtualNetworks/virtualNetworkPeerings",
    "azure.vpnGateway": "Microsoft.Network/virtualNetworkGateways",
    "azure.localNetworkGateway":
        "Microsoft.Network/localNetworkGateways",
    "azure.vpnConnection": "Microsoft.Network/connections",
    "azure.privateDnsZone": "Microsoft.Network/privateDnsZones",
    "azure.azureFirewall": "Microsoft.Network/azureFirewalls",
    "azure.privateEndpoint": "Microsoft.Network/privateEndpoints",
    "azure.applicationGateway": "Microsoft.Network/applicationGateways",
    "azure.loadBalancer": "Microsoft.Network/loadBalancers",
}
# No ARM type exists for these model concepts; stays MISSING (None).
NO_ARM = ("core.internet", "hybrid.onPremisesNetwork", "hybrid.router",
          "hybrid.host", "azure.virtualAppliance")


def test_arm_type_filled_for_mvp_azure_types_only():
    registry = build_registry([], {})
    by_type = {t["type"]: t for t in registry["types"]}
    for type_id, arm in EXPECTED_ARM.items():
        assert by_type[type_id]["arm_type"] == arm, type_id
        assert by_type[type_id]["deployment"]["bicep_type"] == arm
    for type_id in NO_ARM:
        assert by_type[type_id]["arm_type"] is None, type_id


def test_subnet_service_endpoint_editor_options_match_simcore():
    # Canvas editor options are single-sourced from simcore so the UI
    # can never offer a service routing/validation would reject.
    from app.simcore.topology import SERVICE_ENDPOINT_SERVICES
    registry = build_registry([], {})
    subnet = next(t for t in registry["types"]
                  if t["type"] == "azure.subnet")
    field = next(f for f in subnet["config_schema"]
                 if f["key"] == "service_endpoints")
    assert field["type"] == "multiselect"
    assert field["options"] == list(SERVICE_ENDPOINT_SERVICES)
