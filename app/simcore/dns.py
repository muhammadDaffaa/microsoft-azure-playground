"""DNS resolution model (simcore).

Behaviour basis: docs/architecture/NETWORK_BEHAVIOR.md (Microsoft Learn,
checked 23 Dec 2026). Modelled: Azure-provided vs custom DNS servers on the
source VNet, private DNS zones linked to VNets with A records, named failure.
Not modelled: public recursion, TTL, conditional forwarding, auto-registration.
Simulated DNS never resolves real names.
"""
from __future__ import annotations

from .topology import config, of_type, resources_by_id

AZURE_PROVIDED = "Azure-provided"


def _dns_settings(vnet):
    """(mode, servers) from VNet config; default Azure-provided."""
    cfg = config(vnet) if vnet else {}
    dns = cfg.get("dns") or {}
    servers = dns.get("servers") or cfg.get("dns_servers") or []
    if isinstance(servers, str):
        servers = [servers]
    mode = dns.get("mode") or ("custom" if servers and
                               servers != [AZURE_PROVIDED] else "azure")
    return mode, list(servers)


def _zone_records(zone):
    records = config(zone).get("records") or {}
    if isinstance(records, dict):
        return {str(k).lower(): str(v) for k, v in records.items()}
    return {str(r.get("name", "")).lower(): str(r.get("ip", ""))
            for r in records if isinstance(r, dict)}


def resolve_dns(topology, source_vnet_id, hostname):
    """Resolve hostname from a source VNet. Returns trace + answer/failure."""
    by_id = resources_by_id(topology)
    vnet = by_id.get(source_vnet_id) if source_vnet_id else None
    host = str(hostname or "").strip().lower().rstrip(".")
    trace = []
    if not host:
        return {"hostname": host, "answer": None, "outcome": "dns-failure",
                "trace": trace, "explanation": "empty hostname"}
    mode, servers = _dns_settings(vnet)
    trace.append({"step": "dns-server-selection", "mode": mode,
                  "servers": servers or [AZURE_PROVIDED],
                  "explanation": (f"VNet {source_vnet_id} uses "
                                  f"{'custom DNS servers ' + ', '.join(servers) if mode == 'custom' else 'Azure-provided DNS'} (model)")})
    if mode == "custom":
        # A custom server answers only if it is a modelled endpoint carrying
        # dns_records; anything else is an honest named failure, not a guess.
        for server in servers:
            for res in topology.get("resources", []):
                if config(res).get("private_ip") == server:
                    records = {str(k).lower(): str(v) for k, v in
                               (config(res).get("dns_records") or {}).items()}
                    trace.append({"step": "custom-server", "server": server,
                                  "resource": res["id"],
                                  "explanation": f"custom server {server} is modelled resource {res['id']}"})
                    if host in records:
                        return {"hostname": host, "answer": records[host],
                                "outcome": "resolved", "trace": trace,
                                "explanation": f"{host} -> {records[host]} via custom DNS server {server}"}
                    return {"hostname": host, "answer": None,
                            "outcome": "dns-failure", "trace": trace,
                            "explanation": f"custom DNS server {server} has no record for {host} (NXDOMAIN, model)"}
        return {"hostname": host, "answer": None, "outcome": "dns-failure",
                "trace": trace,
                "explanation": ("custom DNS server(s) "
                                f"{', '.join(servers) or 'MISSING'} are not modelled "
                                "endpoints with records; resolution cannot be "
                                "verified in this model")}
    # Azure-provided: private zones linked to the source VNet.
    for zone in of_type(topology, "azure.privateDnsZone"):
        linked = config(zone).get("linked_vnet_ids") or []
        if source_vnet_id not in linked:
            trace.append({"step": "private-zone-skip", "zone": zone["id"],
                          "explanation": f"private DNS zone {zone['id']} is not linked to VNet {source_vnet_id}; its records are invisible here"})
            continue
        records = _zone_records(zone)
        trace.append({"step": "private-zone", "zone": zone["id"],
                      "explanation": f"private DNS zone {zone['id']} is linked to VNet {source_vnet_id}"})
        if host in records:
            return {"hostname": host, "answer": records[host],
                    "outcome": "resolved", "trace": trace,
                    "explanation": f"{host} -> {records[host]} via private DNS zone {zone['id']} linked to {source_vnet_id}"}
    return {"hostname": host, "answer": None, "outcome": "dns-failure",
            "trace": trace,
            "explanation": (f"no record for {host}: no private DNS zone linked to "
                            f"VNet {source_vnet_id} contains it (public recursion "
                            "is MISSING in this model)")}
