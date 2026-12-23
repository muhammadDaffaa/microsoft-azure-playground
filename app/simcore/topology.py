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
hybrid.onPremisesNetwork (config address_prefixes[]).
Connections: azure.virtualNetworkPeering, azure.vpnConnection
(config state: connected|disconnected, bgp: bool).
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
