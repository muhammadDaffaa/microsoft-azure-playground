"""Routing: effective routes + longest-prefix selection.

Behaviour basis: docs/architecture/NETWORK_BEHAVIOR.md (Microsoft Learn
"Azure virtual network traffic routing", checked 23 Dec 2026):
system routes per subnet, peering/gateway propagation (incl. gateway
transit into spokes), UDR override, longest-prefix match, identical-prefix
precedence UDR > BGP > system. Azure exception (D7): a BGP route never
overrides a system/peering VirtualNetwork route, even when more specific;
UDRs still win by longest-prefix match.
"""
from __future__ import annotations

from .ipam import parse_ip, parse_network
from .topology import (config, gateway_transits, peering_half,
                       peering_peer_id, resources_by_id, vnet_spaces,
                       vpn_azure_vnet_id, vpn_connected,
                       vpn_remote_prefixes)

NEXT_HOP_TYPES = ("VirtualNetwork", "VirtualAppliance", "VirtualNetworkGateway",
                  "Internet", "None")
_SOURCE_RANK = {"udr": 0, "bgp": 1, "gateway": 2, "peering": 2, "system": 3}
_PRIVATE_NONE = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")


def _route(prefix, next_hop_type, source, next_hop_ip=None, name=None):
    return {"prefix": str(parse_network(prefix)), "next_hop_type": next_hop_type,
            "next_hop_ip": next_hop_ip, "source": source, "name": name}


def effective_routes(topology, subnet_id):
    """Effective route table for a subnet: system + peering + gateway + UDR."""
    by_id = resources_by_id(topology)
    subnet = by_id.get(subnet_id)
    if not subnet or subnet.get("type") != "azure.subnet":
        raise ValueError(f"subnet {subnet_id!r} MISSING in topology")
    vnet = by_id.get(subnet.get("parent_id"))
    if not vnet:
        raise ValueError(f"subnet {subnet_id!r} parent VNet MISSING")
    routes = []
    for space in vnet_spaces(vnet):
        routes.append(_route(space, "VirtualNetwork", "system", name="VNetLocal"))
    routes.append(_route("0.0.0.0/0", "Internet", "system", name="DefaultInternet"))
    for prefix in _PRIVATE_NONE:
        routes.append(_route(prefix, "None", "system", name="PrivateNone"))

    route_table = by_id.get(config(subnet).get("route_table_id") or "")
    propagate = True
    if route_table:
        propagate = config(route_table).get("propagate_gateway_routes", True)

    for conn in topology.get("connections", []):
        ctype, cfg = conn.get("type"), config(conn)
        if ctype == "azure.virtualNetworkPeering":
            peer = _peering_peer(conn, vnet, by_id)
            if peer is not None:
                for space in vnet_spaces(peer):
                    routes.append(_route(space, "VirtualNetwork", "peering",
                                         name=f"Peering:{conn.get('id')}"))
        elif ctype == "azure.vpnConnection" and propagate:
            if not vpn_connected(conn):
                continue
            if vnet["id"] not in _vpn_vnet_ids(conn, by_id):
                continue
            source = "bgp" if cfg.get("bgp") else "gateway"
            for prefix in _vpn_remote_prefixes(conn, by_id):
                routes.append(_route(prefix, "VirtualNetworkGateway", source,
                                     name=f"Gateway:{conn.get('id')}"))

    if propagate:
        # D5 gateway transit: spoke uses the hub gateway for on-prem prefixes.
        existing = {(r["prefix"], r["next_hop_type"]) for r in routes}
        for path in gateway_transits(topology, vnet["id"]):
            for prefix in path["prefixes"]:
                key = (str(parse_network(prefix)), "VirtualNetworkGateway")
                if key in existing:
                    continue
                existing.add(key)
                routes.append(_route(
                    prefix, "VirtualNetworkGateway",
                    "bgp" if path["bgp"] else "gateway",
                    name=f"GatewayTransit:{path['peering'].get('id')}"
                         f"/{path['vpn'].get('id')}"))

    if route_table:
        seen = set()
        for r in config(route_table).get("routes") or []:
            prefix = str(parse_network(r["prefix"]))
            if prefix in seen:
                raise ValueError(
                    f"route table {route_table['id']}: duplicate UDR prefix {prefix} "
                    "(Azure allows one UDR per prefix per table)")
            seen.add(prefix)
            hop = r.get("next_hop_type")
            if hop not in NEXT_HOP_TYPES:
                raise ValueError(
                    f"route table {route_table['id']}: next_hop_type {hop!r} "
                    f"must be one of {NEXT_HOP_TYPES}")
            routes.append(_route(prefix, hop, "udr",
                                 next_hop_ip=r.get("next_hop_ip"),
                                 name=r.get("name")))
    return routes


def _peering_peer(conn, vnet, by_id):
    """Peer VNet if this peering gives `vnet` access to it, else None.

    Directional halves: config.allow_virtual_network_access applies to both
    directions unless config.from/to overrides are given as
    {"allow_virtual_network_access": bool}.
    """
    half = peering_half(conn, vnet["id"])
    if half is None:
        return None
    allowed = half.get("allow_virtual_network_access", True)
    return by_id.get(peering_peer_id(conn, vnet["id"])) if allowed else None


def _vpn_vnet_ids(conn, by_id):
    azure_vnet = vpn_azure_vnet_id(by_id, conn)
    return {azure_vnet} if azure_vnet else set()


def _vpn_remote_prefixes(conn, by_id):
    return vpn_remote_prefixes(by_id, conn)


def select_route(routes, destination_ip):
    """Longest-prefix match; identical prefix: UDR > BGP > system.

    Azure exception (D7): BGP candidates are discarded when a system or
    peering VirtualNetwork route also matches the destination, however
    specific the BGP prefix is. UDRs are unaffected (still pure LPM).

    Returns {"route": route|None, "explanation": str, "candidates": [...]}.
    A selected next hop of None means no route (traffic dropped).
    """
    dst = parse_ip(destination_ip)
    candidates = [r for r in routes if dst in parse_network(r["prefix"])]
    if not candidates:
        return {"route": None, "candidates": [],
                "explanation": f"no route matches {dst}"}
    def key(r):
        return (parse_network(r["prefix"]).prefixlen,
                -_SOURCE_RANK.get(r["source"], 9))
    eligible = candidates
    shadowed_bgp = []
    if any(r["source"] in ("system", "peering")
           and r["next_hop_type"] == "VirtualNetwork" for r in candidates):
        shadowed_bgp = [r for r in candidates if r["source"] == "bgp"]
        eligible = [r for r in candidates if r["source"] != "bgp"]
    winner = max(eligible, key=key)
    beaten = [r for r in candidates if r is not winner]
    why = (f"{dst} matches {winner['prefix']} via {winner['next_hop_type']} "
           f"({winner['source']}"
           + (f" {winner['name']}" if winner.get("name") else "") + ")"
           f" — longest prefix /{parse_network(winner['prefix']).prefixlen}")
    if beaten:
        why += "; beat " + ", ".join(
            f"{r['prefix']} ({r['source']})" for r in
            sorted(beaten, key=lambda r: -parse_network(r["prefix"]).prefixlen))
    if shadowed_bgp:
        why += ("; BGP route(s) " + ", ".join(r["prefix"] for r in shadowed_bgp)
                + " not selected: Azure exception, BGP cannot override a "
                  "system/peering VirtualNetwork route")
    if winner["next_hop_type"] == "None":
        why += "; next hop None = no route, traffic dropped"
    return {"route": winner, "candidates": candidates, "explanation": why}
