"""Topology model + minimal structural/addressing validation.

Topology is plain dicts (docs/architecture contracts):
  {"resources": [{"id", "type", "parent_id", "config": {...}}, ...],
   "connections": [{"id", "type", "from", "to", "config": {...}}, ...]}

Resource types used by this slice: azure.virtualNetwork (config
address_spaces[]), azure.subnet (parent=VNet, config prefix, optional
nsg_id / route_table_id), azure.networkInterface (parent=subnet, config
private_ip, optional nsg_id), azure.networkSecurityGroup (config rules[]),
azure.routeTable (config routes[], propagate_gateway_routes),
azure.localNetworkGateway (config address_prefixes[]),
azure.applicationSecurityGroup (no config; NICs join via config
asg_ids[], NSG rules reference via source_asg_ids/destination_asg_ids),
hybrid.onPremisesNetwork (config address_prefixes[]).
Connections: azure.virtualNetworkPeering, azure.vpnConnection
(config state: connected|disconnected, bgp: bool).

Peering config is two directional halves: flat keys apply to both halves
(legacy/simple form), config.from / config.to dicts override the half for
the VNet at that end (allow_virtual_network_access,
allow_forwarded_traffic, allow_gateway_transit, use_remote_gateways).
"""
from __future__ import annotations

from .ipam import finding, is_reserved, overlaps, parse_ip, parse_network


def resources_by_id(topology):
    return {r["id"]: r for r in topology.get("resources", [])}


def of_type(topology, type_):
    return [r for r in topology.get("resources", []) if r.get("type") == type_]


def config(resource):
    return resource.get("config") or {}


def vnet_spaces(vnet):
    return list(config(vnet).get("address_spaces") or [])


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
                if a.overlaps(b):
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
        if parent_nets and not any(net.subnet_of(p) for p in parent_nets):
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
    siblings = {}
    for sn in subnets:
        if sn["id"] in subnet_nets:
            siblings.setdefault(sn.get("parent_id"), []).append(sn)
    for parent, group in siblings.items():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if subnet_nets[a["id"]].overlaps(subnet_nets[b["id"]]):
                    findings.append(finding(
                        "subnet-overlap",
                        f"subnets {a['id']} ({subnet_nets[a['id']]}) and "
                        f"{b['id']} ({subnet_nets[b['id']]}) overlap in {parent}",
                        a["id"]))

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

    # Connections: endpoints exist; peering/VPN address spaces must not overlap.
    for conn in topology.get("connections", []):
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
                    if a.overlaps(b):
                        findings.append(finding(
                            "connection-overlap",
                            f"{conn.get('id')}: address spaces {a} and {b} overlap; "
                            "peering/VPN requires non-overlapping spaces",
                            conn.get("id")))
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
