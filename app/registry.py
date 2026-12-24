"""Resource type registry v2 (Phase 2 Foundation, 24 Dec 2026; v1 Phase 0).

One entry per resource *type*: capabilities, config schema reference, ports,
containment, docs provenance. Existing catalog services are migrated at
honest status: playable = VISUAL+CONFIGURABLE (architecture-lab behaviour,
NOT network-SIMULATABLE), catalog-only = VISUAL only (behaviour MISSING).
MVP network types are declared; SIMULATABLE only where simcore behaviour +
tests exist (IPAM/routing/NSG + traffic/DNS slices, 23 Dec 2026; after-MVP
simcore-0.5.0 adds Azure Firewall network rules, Private Endpoint +
privatelink DNS, Application Gateway / Load Balancer backend health,
service-tag UDRs, dual-stack IPv6 — tests/test_after_mvp.py).
"""
from __future__ import annotations

CAPABILITIES = ("VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE", "DEPLOYABLE")

# MVP network types: (display, category, capabilities, ports, containment, config keys)
_MVP = {
    "core.internet": ("Internet", "Network",
                      ["VISUAL", "CONNECTABLE", "SIMULATABLE"], [], [], []),
    "azure.virtualNetwork": ("Virtual Network", "Networking",
                             ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                             [{"id": "peering", "kind": "connectivity",
                               "accepts": ["azure.virtualNetwork"]}],
                             ["azure.subnet"], ["address_spaces", "dns_servers"]),
    "azure.subnet": ("Subnet", "Networking",
                     ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                     [{"id": "associate-nsg", "kind": "association",
                       "accepts": ["azure.networkSecurityGroup"]},
                      {"id": "associate-route-table", "kind": "association",
                       "accepts": ["azure.routeTable"]}],
                     ["azure.networkInterface"], ["prefix", "nsg_id", "route_table_id"]),
    "azure.virtualMachine": ("Virtual Machine", "Compute",
                            ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                            [{"id": "nic", "kind": "connectivity",
                              "accepts": ["azure.networkInterface"]}],
                            [], ["os", "size", "power_state", "nic_id",
                                 "os_disk_type", "os_disk_size_gb",
                                 "listening_ports"]),
    "azure.networkInterface": ("Network Interface", "Networking",
                               ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                               [{"id": "associate-nsg", "kind": "association",
                                 "accepts": ["azure.networkSecurityGroup"]}],
                               [], ["private_ip", "private_ip_v6", "nsg_id",
                                    "private_ip_allocation",
                                    "public_ip_id", "asg_ids"]),
    "azure.publicIpAddress": ("Public IP Address", "Networking",
                              ["VISUAL", "CONFIGURABLE", "CONNECTABLE"],
                              [], [], ["sku", "allocation"]),
    "azure.networkSecurityGroup": ("Network Security Group", "Networking",
                                   ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                                   [{"id": "associate-subnet", "kind": "association",
                                     "accepts": ["azure.subnet"]},
                                    {"id": "associate-nic", "kind": "association",
                                     "accepts": ["azure.networkInterface"]}],
                                   [], ["rules"]),
    "azure.applicationSecurityGroup": ("Application Security Group", "Networking",
                                       ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                                       [{"id": "member-nic", "kind": "association",
                                         "accepts": ["azure.networkInterface"]}],
                                       [], []),
    "azure.routeTable": ("Route Table", "Networking",
                         ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                         [{"id": "associate-subnet", "kind": "association",
                           "accepts": ["azure.subnet"]}],
                         [], ["routes", "propagate_gateway_routes"]),
    "azure.virtualNetworkPeering": ("VNet Peering", "Networking",
                                    ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                                    [], [], ["allow_virtual_network_access",
                                             "allow_forwarded_traffic",
                                             "allow_gateway_transit",
                                             "use_remote_gateways"]),
    "azure.vpnGateway": ("VPN Gateway", "Networking",
                         ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                         [{"id": "connection", "kind": "connectivity",
                           "accepts": ["azure.localNetworkGateway"]}],
                         [], ["sku", "active_active", "bgp"]),
    "azure.localNetworkGateway": ("Local Network Gateway", "Networking",
                                  ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                                  [], [], ["gateway_ip", "address_prefixes"]),
    "azure.vpnConnection": ("VPN Connection", "Networking",
                            ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                            [], [], ["state", "bgp"]),
    "hybrid.onPremisesNetwork": ("On-premises Network", "Hybrid",
                                 ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                                 [], ["hybrid.host", "hybrid.router"],
                                 ["address_prefixes"]),
    "hybrid.router": ("On-premises Router", "Hybrid",
                      ["VISUAL", "CONFIGURABLE", "CONNECTABLE"], [], [], []),
    "hybrid.host": ("On-premises Host", "Hybrid",
                    ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"], [], [],
                    ["private_ip", "listening_ports", "power_state"]),
    "azure.privateDnsZone": ("Private DNS Zone", "Networking",
                             ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                             [], [], ["zone_name", "records", "linked_vnet_ids"]),
    "azure.azureFirewall": ("Azure Firewall", "Networking",
                            ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                            [], [], ["private_ip", "network_rules", "public_ip"]),
    "azure.privateEndpoint": ("Private Endpoint", "Networking",
                              ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                              [], [], ["private_ip", "fqdn", "privatelink_fqdn",
                                       "public_ip", "target_id",
                                       "public_network_access",
                                       "private_dns_zone_id", "dns_zone_group",
                                       "listening_ports", "http_status"]),
    "azure.applicationGateway": ("Application Gateway", "Networking",
                                 ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                                 [], [], ["frontend_ip", "public_ip",
                                          "frontend_port", "backend_port",
                                          "probe", "backend_pool"]),
    "azure.loadBalancer": ("Load Balancer", "Networking",
                           ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                           [], [], ["frontend_ip", "public_ip",
                                    "frontend_port", "backend_port",
                                    "probe", "backend_pool"]),
    "azure.virtualAppliance": ("Virtual Appliance (NVA)", "Networking",
                               ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                               [], [], ["forwarding", "private_ip"]),
}

_SIMCORE_SCOPE = "docs/architecture/NETWORK_BEHAVIOR.md"


# ARM type only where verified in-repo (Phase 1 remap example); rest stay
# null/MISSING until docs-validated per type — never guessed.
_ARM_TYPES = {"azure.networkSecurityGroup":
              "Microsoft.Network/networkSecurityGroups"}
_PARENT_SCOPE = {"azure.subnet": "resource", "azure.networkInterface": "resource",
                 "core.internet": "tenant", "hybrid.host": "resource",
                 "hybrid.router": "resource", "hybrid.onPremisesNetwork": "tenant"}


def _v2_fields(type_id, caps, ports, contains, purpose=None):
    arm = _ARM_TYPES.get(type_id)
    return {
        "arm_type": arm,
        "parent_scope": _PARENT_SCOPE.get(type_id, "resourceGroup"),
        "relationships": [{"kind": port["kind"], "port": port["id"],
                           "accepts": port["accepts"]} for port in ports],
        "containment": {"can_contain": contains,
                        "contained_by": (["azure.virtualNetwork"]
                                         if type_id == "azure.subnet" else [])},
        "validation_rules": [],
        "simulation": {"module": "app.simcore" if "SIMULATABLE" in caps else None,
                       "scope_doc": _SIMCORE_SCOPE if "SIMULATABLE" in caps else None},
        "pricing": {"meter": None, "status": "MISSING"},
        "deployment": {"bicep_type": arm,
                       "status": "export-only" if arm else "MISSING"},
        "copy": {"purpose": purpose, "analogy": None},
    }


def build_registry(catalog, config_schemas):
    """Registry payload from the existing catalog + MVP network types."""
    types = []
    for svc in catalog:
        playable = svc["depth"] == "playable"
        types.append({
            "type": f"azure.catalog.{svc['id']}",
            "catalog_id": svc["id"],
            "provider": "azure",
            "display_name": svc["name"],
            "category": svc["category"],
            "capabilities": (["VISUAL", "CONFIGURABLE"] if playable else ["VISUAL"]),
            "behaviour": ("architecture-lab" if playable else "MISSING"),
            "config_schema_keys": [f["key"] for f in config_schemas.get(svc["id"], [])],
            "ports": [],
            "config_schema": config_schemas.get(svc["id"], []),
            "docs": [{"url": svc.get("source_url"), "checked_at": svc.get("checked_at")}],
            **_v2_fields(f"azure.catalog.{svc['id']}",
                         ["VISUAL", "CONFIGURABLE"] if playable else ["VISUAL"],
                         [], [], purpose=svc.get("purpose")),
        })
    for type_id, (display, category, caps, ports, contains, keys) in _MVP.items():
        types.append({
            "type": type_id,
            "catalog_id": None,
            "provider": type_id.split(".")[0],
            "display_name": display,
            "category": category,
            "capabilities": caps,
            "behaviour": ("simcore:ipam/routing/nsg/traffic/dns/firewall/"
                          "private-endpoint/load-balancing/service-tags/ipv6"
                          if "SIMULATABLE" in caps
                          else "MISSING"),
            "config_schema_keys": keys,
            "config_schema": [{"key": k} for k in keys],
            "ports": ports,
            **_v2_fields(type_id, caps, ports, contains),
            "docs": [{"url": None, "checked_at": "2026-12-23",
                      "scope": _SIMCORE_SCOPE}],
        })
    return {"registry_version": 2, "checked_at": "2026-12-24",
            "capability_vocabulary": list(CAPABILITIES),
            "count": len(types), "types": types}
