"""Topology model + minimal structural/addressing validation.

Topology is plain dicts (docs/architecture contracts):
  {"resources": [{"id", "type", "parent_id", "config": {...}}, ...],
   "connections": [{"id", "type", "from", "to", "config": {...}}, ...]}

Resource types used by this slice: azure.virtualNetwork (config
address_spaces[]), azure.subnet (parent=VNet, config prefix, optional
nsg_id / route_table_id / service_endpoints[] — Phase 1, see
SERVICE_ENDPOINT_SERVICES), azure.networkInterface (parent=subnet, config
private_ip, optional nsg_id), azure.networkSecurityGroup (config rules[]),
azure.routeTable (config routes[], propagate_gateway_routes),
azure.managedDisk (config disk_type, size_gb; attached via VM/NIC
config data_disks[] {disk_id, lun, host_caching}),
azure.vpnGateway (parent=VNet, config sku), azure.localNetworkGateway
(config gateway_ip, address_prefixes[] = on-premises prefixes, optional
test_host_ip = modelled on-premises host inside those prefixes),
azure.virtualAppliance (parent=subnet, config private_ip, forwarding),
azure.applicationSecurityGroup (no config; NICs join via config
asg_ids[], NSG rules reference via source_asg_ids/destination_asg_ids),
hybrid.onPremisesNetwork (config address_prefixes[]).
After-MVP (simcore-0.5.0): azure.azureFirewall (parent=subnet, config
private_ip, network_rules[]), azure.privateEndpoint (parent=subnet,
config private_ip, fqdn, public_ip, target_id, public_network_access),
azure.applicationGateway / azure.loadBalancer (parent=subnet or none,
config frontend_ip/public_ip, frontend_port, backend_port, probe{},
backend_pool[]), dual-stack IPv6 (VNet address_spaces may include IPv6,
subnet config prefix_v6 exactly /64, NIC config private_ip_v6 alongside
the required IPv4 private_ip), service-tag UDRs (route prefix or
service_tag naming a tag; modelled prefixes in route-table/topology
config service_tag_prefixes).
Connections: azure.virtualNetworkPeering, azure.vpnConnection
(config state: connected|disconnected, bgp: bool).

Peering config is two directional halves: flat keys apply to both halves
(legacy/simple form), config.from / config.to dicts override the half for
the VNet at that end (allow_virtual_network_access,
allow_forwarded_traffic, allow_gateway_transit, use_remote_gateways).
"""
from __future__ import annotations

from .ipam import finding, is_reserved, overlaps, parse_ip, parse_network
from .nsg import validate_rules
from .service_tags import is_service_tag, service_tag_error


def resources_by_id(topology):
    return {r["id"]: r for r in topology.get("resources", [])}


def of_type(topology, type_):
    return [r for r in topology.get("resources", []) if r.get("type") == type_]


def config(resource):
    return resource.get("config") or {}


def vnet_spaces(vnet):
    return list(config(vnet).get("address_spaces") or [])


# Microsoft Learn "Azure service tags overview" (checked 23 Dec 2026):
# these tags are unsupported as a UDR address prefix. Other service tags
# (e.g. AzureCloud) may be a UDR prefix; at most 25 service-tag routes
# per route table.
UNSUPPORTED_UDR_TAGS = ("AzurePlatformDNS", "AzurePlatformIMDS",
                        "AzurePlatformLKM", "VirtualNetwork",
                        "AzureLoadBalancer", "Internet")
MAX_SERVICE_TAG_ROUTES = 25

# VPN gateway SKUs the canvas offers (app/resource_config.py
# "vpn-gateway" schema; Microsoft Learn VPN Gateway SKUs).
VPN_GATEWAY_SKUS = ("VpnGw1AZ", "VpnGw2AZ", "VpnGw1", "VpnGw2")

PEERING_FLAGS = ("allow_virtual_network_access", "allow_forwarded_traffic",
                 "allow_gateway_transit", "use_remote_gateways")


# VNet service endpoints (Phase 1, 28 Dec 2026). Microsoft Learn
# "Azure virtual network service endpoints" (checked 28 Dec 2026):
# endpoints are enabled per service, per subnet, named by the
# Microsoft.* resource below (GA list on that page). The route's
# address prefixes are the service's Microsoft-managed public IPs,
# so the model matches only modelled prefixes: an entry's own
# "prefixes" or topology service_tag_prefixes under the mapped
# service tag (None = no tag in this model's registry, entry
# prefixes only). Unmodelled endpoints match nothing and are named
# in route-selection explanations — never invented prefixes.
SERVICE_ENDPOINT_SERVICES = {
    "Microsoft.Storage": "Storage",
    "Microsoft.Storage.Global": "Storage",
    "Microsoft.Sql": "Sql",
    "Microsoft.AzureCosmosDB": None,
    "Microsoft.KeyVault": "AzureKeyVault",
    "Microsoft.ServiceBus": None,
    "Microsoft.EventHub": None,
    "Microsoft.Web": None,
    "Microsoft.CognitiveServices": None,
    "Microsoft.ContainerRegistry": None,
}


def service_endpoints(subnet):
    """Normalised [{service, prefixes}] from subnet config.

    Entries are "Microsoft.Storage" strings or
    {"service": ..., "prefixes": [...]} dicts (ARM serviceEndpoints
    shape plus modelled prefixes). Unknown services are returned
    as-is so validation can name them; routing skips them.
    """
    out = []
    for entry in config(subnet).get("service_endpoints") or []:
        if isinstance(entry, dict):
            service = str(entry.get("service") or "")
            prefixes = [str(p) for p in entry.get("prefixes") or []]
        else:
            service, prefixes = str(entry), []
        out.append({"service": service, "prefixes": prefixes})
    return out


def route_service_tag(route):
    """Service tag named by a UDR entry, or None for a CIDR prefix."""
    tag = route.get("service_tag")
    if tag:
        return str(tag)
    prefix = route.get("prefix")
    if isinstance(prefix, str) and prefix and prefix[0].isalpha() \
            and "/" not in prefix:
        return prefix
    return None


def service_tag_prefixes(topology, route_table=None):
    """Modelled prefixes per service tag (topology + route-table config).

    Real tag prefixes are Microsoft-managed and change; the model never
    invents them, so a tag matches only prefixes modelled here.
    """
    merged = {}
    for source in (topology.get("service_tag_prefixes") or {},
                   config(route_table).get("service_tag_prefixes") or {}
                   if route_table else {}):
        if isinstance(source, dict):
            for tag, prefixes in source.items():
                merged.setdefault(str(tag), [])
                for prefix in prefixes or []:
                    if prefix not in merged[str(tag)]:
                        merged[str(tag)].append(prefix)
    return merged


def validate_topology(topology):
    """Structural + addressing findings. Empty list = valid for this slice."""
    findings = []
    resources = topology.get("resources", [])
    ids = [r.get("id") for r in resources]
    for rid in sorted({i for i in ids if ids.count(i) > 1}):
        findings.append(finding("duplicate-id", f"duplicate resource id {rid!r}", rid))
    by_id = resources_by_id(topology)

    for r in resources:
        parent = r.get("parent_id")
        if parent is not None and parent not in by_id:
            findings.append(finding(
                "parent-missing", f"{r['id']}: parent {parent!r} MISSING", r["id"]))

    # VNet address spaces: valid, non-overlapping within the VNet.
    vnet_nets = {}
    for vnet in of_type(topology, "azure.virtualNetwork"):
        nets = []
        for space in vnet_spaces(vnet):
            try:
                nets.append(parse_network(space))
            except ValueError as e:
                findings.append(finding("invalid-cidr", f"{vnet['id']}: {e}", vnet["id"]))
        for i, a in enumerate(nets):
            for b in nets[i + 1:]:
                if a.version == b.version and a.overlaps(b):
                    findings.append(finding(
                        "address-space-overlap",
                        f"{vnet['id']}: address spaces {a} and {b} overlap", vnet["id"]))
        vnet_nets[vnet["id"]] = nets
        if not nets:
            findings.append(finding(
                "address-space-missing",
                f"{vnet['id']}: no address space configured", vnet["id"]))

    # Subnets: inside parent VNet, no sibling overlap.
    subnets = of_type(topology, "azure.subnet")
    subnet_nets = {}
    for sn in subnets:
        try:
            net = parse_network(config(sn).get("prefix", ""))
        except ValueError as e:
            findings.append(finding("invalid-cidr", f"{sn['id']}: {e}", sn["id"]))
            continue
        subnet_nets[sn["id"]] = net
        parent_nets = vnet_nets.get(sn.get("parent_id"), [])
        prefix_v6 = config(sn).get("prefix_v6")
        if prefix_v6:
            try:
                net6 = parse_network(prefix_v6)
                if net6.version != 6:
                    raise ValueError("prefix_v6 must be an IPv6 prefix")
                # Microsoft Learn IPv6 overview (checked 23 Dec 2026):
                # IPv6 subnets must be exactly /64.
                if net6.prefixlen != 64:
                    findings.append(finding(
                        "ipv6-subnet-size",
                        f"{sn['id']}: IPv6 subnet {net6} must be exactly "
                        "/64 in Azure", sn["id"]))
                elif parent_nets and not any(
                        net6.subnet_of(p) for p in parent_nets
                        if p.version == 6):
                    findings.append(finding(
                        "subnet-outside-vnet",
                        f"{sn['id']}: IPv6 prefix {net6} is not inside "
                        f"parent VNet {sn.get('parent_id')} IPv6 address "
                        "space", sn["id"]))
                subnet_nets[sn["id"] + "#v6"] = net6
            except ValueError as e:
                findings.append(finding("invalid-cidr",
                                        f"{sn['id']}: {e}", sn["id"]))
        if parent_nets and not any(net.subnet_of(p) for p in parent_nets
                                   if p.version == net.version):
            findings.append(finding(
                "subnet-outside-vnet",
                f"{sn['id']}: prefix {net} is not inside parent VNet "
                f"{sn.get('parent_id')} address space", sn["id"]))
        for ref_key in ("nsg_id", "route_table_id"):
            ref = config(sn).get(ref_key)
            if ref and ref not in by_id:
                findings.append(finding(
                    "association-missing",
                    f"{sn['id']}: {ref_key} {ref!r} MISSING", sn["id"]))
        seen_endpoints = set()
        for endpoint in service_endpoints(sn):
            service = endpoint["service"]
            if service not in SERVICE_ENDPOINT_SERVICES:
                findings.append(finding(
                    "service-endpoint-unknown",
                    f"{sn['id']}: service endpoint {service!r} is not a "
                    "supported Microsoft.* service endpoint (Microsoft "
                    "Learn service endpoints overview); supported: "
                    + ", ".join(sorted(SERVICE_ENDPOINT_SERVICES)),
                    sn["id"]))
            if service in seen_endpoints:
                findings.append(finding(
                    "service-endpoint-duplicate",
                    f"{sn['id']}: duplicate service endpoint {service} "
                    "on one subnet", sn["id"]))
            seen_endpoints.add(service)
            for prefix in endpoint["prefixes"]:
                try:
                    parse_network(prefix)
                except ValueError as e:
                    findings.append(finding(
                        "invalid-cidr",
                        f"{sn['id']}: service endpoint {service} "
                        f"modelled prefix: {e}", sn["id"]))
    siblings = {}
    for sn in subnets:
        if sn["id"] in subnet_nets:
            siblings.setdefault(sn.get("parent_id"), []).append(sn)
    for parent, group in siblings.items():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                for suffix in ("", "#v6"):
                    na = subnet_nets.get(a["id"] + suffix)
                    nb = subnet_nets.get(b["id"] + suffix)
                    if na is not None and nb is not None and na.overlaps(nb):
                        findings.append(finding(
                            "subnet-overlap",
                            f"subnets {a['id']} ({na}) and {b['id']} ({nb}) "
                            f"overlap in {parent}", a["id"]))

    # NICs: IP inside subnet, not reserved, no conflicts.
    seen_ips = {}
    for nic in of_type(topology, "azure.networkInterface"):
        raw_ip = config(nic).get("private_ip")
        if not raw_ip:
            continue
        try:
            ip = parse_ip(raw_ip)
        except ValueError as e:
            findings.append(finding("invalid-ip", f"{nic['id']}: {e}", nic["id"]))
            continue
        net = subnet_nets.get(nic.get("parent_id"))
        if net is not None:
            if ip not in net:
                findings.append(finding(
                    "ip-outside-subnet",
                    f"{nic['id']}: private IP {ip} is outside subnet "
                    f"{nic.get('parent_id')} ({net})", nic["id"]))
            elif is_reserved(ip, net):
                findings.append(finding(
                    "ip-reserved",
                    f"{nic['id']}: private IP {ip} is Azure-reserved in {net} "
                    "(first four + last address)", nic["id"]))
        if str(ip) in seen_ips:
            findings.append(finding(
                "ip-conflict",
                f"{nic['id']}: private IP {ip} already used by {seen_ips[str(ip)]}",
                nic["id"]))
        seen_ips[str(ip)] = nic["id"]
        ref = config(nic).get("nsg_id")
        if ref and ref not in by_id:
            findings.append(finding(
                "association-missing", f"{nic['id']}: nsg_id {ref!r} MISSING", nic["id"]))
        for asg_id in config(nic).get("asg_ids") or []:
            asg = by_id.get(asg_id)
            if asg is None or asg.get("type") != "azure.applicationSecurityGroup":
                findings.append(finding(
                    "association-missing",
                    f"{nic['id']}: asg_ids entry {asg_id!r} is not an "
                    "application security group in this topology", nic["id"]))

    # Phase 4 VM/NIC configuration values (workspace VM = NIC resource;
    # azure.virtualMachine carries the same keys). Unknown values are
    # findings, never silently accepted.
    for res in resources:
        if res.get("type") not in ("azure.networkInterface",
                                   "azure.virtualMachine"):
            continue
        cfg = config(res)
        checks = (
            ("power_state", ("running", "stopped")),
            ("private_ip_allocation", ("Static", "Dynamic")),
            ("os", ("Linux", "Windows")),
            ("os_disk_type", ("Premium SSD", "Standard SSD", "Standard HDD")),
        )
        for key, allowed in checks:
            if key in cfg and cfg[key] not in allowed:
                findings.append(finding(
                    "invalid-config",
                    f"{res['id']}: {key} {cfg[key]!r} must be one of "
                    f"{list(allowed)}", res["id"]))
        size_gb = cfg.get("os_disk_size_gb")
        if size_gb is not None and (isinstance(size_gb, bool)
                                    or not isinstance(size_gb, (int, float))
                                    or not 1 <= size_gb <= 32767):
            findings.append(finding(
                "invalid-config",
                f"{res['id']}: os_disk_size_gb {size_gb!r} must be "
                "1-32767 GB", res["id"]))

    # Managed disks + VM data-disk attachments (M3). The disk is its own
    # resource (config disk_type/size_gb); the attachment lives on the VM
    # (workspace VM = NIC resource, azure.virtualMachine likewise) as
    # config.data_disks[] = [{disk_id, lun, host_caching}]. A managed
    # disk attaches to at most one VM (shared disks are not modelled),
    # LUNs are unique per VM (Microsoft Learn DataDisk: lun "must be
    # unique for each data disk attached to a VM"; caching values
    # None|ReadOnly|ReadWrite — checked 27 Dec 2026). Size bounds match
    # the registry inspector field (1-32767 GB, as for the OS disk).
    for disk in of_type(topology, "azure.managedDisk"):
        cfg = config(disk)
        if "disk_type" in cfg and cfg["disk_type"] not in (
                "Premium SSD", "Standard SSD", "Standard HDD"):
            findings.append(finding(
                "invalid-config",
                f"{disk['id']}: disk_type {cfg['disk_type']!r} must be "
                "one of ['Premium SSD', 'Standard SSD', 'Standard HDD']",
                disk["id"]))
        size_gb = cfg.get("size_gb")
        if size_gb is not None and (isinstance(size_gb, bool)
                                    or not isinstance(size_gb, (int, float))
                                    or not 1 <= size_gb <= 32767):
            findings.append(finding(
                "invalid-config",
                f"{disk['id']}: size_gb {size_gb!r} must be 1-32767 GB",
                disk["id"]))
    attached_to = {}
    for res in resources:
        if res.get("type") not in ("azure.networkInterface",
                                   "azure.virtualMachine"):
            continue
        entries = config(res).get("data_disks")
        if entries is None:
            continue
        if not isinstance(entries, list):
            findings.append(finding(
                "invalid-config",
                f"{res['id']}: data_disks must be a list of "
                "{disk_id, lun, host_caching}", res["id"]))
            continue
        seen_luns = set()
        for entry in entries:
            if not isinstance(entry, dict) or not entry.get("disk_id"):
                findings.append(finding(
                    "invalid-config",
                    f"{res['id']}: data_disks entry {entry!r} needs a "
                    "disk_id", res["id"]))
                continue
            disk_id = entry["disk_id"]
            disk = by_id.get(disk_id)
            if disk is None or disk.get("type") != "azure.managedDisk":
                findings.append(finding(
                    "association-missing",
                    f"{res['id']}: data_disks disk_id {disk_id!r} is not "
                    "a managed disk in this topology", res["id"]))
            elif disk_id in attached_to:
                findings.append(finding(
                    "disk-multiple-vms",
                    f"{disk_id}: attached to both "
                    f"{attached_to[disk_id]} and {res['id']}; a managed "
                    "disk can attach to only one VM (detach it first)",
                    disk_id))
            else:
                attached_to[disk_id] = res["id"]
            lun = entry.get("lun")
            if isinstance(lun, bool) or not isinstance(lun, int) or lun < 0:
                findings.append(finding(
                    "invalid-config",
                    f"{res['id']}: data disk {disk_id} lun {lun!r} must "
                    "be an integer >= 0", res["id"]))
            elif lun in seen_luns:
                findings.append(finding(
                    "invalid-config",
                    f"{res['id']}: data disk {disk_id} lun {lun} is "
                    "already used by another data disk on this VM; LUNs "
                    "must be unique per VM", res["id"]))
            else:
                seen_luns.add(lun)
            caching = entry.get("host_caching")
            if caching is not None and caching not in (
                    "None", "ReadOnly", "ReadWrite"):
                findings.append(finding(
                    "invalid-config",
                    f"{res['id']}: data disk {disk_id} host_caching "
                    f"{caching!r} must be one of "
                    "['None', 'ReadOnly', 'ReadWrite']", res["id"]))

    # Dual-stack NICs: IPv6 alongside IPv4 (Microsoft Learn IPv6 overview,
    # checked 23 Dec 2026: each NIC must include at least one IPv4 IP
    # configuration; IPv6-only NICs are not supported).
    for nic in of_type(topology, "azure.networkInterface"):
        raw6 = config(nic).get("private_ip_v6")
        if not raw6:
            continue
        if not config(nic).get("private_ip"):
            findings.append(finding(
                "ipv6-without-ipv4",
                f"{nic['id']}: private_ip_v6 without an IPv4 private_ip; "
                "each NIC must include at least one IPv4 IP configuration",
                nic["id"]))
        try:
            ip6 = parse_ip(raw6)
            if ip6.version != 6:
                raise ValueError("private_ip_v6 must be an IPv6 address")
        except ValueError as e:
            findings.append(finding("invalid-ip", f"{nic['id']}: {e}",
                                    nic["id"]))
            continue
        net6 = subnet_nets.get(str(nic.get("parent_id")) + "#v6")
        if net6 is None:
            findings.append(finding(
                "ipv6-subnet-missing",
                f"{nic['id']}: private_ip_v6 {ip6} but subnet "
                f"{nic.get('parent_id')} has no prefix_v6", nic["id"]))
        elif ip6 not in net6:
            findings.append(finding(
                "ip-outside-subnet",
                f"{nic['id']}: private IPv6 {ip6} is outside subnet "
                f"{nic.get('parent_id')} ({net6})", nic["id"]))
        if str(ip6) in seen_ips:
            findings.append(finding(
                "ip-conflict",
                f"{nic['id']}: private IPv6 {ip6} already used by "
                f"{seen_ips[str(ip6)]}", nic["id"]))
        seen_ips[str(ip6)] = nic["id"]

    # Private endpoints + firewall: NIC-like private IP in a subnet.
    for rtype in ("azure.privateEndpoint", "azure.azureFirewall"):
        for res in of_type(topology, rtype):
            raw_ip = config(res).get("private_ip")
            if not raw_ip:
                findings.append(finding(
                    "private-ip-missing",
                    f"{res['id']}: private_ip MISSING (a private endpoint / "
                    "firewall is a NIC in its subnet)", res["id"]))
                continue
            try:
                ip = parse_ip(raw_ip)
            except ValueError as e:
                findings.append(finding("invalid-ip",
                                        f"{res['id']}: {e}", res["id"]))
                continue
            net = subnet_nets.get(res.get("parent_id"))
            if net is not None and ip.version == net.version:
                if ip not in net:
                    findings.append(finding(
                        "ip-outside-subnet",
                        f"{res['id']}: private IP {ip} is outside subnet "
                        f"{res.get('parent_id')} ({net})", res["id"]))
                elif is_reserved(ip, net):
                    findings.append(finding(
                        "ip-reserved",
                        f"{res['id']}: private IP {ip} is Azure-reserved "
                        f"in {net} (first four + last address)", res["id"]))
            if str(ip) in seen_ips:
                findings.append(finding(
                    "ip-conflict",
                    f"{res['id']}: private IP {ip} already used by "
                    f"{seen_ips[str(ip)]}", res["id"]))
            seen_ips[str(ip)] = res["id"]
            if rtype == "azure.privateEndpoint":
                target = config(res).get("target_id") or \
                    config(res).get("resource_id")
                if target and target not in by_id:
                    findings.append(finding(
                        "association-missing",
                        f"{res['id']}: target_id {target!r} MISSING",
                        res["id"]))
                if config(res).get("public_network_access") not in \
                        (None, "enabled", "disabled"):
                    findings.append(finding(
                        "invalid-config",
                        f"{res['id']}: public_network_access must be "
                        "enabled|disabled", res["id"]))

    # Route tables (Phase 6 canvas): route shape findings, never silent.
    # Next-hop vocabulary mirrors routing.NEXT_HOP_TYPES (kept local to
    # avoid a topology<->routing import cycle).
    for table in of_type(topology, "azure.routeTable"):
        seen_prefixes = set()
        for route in config(table).get("routes") or []:
            if not isinstance(route, dict):
                findings.append(finding(
                    "invalid-config",
                    f"{table['id']}: route {route!r} must be an object",
                    table["id"]))
                continue
            hop = route.get("next_hop_type")
            if hop not in ("VirtualNetwork", "VirtualAppliance",
                           "VirtualNetworkGateway", "Internet", "None"):
                findings.append(finding(
                    "invalid-config",
                    f"{table['id']}: route {route.get('name')!r} "
                    f"next_hop_type {hop!r} is not a supported next hop",
                    table["id"]))
            if hop == "VirtualAppliance" and not route.get("next_hop_ip"):
                findings.append(finding(
                    "invalid-config",
                    f"{table['id']}: route {route.get('name')!r} "
                    "VirtualAppliance requires next_hop_ip", table["id"]))
            elif route.get("next_hop_ip"):
                try:
                    parse_ip(route["next_hop_ip"])
                except ValueError as e:
                    findings.append(finding(
                        "invalid-ip",
                        f"{table['id']}: route {route.get('name')!r} "
                        f"next hop {e}", table["id"]))
            if route_service_tag(route) is None:
                try:
                    prefix = str(parse_network(route.get("prefix") or ""))
                except ValueError as e:
                    findings.append(finding(
                        "invalid-cidr",
                        f"{table['id']}: route {route.get('name')!r}: {e}",
                        table["id"]))
                    continue
                if prefix in seen_prefixes:
                    findings.append(finding(
                        "invalid-config",
                        f"{table['id']}: duplicate UDR prefix {prefix} "
                        "(Azure allows one UDR per prefix per table)",
                        table["id"]))
                seen_prefixes.add(prefix)

    # Service-tag UDRs: unsupported tags + 25-per-table limit.
    for table in of_type(topology, "azure.routeTable"):
        tag_routes = 0
        for route in config(table).get("routes") or []:
            if not isinstance(route, dict):
                continue
            tag = route_service_tag(route)
            if tag is None:
                continue
            tag_routes += 1
            if not is_service_tag(tag) or service_tag_error(tag):
                findings.append(finding(
                    "service-tag-unknown",
                    f"{table['id']}: route {route.get('name')!r}: "
                    f"{service_tag_error(tag)}", table["id"]))
            elif tag in UNSUPPORTED_UDR_TAGS:
                findings.append(finding(
                    "service-tag-udr-unsupported",
                    f"{table['id']}: service tag {tag} is unsupported for "
                    "user-defined routes (Microsoft Learn service tags "
                    "overview); use an explicit prefix or a supported tag "
                    "such as AzureCloud", table["id"]))
        if tag_routes > MAX_SERVICE_TAG_ROUTES:
            findings.append(finding(
                "service-tag-udr-limit",
                f"{table['id']}: {tag_routes} service-tag routes exceeds "
                f"the Azure limit of {MAX_SERVICE_TAG_ROUTES} per route "
                "table", table["id"]))

    # ASGs: all member NICs in one VNet (Microsoft Learn, checked
    # 23 Dec 2026); a rule naming ASGs on both sides requires both
    # groups' members in the same VNet.
    def _nic_vnet(nic):
        subnet = by_id.get(nic.get("parent_id"))
        return subnet.get("parent_id") if subnet else None

    asg_vnets = {}
    for nic in of_type(topology, "azure.networkInterface"):
        for asg_id in config(nic).get("asg_ids") or []:
            vnet_id = _nic_vnet(nic)
            if vnet_id:
                asg_vnets.setdefault(asg_id, set()).add(vnet_id)
    for asg_id, vnets in sorted(asg_vnets.items()):
        if len(vnets) > 1:
            findings.append(finding(
                "asg-multiple-vnets",
                f"{asg_id}: member NICs span VNets {sorted(vnets)}; all "
                "NICs in an application security group must be in the "
                "same virtual network", asg_id))
    for nsg in of_type(topology, "azure.networkSecurityGroup"):
        for rule in config(nsg).get("rules") or []:
            sides = {}
            for field in ("source", "destination"):
                for asg_id in rule.get(f"{field}_asg_ids") or []:
                    asg = by_id.get(asg_id)
                    if asg is None or asg.get("type") != \
                            "azure.applicationSecurityGroup":
                        findings.append(finding(
                            "association-missing",
                            f"{nsg['id']}: rule {rule.get('name')!r} "
                            f"{field}_asg_ids entry {asg_id!r} is not an "
                            "application security group in this topology",
                            nsg["id"]))
                    sides.setdefault(field, set()).update(
                        asg_vnets.get(asg_id, set()))
            if sides.get("source") and sides.get("destination") and \
                    sides["source"] != sides["destination"]:
                findings.append(finding(
                    "asg-rule-multiple-vnets",
                    f"{nsg['id']}: rule {rule.get('name')!r} names source "
                    f"ASGs in {sorted(sides['source'])} and destination "
                    f"ASGs in {sorted(sides['destination'])}; both must "
                    "be in the same virtual network", nsg["id"]))

    # Hybrid + NVA resources (M3 canvas): VPN gateway / local network
    # gateway / virtual appliance config values. GatewaySubnet naming +
    # size and empty LNG prefixes are warnings in collect_issues (the
    # tunnel state, not the subnet, drives modelled traffic); values
    # that cannot be modelled at all are errors here.
    for gw in of_type(topology, "azure.vpnGateway"):
        cfg = config(gw)
        if "sku" in cfg and cfg["sku"] not in VPN_GATEWAY_SKUS:
            findings.append(finding(
                "invalid-config",
                f"{gw['id']}: sku {cfg['sku']!r} must be one of "
                f"{list(VPN_GATEWAY_SKUS)}", gw["id"]))
        parent = by_id.get(gw.get("parent_id"))
        if parent is not None and parent.get("type") != \
                "azure.virtualNetwork":
            findings.append(finding(
                "invalid-config",
                f"{gw['id']}: a VPN gateway lives in a virtual network "
                f"(its GatewaySubnet), not in {gw.get('parent_id')}",
                gw["id"]))
    for lng in of_type(topology, "azure.localNetworkGateway"):
        cfg = config(lng)
        gateway_ip = cfg.get("gateway_ip")
        if gateway_ip:
            try:
                parse_ip(gateway_ip)
            except ValueError as e:
                findings.append(finding(
                    "invalid-ip",
                    f"{lng['id']}: gateway_ip (the on-premises VPN "
                    f"device address): {e}", lng["id"]))
        prefixes = cfg.get("address_prefixes") or []
        if not isinstance(prefixes, list):
            findings.append(finding(
                "invalid-config",
                f"{lng['id']}: address_prefixes must be a list of "
                "on-premises CIDR prefixes", lng["id"]))
            prefixes = []
        nets = []
        for prefix in prefixes:
            try:
                nets.append(parse_network(prefix))
            except ValueError as e:
                findings.append(finding(
                    "invalid-cidr",
                    f"{lng['id']}: on-premises prefix: {e}", lng["id"]))
        test_host = cfg.get("test_host_ip")
        if test_host:
            try:
                host_ip = parse_ip(test_host)
            except ValueError as e:
                findings.append(finding(
                    "invalid-ip",
                    f"{lng['id']}: test_host_ip: {e}", lng["id"]))
            else:
                if nets and not any(host_ip.version == n.version
                                    and host_ip in n for n in nets):
                    findings.append(finding(
                        "invalid-config",
                        f"{lng['id']}: on-premises test host {host_ip} "
                        "is not inside any of its address prefixes "
                        f"{[str(n) for n in nets]}; the tunnel can only "
                        "carry traffic to those prefixes", lng["id"]))
    for nva in of_type(topology, "azure.virtualAppliance"):
        cfg = config(nva)
        if "forwarding" in cfg and not isinstance(cfg["forwarding"], bool):
            findings.append(finding(
                "invalid-config",
                f"{nva['id']}: forwarding {cfg['forwarding']!r} must be "
                "true or false (IP forwarding on the appliance NIC)",
                nva["id"]))
        raw_ip = cfg.get("private_ip")
        if not raw_ip:
            findings.append(finding(
                "private-ip-missing",
                f"{nva['id']}: private_ip MISSING (routes point at the "
                "appliance by this address)", nva["id"]))
            continue
        try:
            ip = parse_ip(raw_ip)
        except ValueError as e:
            findings.append(finding("invalid-ip", f"{nva['id']}: {e}",
                                    nva["id"]))
            continue
        net = subnet_nets.get(nva.get("parent_id"))
        if net is not None and ip.version == net.version:
            if ip not in net:
                findings.append(finding(
                    "ip-outside-subnet",
                    f"{nva['id']}: private IP {ip} is outside subnet "
                    f"{nva.get('parent_id')} ({net})", nva["id"]))
            elif is_reserved(ip, net):
                findings.append(finding(
                    "ip-reserved",
                    f"{nva['id']}: private IP {ip} is Azure-reserved "
                    f"in {net} (first four + last address)", nva["id"]))
        if str(ip) in seen_ips:
            findings.append(finding(
                "ip-conflict",
                f"{nva['id']}: private IP {ip} already used by "
                f"{seen_ips[str(ip)]}", nva["id"]))
        seen_ips[str(ip)] = nva["id"]

    # Connections: endpoints exist; peering/VPN address spaces must not overlap.
    for conn in topology.get("connections", []):
        if conn.get("type") == "azure.virtualNetworkPeering" and \
                conn.get("from") and conn.get("from") == conn.get("to"):
            findings.append(finding(
                "invalid-config",
                f"{conn.get('id')}: peering local and remote VNet are the "
                "same; peering connects two different VNets", conn.get("id")))
        for end in ("from", "to"):
            if conn.get(end) not in by_id:
                findings.append(finding(
                    "connection-endpoint-missing",
                    f"{conn.get('id')}: {end} {conn.get(end)!r} MISSING", conn.get("id")))
        if conn.get("type") in ("azure.virtualNetworkPeering", "azure.vpnConnection"):
            a_spaces = _endpoint_spaces(by_id.get(conn.get("from")), vnet_nets)
            b_spaces = _endpoint_spaces(by_id.get(conn.get("to")), vnet_nets)
            for a in a_spaces:
                for b in b_spaces:
                    if a.version == b.version and a.overlaps(b):
                        findings.append(finding(
                            "connection-overlap",
                            f"{conn.get('id')}: address spaces {a} and {b} overlap; "
                            "peering/VPN requires non-overlapping spaces",
                            conn.get("id")))

    # Directional peering flags + gateway-transit conflicts, in plain
    # words (Microsoft Learn virtual network peering / gateway transit,
    # checked 27 Dec 2026): use_remote_gateways cannot be set on a VNet
    # that already has its own gateway, only one peering per VNet may
    # use remote gateways, and one half cannot both share its gateway
    # (allow_gateway_transit) and use the peer's (use_remote_gateways).
    gateway_vnets = {gw.get("parent_id")
                     for gw in of_type(topology, "azure.vpnGateway")}
    remote_gateway_users = {}
    for conn in topology.get("connections", []):
        if conn.get("type") == "azure.vpnConnection":
            cfg = config(conn)
            if cfg.get("state", "connected") not in ("connected",
                                                     "disconnected"):
                findings.append(finding(
                    "invalid-config",
                    f"{conn.get('id')}: tunnel state "
                    f"{cfg.get('state')!r} must be 'connected' or "
                    "'disconnected'", conn.get("id")))
            ends = [by_id.get(conn.get(end)) for end in ("from", "to")]
            types = {r.get("type") for r in ends if r}
            if ends[0] and ends[1] and not (
                    types & {"azure.vpnGateway", "azure.virtualNetwork"}
                    and types & {"azure.localNetworkGateway",
                                 "hybrid.onPremisesNetwork"}):
                findings.append(finding(
                    "invalid-config",
                    f"{conn.get('id')}: a VPN connection joins a VPN "
                    "gateway (in Azure) to a local network gateway "
                    "(the on-premises device)", conn.get("id")))
            continue
        if conn.get("type") != "azure.virtualNetworkPeering":
            continue
        cfg = config(conn)
        for side in ("from", "to"):
            half = cfg.get(side)
            if half is not None and not isinstance(half, dict):
                findings.append(finding(
                    "invalid-config",
                    f"{conn.get('id')}: peering config.{side} must be "
                    "an object of directional flags", conn.get("id")))
        for key in PEERING_FLAGS:
            for source in (cfg, cfg.get("from") or {}, cfg.get("to") or {}):
                if isinstance(source, dict) and key in source and \
                        not isinstance(source[key], bool):
                    findings.append(finding(
                        "invalid-config",
                        f"{conn.get('id')}: peering flag {key} "
                        f"{source[key]!r} must be true or false",
                        conn.get("id")))
        for vnet_id in (conn.get("from"), conn.get("to")):
            half = peering_half(conn, vnet_id) or {}
            peer_id = peering_peer_id(conn, vnet_id)
            if half.get("allow_gateway_transit") and \
                    half.get("use_remote_gateways"):
                findings.append(finding(
                    "peering-gateway-transit-conflict",
                    f"{conn.get('id')}: {vnet_id} both shares its "
                    "gateway (allow gateway transit) and uses the "
                    "peer's gateway (use remote gateways) on the same "
                    "peering; a VNet does one or the other, not both",
                    conn.get("id")))
            if half.get("use_remote_gateways"):
                if vnet_id in gateway_vnets:
                    findings.append(finding(
                        "peering-gateway-transit-conflict",
                        f"{conn.get('id')}: {vnet_id} is set to use "
                        f"remote gateways, but it already has its own "
                        "VPN gateway; Azure does not allow both",
                        conn.get("id")))
                other = remote_gateway_users.setdefault(vnet_id,
                                                        conn.get("id"))
                if other != conn.get("id"):
                    findings.append(finding(
                        "peering-gateway-transit-conflict",
                        f"{conn.get('id')}: {vnet_id} already uses "
                        f"remote gateways on peering {other}; only one "
                        "peering per VNet can use remote gateways",
                        conn.get("id")))
    return findings


def collect_issues(topology):
    """Canvas-wide validation summary: every issue in the design at once.

    Reuses validate_topology (addressing, overlaps, duplicate IPs/ids,
    missing parents/associations/connections, peering same-VNet, route
    shape, config values) and adds NSG rule findings from
    nsg.validate_rules, which validate_topology alone does not cover.
    Read-only: reports, never repairs. Empty list = no issues found.
    """
    findings = validate_topology(topology)
    # A peering to itself also overlaps itself; report the root cause once.
    same_vnet = {c.get("id") for c in topology.get("connections", [])
                 if c.get("type") == "azure.virtualNetworkPeering"
                 and c.get("from") and c.get("from") == c.get("to")}
    findings = [f for f in findings
                if not (f["code"] == "connection-overlap"
                        and f["resource_id"] in same_vnet)]
    for nsg in of_type(topology, "azure.networkSecurityGroup"):
        for message in validate_rules(config(nsg).get("rules") or []):
            findings.append(finding(
                "nsg-rule-invalid", f"{nsg['id']}: {message}", nsg["id"]))

    # Warnings (summary only; they never block a simulation — the
    # modelled tunnel/forwarding state drives traffic honestly).
    # GatewaySubnet: Microsoft Learn VPN Gateway settings (checked
    # 27 Dec 2026) — the subnet must be named exactly GatewaySubnet,
    # /27 or larger is recommended, NSGs on it are not supported.
    subnets = of_type(topology, "azure.subnet")
    for gw in of_type(topology, "azure.vpnGateway"):
        vnet_id = gw.get("parent_id")
        gateway_subnet = next(
            (sn for sn in subnets if sn.get("parent_id") == vnet_id
             and sn.get("name") == "GatewaySubnet"), None)
        if gateway_subnet is None:
            findings.append(finding(
                "gateway-subnet-missing",
                f"{gw['id']}: {vnet_id} has no subnet named exactly "
                "GatewaySubnet; Azure requires one (recommended /27 "
                "or larger) before a VPN gateway can be created there",
                gw["id"], severity="warning"))
        else:
            try:
                net = parse_network(config(gateway_subnet).get("prefix", ""))
            except ValueError:
                net = None
            if net is not None and net.version == 4 and net.prefixlen > 27:
                findings.append(finding(
                    "gateway-subnet-small",
                    f"{gw['id']}: GatewaySubnet is {net}; Microsoft "
                    "recommends /27 or larger for a VPN gateway subnet",
                    gw["id"], severity="warning"))
            if config(gateway_subnet).get("nsg_id"):
                findings.append(finding(
                    "gateway-subnet-nsg",
                    f"{gw['id']}: GatewaySubnet has an NSG associated; "
                    "NSGs on the gateway subnet are not supported and "
                    "can stop the gateway working",
                    gw["id"], severity="warning"))
    for lng in of_type(topology, "azure.localNetworkGateway"):
        if not (config(lng).get("address_prefixes") or []):
            findings.append(finding(
                "lng-prefixes-missing",
                f"{lng['id']}: no on-premises address prefixes, so no "
                "gateway routes are propagated and on-premises hosts "
                "stay unreachable through the tunnel",
                lng["id"], severity="warning"))
        if not config(lng).get("gateway_ip"):
            findings.append(finding(
                "lng-gateway-ip-missing",
                f"{lng['id']}: no gateway IP (the on-premises VPN "
                "device's public address) is set",
                lng["id"], severity="warning"))
    for nva in of_type(topology, "azure.virtualAppliance"):
        if config(nva).get("forwarding") is False:
            findings.append(finding(
                "nva-forwarding-off",
                f"{nva['id']}: IP forwarding is off, so traffic routed "
                "to this appliance will be dropped instead of forwarded",
                nva["id"], severity="warning"))
    gateway_vnets = {gw.get("parent_id")
                     for gw in of_type(topology, "azure.vpnGateway")}
    for conn in topology.get("connections", []):
        if conn.get("type") == "azure.vpnConnection" and \
                not vpn_connected(conn):
            findings.append(finding(
                "vpn-tunnel-disconnected",
                f"{conn.get('id')}: the VPN tunnel is disconnected, so "
                "hybrid traffic cannot flow until it connects",
                conn.get("id"), severity="warning"))
        if conn.get("type") != "azure.virtualNetworkPeering":
            continue
        for vnet_id in (conn.get("from"), conn.get("to")):
            half = peering_half(conn, vnet_id) or {}
            peer_id = peering_peer_id(conn, vnet_id)
            peer_half = peering_half(conn, peer_id) or {}
            if half.get("use_remote_gateways") and peer_id and \
                    not peer_half.get("allow_gateway_transit"):
                findings.append(finding(
                    "peering-gateway-transit-incomplete",
                    f"{conn.get('id')}: {vnet_id} wants to use "
                    f"{peer_id}'s gateway, but {peer_id} does not "
                    "allow gateway transit, so no gateway routes will "
                    "reach it", conn.get("id"), severity="warning"))
            if half.get("allow_gateway_transit") and \
                    vnet_id not in gateway_vnets:
                findings.append(finding(
                    "peering-gateway-transit-no-gateway",
                    f"{conn.get('id')}: {vnet_id} allows gateway "
                    "transit but has no VPN gateway to share",
                    conn.get("id"), severity="warning"))
    return findings


def _endpoint_spaces(resource, vnet_nets):
    if not resource:
        return []
    if resource["id"] in vnet_nets:
        return vnet_nets[resource["id"]]
    nets = []
    for prefix in config(resource).get("address_prefixes") or []:
        try:
            nets.append(parse_network(prefix))
        except ValueError:
            pass
    # VPN gateway endpoint: spaces of its parent VNet.
    parent = resource.get("parent_id")
    if parent in vnet_nets:
        nets += vnet_nets[parent]
    return nets


def peering_half(conn, vnet_id):
    """Effective config half of a peering for the VNet at one end, or None.

    Flat config keys are the base for both halves; the config.from/to dict
    for this VNet's end overrides them (directional Azure peering flags).
    """
    if conn.get("from") == vnet_id:
        side = "from"
    elif conn.get("to") == vnet_id:
        side = "to"
    else:
        return None
    cfg = config(conn)
    merged = {k: v for k, v in cfg.items() if k not in ("from", "to")}
    half = cfg.get(side)
    if isinstance(half, dict):
        merged.update(half)
    return merged


def peering_peer_id(conn, vnet_id):
    if conn.get("from") == vnet_id:
        return conn.get("to")
    if conn.get("to") == vnet_id:
        return conn.get("from")
    return None


def _access_allowed(half):
    return bool((half or {}).get("allow_virtual_network_access", True))


def vpn_connected(conn):
    return config(conn).get("state", "connected") == "connected"


def vpn_azure_vnet_id(by_id, conn):
    """VNet id on the Azure side of a VPN connection, or None."""
    for end in ("from", "to"):
        res = by_id.get(conn.get(end))
        if not res:
            continue
        if res.get("type") == "azure.virtualNetwork":
            return res["id"]
        if res.get("type") == "azure.vpnGateway":
            return res.get("parent_id")
    return None


def vpn_remote_prefixes(by_id, conn):
    """On-premises prefixes behind a VPN connection (LNG / on-prem network)."""
    prefixes = []
    for end in ("from", "to"):
        res = by_id.get(conn.get(end))
        if res and res.get("type") in ("azure.localNetworkGateway",
                                       "hybrid.onPremisesNetwork"):
            prefixes += list(config(res).get("address_prefixes") or [])
    return prefixes


def gateway_transits(topology, spoke_vnet_id):
    """Usable gateway-transit paths for a spoke VNet.

    A path exists when the hub half of the peering sets
    allow_gateway_transit, the spoke half sets use_remote_gateways,
    virtual-network access is allowed, and the hub has a connected VPN
    connection. Returns [{hub_vnet_id, peering, vpn, prefixes, bgp}].
    """
    by_id = resources_by_id(topology)
    paths = []
    for conn in topology.get("connections", []):
        if conn.get("type") != "azure.virtualNetworkPeering":
            continue
        hub_id = peering_peer_id(conn, spoke_vnet_id)
        if hub_id is None:
            continue
        hub_half = peering_half(conn, hub_id) or {}
        spoke_half = peering_half(conn, spoke_vnet_id) or {}
        if not hub_half.get("allow_gateway_transit"):
            continue
        if not spoke_half.get("use_remote_gateways"):
            continue
        if not (_access_allowed(hub_half) and _access_allowed(spoke_half)):
            continue
        for vpn in topology.get("connections", []):
            if vpn.get("type") != "azure.vpnConnection" or not vpn_connected(vpn):
                continue
            if vpn_azure_vnet_id(by_id, vpn) != hub_id:
                continue
            paths.append({"hub_vnet_id": hub_id, "peering": conn, "vpn": vpn,
                          "prefixes": vpn_remote_prefixes(by_id, vpn),
                          "bgp": bool(config(vpn).get("bgp"))})
    return paths


def virtual_network_tag_prefixes(topology, vnet_id):
    """Prefixes in the NSG VirtualNetwork service tag *for one VNet* (D2).

    Own address spaces + peered VNets' spaces + connected on-premises
    prefixes (direct VPN, or hub VPN via gateway transit). Unpeered VNets
    are excluded, so they do not match VirtualNetwork from here (and do
    match the Internet tag, which is defined by exclusion).
    """
    by_id = resources_by_id(topology)
    prefixes = []

    def add(items):
        for p in items or []:
            if p not in prefixes:
                prefixes.append(p)

    vnet = by_id.get(vnet_id)
    if vnet is not None:
        add(vnet_spaces(vnet))
    for conn in topology.get("connections", []):
        if conn.get("type") == "azure.virtualNetworkPeering":
            peer_id = peering_peer_id(conn, vnet_id)
            peer = by_id.get(peer_id) if peer_id else None
            if peer is not None:
                add(vnet_spaces(peer))
        elif conn.get("type") == "azure.vpnConnection" and vpn_connected(conn):
            if vpn_azure_vnet_id(by_id, conn) == vnet_id:
                add(vpn_remote_prefixes(by_id, conn))
    for path in gateway_transits(topology, vnet_id):
        add(path["prefixes"])
    return prefixes
