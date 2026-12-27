"""Diagnostics: views over the same simcore computation (no duplicate logic).

ping/traceroute/tcp/udp/http/dns delegate to simulate_request; effective-routes
and nsg-trace expose the routing/policy modules directly.
"""
from __future__ import annotations

from .dns import resolve_dns
from .nsg import evaluate_flow
from .routing import effective_routes, select_route
from .topology import (config, resources_by_id, service_tag_prefixes,
                       validate_topology, virtual_network_tag_prefixes)
from .traffic import ENGINE_VERSION, simulate_request, snapshot_hash


def _base(topology, request, result):
    return {"engine_version": ENGINE_VERSION,
            "snapshot_hash": snapshot_hash(topology, request), **result}


def ping(topology, source, destination, destination_host=None):
    req = {"kind": "ping", "source": source, "destination": destination,
           "destination_host": destination_host}
    return simulate_request(topology, req)


def tcp_test(topology, source, destination, destination_port,
             destination_host=None):
    req = {"kind": "tcp", "source": source, "destination": destination,
           "destination_port": destination_port,
           "destination_host": destination_host}
    return simulate_request(topology, req)


def udp_test(topology, source, destination, destination_port=53,
             destination_host=None):
    req = {"kind": "udp", "source": source, "destination": destination,
           "destination_port": destination_port,
           "destination_host": destination_host}
    return simulate_request(topology, req)


def http_test(topology, source, destination_host, scheme="http"):
    req = {"kind": "http", "source": source,
           "destination_host": destination_host, "scheme": scheme}
    return simulate_request(topology, req)


def traceroute(topology, source, destination, destination_host=None):
    """Hop subsequence of the ping event stream (modelled hops, labelled)."""
    result = ping(topology, source, destination, destination_host)
    hops = [{"hop": i + 1, "kind": e["kind"],
             "from_resource": e["from_resource"],
             "to_resource": e["to_resource"], "decision": e["decision"],
             "explanation": e["explanation"]}
            for i, e in enumerate(result["events"])
            if e["kind"] in ("hop", "tunnel", "route-selection",
                             "nsg-evaluation", "dns")]
    return {**result, "hops": hops,
            "note": "modelled hops from the simulation event stream, not ICMP TTL probing of real devices"}


def dns_lookup(topology, source_vnet_id, hostname):
    findings = validate_topology(topology)
    result = resolve_dns(topology, source_vnet_id, hostname)
    return _base(topology, {"kind": "dns", "source_vnet_id": source_vnet_id,
                            "hostname": hostname},
                 {**result, "findings": findings})


def effective_routes_view(topology, subnet_id, destination_ip=None):
    routes = effective_routes(topology, subnet_id)
    view = {"subnet_id": subnet_id, "routes": routes, "findings":
            validate_topology(topology)}
    if destination_ip:
        view["selection"] = select_route(routes, destination_ip)
    return _base(topology, {"kind": "effective-routes",
                            "subnet_id": subnet_id,
                            "destination_ip": destination_ip}, view)


def nsg_trace(topology, endpoint_id, direction, packet):
    """Combined subnet+NIC NSG evaluation trace for one endpoint/packet."""
    by_id = resources_by_id(topology)
    endpoint = by_id.get(endpoint_id)
    if endpoint is None:
        raise ValueError(f"endpoint {endpoint_id!r} MISSING in topology")
    if endpoint.get("type") == "azure.networkInterface":
        nic, subnet = endpoint, by_id.get(endpoint.get("parent_id"))
    elif endpoint.get("type") == "azure.subnet":
        nic, subnet = None, endpoint
    else:
        raise ValueError("nsg-trace endpoint must be a subnet or NIC resource")

    def rules(res):
        if res is None:
            return None
        nsg = by_id.get(config(res).get("nsg_id") or "")
        return list(config(nsg).get("rules") or []) if nsg else None

    # D2: VirtualNetwork/Internet tags are scoped to the endpoint's VNet.
    vnet_id = subnet.get("parent_id") if subnet else None
    result = evaluate_flow(
        rules(subnet), rules(nic), direction, packet,
        {"virtual_network_prefixes":
         virtual_network_tag_prefixes(topology, vnet_id),
         "service_tag_prefixes": service_tag_prefixes(topology)})
    return _base(topology, {"kind": "nsg-trace", "endpoint_id": endpoint_id,
                            "direction": direction, "packet": packet},
                 {"endpoint_id": endpoint_id, "direction": direction,
                  "packet": packet, **result,
                  "findings": validate_topology(topology)})
