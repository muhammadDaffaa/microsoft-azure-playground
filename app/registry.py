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

Single source for frontend copy/pricing/config (27 Dec 2026): palette
purpose + analogy, pricing baseline mapping (from app/pricing.py) and the
config fields the workspace inspector renders all live here (catalog
purpose/config schemas via catalog.json + app/resource_config.py).
`scripts/generate_frontend_registry.py` generates the checked-in frontend
module from build_registry(); a drift test fails if this registry changes
without regenerating. Fields with no verified source stay None/MISSING
(e.g. arm_type) — never invented.
"""
from __future__ import annotations

from app.pricing import BASELINES as _PRICING_BASELINES
from app.simcore.topology import SERVICE_ENDPOINT_SERVICES
from app.pricing import USAGE_ONLY as _PRICING_USAGE_ONLY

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
                     ["azure.networkInterface"], ["prefix", "nsg_id", "route_table_id", "service_endpoints"]),
    "azure.virtualMachine": ("Virtual Machine", "Compute",
                            ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
                            [{"id": "nic", "kind": "connectivity",
                              "accepts": ["azure.networkInterface"]},
                             {"id": "data-disk", "kind": "association",
                              "accepts": ["azure.managedDisk"]}],
                            [], ["os", "size", "power_state", "nic_id",
                                 "os_disk_type", "os_disk_size_gb",
                                 "data_disks", "listening_ports"]),
    # Managed Disk (M3): canvas resource, attachable to one VM as a data
    # disk (association lives on the VM config data_disks[] with LUN +
    # host caching; simcore topology validation enforces one VM per disk,
    # unique LUNs, type/size bounds). No traffic behaviour is modelled,
    # so not SIMULATABLE. OS disk stays the VM os_disk_* fields above.
    "azure.managedDisk": ("Managed Disk", "Compute",
                          ["VISUAL", "CONFIGURABLE", "CONNECTABLE"],
                          [{"id": "attach-vm", "kind": "association",
                            "accepts": ["azure.virtualMachine"]}],
                          [], ["disk_type", "size_gb", "host_caching"]),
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
                                  [], [], ["gateway_ip", "address_prefixes", "test_host_ip"]),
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

# Plain-language analogies (UX-07), moved verbatim from the former
# frontend hand table (frontend/src/catalogCopy.ts, deleted in this
# change): the registry is now the single source and the frontend
# copy is generated from it (scripts/generate_frontend_registry.py).
# UI copy only; never changes modelled behaviour.
_ANALOGIES = {
    'front-door': 'like a global front door that sends visitors to the nearest healthy entrance',
    'traffic-manager': 'like a signpost that points people to a working address',
    'application-gateway-v2': 'like a receptionist who reads each web request before passing it on',
    'load-balancer': 'like a traffic officer splitting cars across open lanes',
    'firewall': 'like a security checkpoint every packet must pass',
    'bastion': 'like a guarded jump-host door into your VMs',
    'vpn-gateway': 'like a private tunnel from your office into Azure',
    'expressroute-gateway': 'like a private motorway instead of the public internet',
    'virtual-wan': 'like a central hub station connecting all your branches',
    'virtual-network': 'like your own private neighbourhood inside Azure',
    'nat-gateway': 'like one shared exit door for a whole subnet',
    'private-link-service': 'like a private side entrance to a service, off the public street',
    'dns-private-resolver': 'like a translator between office and Azure address books',
    'dns-private-zones': 'like an internal phone book only your network can read',
    'dns-public-zones': 'like the public phone book for your domain',
    'network-watcher': 'like a diagnostic toolkit and security camera for the network',
    'ddos-protection': 'like a flood barrier for traffic attacks',
    'route-server': 'like a route announcer telling appliances where traffic goes',
    'public-ip-address': 'like a street address the internet can reach',
    'virtual-network-manager': 'like a city planner for all your networks at once',
    'api-management': 'like a front desk that checks, limits, and logs API visitors',
    'app-service': 'like renting a managed shopfront for your web app',
    'functions': 'like paying a worker only when a task arrives',
    'kubernetes-service-aks': 'like a managed fleet manager for containers',
    'virtual-machines': 'like renting a whole computer in the cloud',
    'virtual-machine-scale-sets': 'like a team that hires and releases identical VMs on demand',
    'container-apps': 'like managed apartments for container apps',
    'container-instances': 'like a single rented container, no fleet needed',
    'sql-database': 'like a managed filing cabinet for structured data',
    'cosmos-db': 'like a notebook replicated in every city at once',
    'database-for-postgresql': 'like a managed PostgreSQL workshop',
    'database-for-mysql': 'like a managed MySQL workshop',
    'blob-storage': 'like an endless warehouse for files and objects',
    'files': 'like a shared network drive in the cloud',
    'key-vault': 'like a bank safe for secrets and keys',
    'service-bus': 'like a reliable post office queue between apps',
    'event-hubs': 'like a conveyor belt for millions of events',
    'event-grid': 'like a noticeboard that pushes events to subscribers',
    'monitor-logs': 'like a searchable diary of everything that happened',
    'monitor-application-insights': 'like a health tracker for your app',
    'backup': 'like scheduled photocopies you can restore from',
    'site-recovery': 'like a rehearsed evacuation plan to another region',
    'ms-entra-id': 'like the ID card office and bouncer for sign-ins',
    'ms-defender-for-cloud': 'like a security guard patrolling your whole estate',
    'policy': 'like house rules Azure enforces automatically',
    'managed-redis': 'like a fast sticky-note cache next to your app',
    'container-registry': 'like a private warehouse for container images',
}

# Canvas-kind analogies (UX-07), keyed by registry type. The workspace
# "vm" kind is a NIC resource; its copy/config span the VM + NIC types
# (frontend adapter in frontend/src/registry.ts maps kind -> type ids).
_MVP_ANALOGIES = {
    "azure.virtualNetwork": "your private neighbourhood in Azure",
    "azure.subnet": "one street inside that neighbourhood",
    "azure.virtualMachine": "a rented computer with its own network card",
    "azure.networkSecurityGroup": "a firewall rule list for a subnet or VM",
    "azure.routeTable": "a signpost list that can override where traffic goes",
    "azure.virtualNetworkPeering": "a private bridge between two VNets (not transitive)",
    "azure.managedDisk": "a separate hard disk you attach to a VM for data",
    "azure.vpnGateway": "the Azure end of the private tunnel to your office",
    "azure.localNetworkGateway": "Azure's address book entry for your office VPN device",
    "azure.vpnConnection": "the tunnel itself between Azure and your office",
    "azure.virtualAppliance": "a traffic inspector/router VM that forwards packets",
}

# Palette label only where it differs from display_name (canvas VM is a
# NIC resource, so the palette says so); elsewhere palette = display_name.
_PALETTE_LABELS = {"azure.virtualMachine": "Virtual Machine (NIC)"}

# Inspector-rendered config fields for MVP types: label/type/options/
# default, matching the values simcore validates (app/simcore/topology.py
# Phase 4 checks; peering/route defaults in routing.py/traffic.py) and the
# catalog VM schema options (app/resource_config.py "virtual-machines").
# MVP config keys not listed here stay {"key": ...} only — no invented
# label/type/default.
_MVP_CONFIG_FIELDS = {
    # Service endpoints (Phase 1): options are the simcore GA list
    # (Microsoft Learn service endpoints overview, checked 28 Dec
    # 2026), imported so editor and routing can never drift.
    "azure.subnet": {
        "service_endpoints": {
            "key": "service_endpoints", "label": "Service endpoints",
            "type": "multiselect",
            "options": list(SERVICE_ENDPOINT_SERVICES),
            "default": ""},
    },
    "azure.virtualMachine": {
        "os": {"key": "os", "label": "Operating system", "type": "select",
               "options": ["Linux", "Windows"], "default": "Linux"},
        "size": {"key": "size", "label": "VM size", "type": "select",
                 "options": ["Standard_D2s_v5", "Standard_D4s_v5",
                             "Standard_B2s", "Standard_E4s_v5"],
                 "default": "Standard_D2s_v5"},
        "power_state": {"key": "power_state", "label": "Power state",
                        "type": "select", "options": ["running", "stopped"],
                        "default": "running"},
        "os_disk_type": {"key": "os_disk_type", "label": "OS disk type",
                         "type": "select",
                         "options": ["Premium SSD", "Standard SSD",
                                     "Standard HDD"],
                         "default": "Premium SSD"},
        "os_disk_size_gb": {"key": "os_disk_size_gb",
                            "label": "OS disk size (GB)", "type": "number",
                            "default": 30, "min": 1, "max": 32767},
    },
    "azure.managedDisk": {
        "disk_type": {"key": "disk_type", "label": "Disk type",
                      "type": "select",
                      "options": ["Premium SSD", "Standard SSD",
                                  "Standard HDD"],
                      "default": "Premium SSD"},
        "size_gb": {"key": "size_gb", "label": "Disk size (GB)",
                    "type": "number", "default": 128,
                    "min": 1, "max": 32767},
        # Attachment setting (stored per VM data_disks[] entry, not on
        # the disk): Microsoft Learn DataDisk caching values
        # None|ReadOnly|ReadWrite (checked 27 Dec 2026).
        "host_caching": {"key": "host_caching", "label": "Host caching",
                         "type": "select",
                         "options": ["None", "ReadOnly", "ReadWrite"],
                         "default": "None"},
    },
    "azure.networkInterface": {
        "private_ip_allocation": {
            "key": "private_ip_allocation", "label": "Private IP allocation",
            "type": "select", "options": ["Static", "Dynamic"],
            "default": "Static"},
    },
    "azure.routeTable": {
        "propagate_gateway_routes": {
            "key": "propagate_gateway_routes",
            "label": "Propagate gateway routes (learn VPN gateway routes)",
            "type": "bool", "default": True},
    },
    "azure.virtualNetworkPeering": {
        "allow_virtual_network_access": {
            "key": "allow_virtual_network_access",
            "label": "Allow virtual network access",
            "type": "bool", "default": True},
        "allow_forwarded_traffic": {
            "key": "allow_forwarded_traffic",
            "label": "Allow forwarded traffic (traffic from outside the peer VNet)",
            "type": "bool", "default": False},
        "allow_gateway_transit": {
            "key": "allow_gateway_transit",
            "label": "Allow gateway transit (this VNet shares its gateway)",
            "type": "bool", "default": False},
        "use_remote_gateways": {
            "key": "use_remote_gateways",
            "label": "Use remote gateways (this VNet uses the peer gateway)",
            "type": "bool", "default": False},
    },
    # Hybrid + NVA (M3 canvas). SKU options mirror
    # app/resource_config.py "vpn-gateway"; tunnel state is the modelled
    # connection state simcore routing/traffic honour.
    "azure.vpnGateway": {
        "sku": {"key": "sku", "label": "SKU", "type": "select",
                "options": ["VpnGw1AZ", "VpnGw2AZ", "VpnGw1", "VpnGw2"],
                "default": "VpnGw1AZ"},
    },
    "azure.localNetworkGateway": {
        "gateway_ip": {"key": "gateway_ip",
                       "label": "Gateway IP (on-premises VPN device)",
                       "type": "text", "default": ""},
        "address_prefixes": {"key": "address_prefixes",
                             "label": "On-premises address prefixes",
                             "type": "text", "default": ""},
        "test_host_ip": {"key": "test_host_ip",
                         "label": "On-premises test host IP",
                         "type": "text", "default": ""},
    },
    "azure.vpnConnection": {
        "state": {"key": "state", "label": "Tunnel state",
                  "type": "select",
                  "options": ["connected", "disconnected"],
                  "default": "connected"},
        "bgp": {"key": "bgp", "label": "BGP (learn routes dynamically)",
                "type": "bool", "default": False},
    },
    "azure.virtualAppliance": {
        "forwarding": {"key": "forwarding",
                       "label": "IP forwarding enabled",
                       "type": "bool", "default": True},
        "private_ip": {"key": "private_ip", "label": "Private IP",
                       "type": "text", "default": ""},
    },
}


def _pricing_for_catalog(service_id):
    """Pricing baseline mapping from app/pricing.py, at honest status:
    baseline (one explicit Retail Prices meter), usage-only (no fixed
    baseline; reason recorded), or MISSING (never priced by guesswork)."""
    if service_id in _PRICING_BASELINES:
        retail, mode, product, sku, meter, assumption = \
            _PRICING_BASELINES[service_id]
        return {"status": "baseline", "catalog_service": service_id,
                "retail_service": retail, "region_mode": mode,
                "product_contains": product, "sku": sku,
                "meter_contains": meter, "assumption": assumption}
    if service_id in _PRICING_USAGE_ONLY:
        return {"status": "usage-only", "catalog_service": service_id,
                "reason": _PRICING_USAGE_ONLY[service_id]}
    return {"status": "MISSING", "catalog_service": service_id,
            "reason": "no baseline meter mapped (catalog-only/unknown)"}


# MVP network types have no catalog service of their own in the cost
# mapping; the workspace kind -> catalog service adapter (vm/vnet) lives
# in the frontend and is listed as remaining drift in
# docs/architecture/REGISTRY_FRONTEND_GENERATION_20261227.md.
_MVP_PRICING = {"status": "MISSING", "catalog_service": None,
                "reason": "no catalog service equivalent in the cost mapping; "
                          "unpriced, never guessed"}

_SIMCORE_SCOPE = "docs/architecture/NETWORK_BEHAVIOR.md"


# ARM type only where verified against Microsoft Learn Bicep/ARM
# template references (checked 28 Dec 2026 for the Phase 1 set;
# disks + VPN types checked 27 Dec 2026). Catalog services carry
# their own verified arm_type in catalog.json (101/125 filled
# 28 Dec 2026, scripts/build_catalog.py ARM_TYPES; the rest stay
# null/MISSING — no single verified ARM type, never guessed).
# Model concepts with no ARM resource (core.internet, hybrid.*,
# azure.virtualAppliance — an NVA is a VM, not its own ARM type)
# stay null/MISSING.
_ARM_TYPES = {
    "azure.virtualNetwork": "Microsoft.Network/virtualNetworks",
    "azure.subnet": "Microsoft.Network/virtualNetworks/subnets",
    "azure.virtualMachine": "Microsoft.Compute/virtualMachines",
    # Microsoft Learn Microsoft.Compute/disks Bicep reference
    # (checked 27 Dec 2026): sku Premium_LRS|StandardSSD_LRS|
    # Standard_LRS, creationData.createOption Empty, diskSizeGB.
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
    # Microsoft Learn Bicep references (checked 27 Dec 2026):
    # virtualNetworkGateways/localNetworkGateways/connections
    # @2023-11-01 (sku/gatewayType Vpn/vpnType RouteBased,
    # gatewayIpAddress + localNetworkAddressSpace,
    # connectionType IPsec + virtualNetworkGateway1 /
    # localNetworkGateway2 / sharedKey).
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
_PARENT_SCOPE = {"azure.subnet": "resource", "azure.networkInterface": "resource",
                 "core.internet": "tenant", "hybrid.host": "resource",
                 "hybrid.router": "resource", "hybrid.onPremisesNetwork": "tenant"}


def _v2_fields(type_id, caps, ports, contains, purpose=None, analogy=None,
               palette_label=None, pricing=None, arm_type=None,
               deployment_status=None):
    arm = arm_type if arm_type is not None else _ARM_TYPES.get(type_id)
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
        "pricing": pricing if pricing is not None else dict(_MVP_PRICING),
        # Catalog arm_type is reference metadata only: no catalog
        # Bicep/Terraform export is implemented, so catalog types pass
        # deployment_status="MISSING" even when arm_type is known.
        "deployment": {"bicep_type": arm,
                       "status": deployment_status or
                       ("export-only" if arm else "MISSING")},
        "copy": {"purpose": purpose, "analogy": analogy,
                 "palette_label": palette_label},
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
                         [], [], purpose=svc.get("purpose"),
                         analogy=_ANALOGIES.get(svc["id"]),
                         palette_label=svc["name"],
                         pricing=_pricing_for_catalog(svc["id"]),
                         arm_type=svc.get("arm_type"),
                         deployment_status="MISSING"),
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
            "config_schema": [_MVP_CONFIG_FIELDS.get(type_id, {}).get(
                                  k, {"key": k}) for k in keys],
            "ports": ports,
            **_v2_fields(type_id, caps, ports, contains,
                         analogy=_MVP_ANALOGIES.get(type_id),
                         palette_label=_PALETTE_LABELS.get(type_id, display),
                         # Managed Disk prices via the catalog
                         # disk-storage service: no baseline meter is
                         # mapped, so pricing stays MISSING (never
                         # guessed from size/type).
                         pricing=(_pricing_for_catalog("disk-storage")
                                  if type_id == "azure.managedDisk"
                                  else _pricing_for_catalog("vpn-gateway")
                                  if type_id == "azure.vpnGateway"
                                  else None)),
            "docs": [{"url": None, "checked_at": "2026-12-23",
                      "scope": _SIMCORE_SCOPE}],
        })
    return {"registry_version": 2, "checked_at": "2026-12-28",
            "capability_vocabulary": list(CAPABILITIES),
            "count": len(types), "types": types}
