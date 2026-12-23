"""DNS resolution model (simcore).

Behaviour basis: docs/architecture/NETWORK_BEHAVIOR.md (Microsoft Learn,
checked 23 Dec 2026). Modelled: Azure-provided vs custom DNS servers on the
source VNet, private DNS zones linked to VNets with A records, named failure.
Not modelled: public recursion, TTL, conditional forwarding, auto-registration.
Simulated DNS never resolves real names.
After-MVP (simcore-0.5.0) Private Endpoint DNS, basis Microsoft Learn
"Azure Private Endpoint private DNS zone values" (checked 23 Dec 2026)
https://learn.microsoft.com/en-ie/azure/private-link/private-endpoint-dns
(locale URL as returned by search): the service FQDN CNAMEs to a
privatelink name; a private DNS zone (privatelink.<service>...) linked to
the source VNet overrides resolution to the private endpoint's private
IP; without that link the name resolves to the modelled public IP.
DNS resolution and access control are independent: a public answer for a
service with public_network_access=disabled still resolves, and the
service then rejects the connection (modelled in traffic).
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
    endpoint = _private_endpoint_for_host(topology, host)
    if endpoint is not None:
        return _resolve_private_endpoint(topology, source_vnet_id, host,
                                         endpoint, trace)
    for zone in of_type(topology, "azure.privateDnsZone"):
        linked = config(zone).get("linked_vnet_ids") or []
        if source_vnet_id not in linked:
            trace.append({"step": "private-zone-skip", "zone": zone["id"],
                          "explanation": f"private DNS zone {zone['id']} is not linked to VNet {source_vnet_id}; its records are invisible here"})
            continue
        records = _zone_records(zone)
        trace.append({"step": "private-zone", "zone": zone["id"],
                      "explanation": f"private DNS zone {zone['id']} is linked to VNet {source_vnet_id}"})
        answer = _record_for(records, _zone_name(zone), host)
        if answer:
            return {"hostname": host, "answer": answer,
                    "outcome": "resolved", "trace": trace,
                    "explanation": f"{host} -> {answer} via private DNS zone {zone['id']} linked to {source_vnet_id}"}
    return {"hostname": host, "answer": None, "outcome": "dns-failure",
            "trace": trace,
            "explanation": (f"no record for {host}: no private DNS zone linked to "
                            f"VNet {source_vnet_id} contains it (public recursion "
                            "is MISSING in this model)")}


def _zone_name(zone):
    cfg = config(zone)
    name = cfg.get("zone_name") or cfg.get("name") or ""
    return str(name).strip().lower().rstrip(".")


def _record_for(records, zone_name, host):
    """Record value for host: full name, or short name inside the zone."""
    if host in records:
        return records[host]
    if zone_name and host.endswith("." + zone_name):
        return records.get(host[: -(len(zone_name) + 1)])
    return None


def _private_endpoint_for_host(topology, host):
    for res in of_type(topology, "azure.privateEndpoint"):
        cfg = config(res)
        fqdn = str(cfg.get("fqdn") or cfg.get("hostname") or "").lower()
        if fqdn.rstrip(".") == host:
            return res
    return None


def privatelink_name(endpoint, host):
    """CNAME target: config privatelink_fqdn, else insert privatelink.

    after the first label (st.blob.core.windows.net ->
    st.privatelink.blob.core.windows.net). Services whose privatelink
    suffix differs (e.g. Key Vault vaultcore) set privatelink_fqdn.
    """
    cfg = config(endpoint)
    explicit = str(cfg.get("privatelink_fqdn") or "").strip().lower()
    if explicit:
        return explicit.rstrip(".")
    first, _, rest = host.partition(".")
    return f"{first}.privatelink.{rest}" if rest else host


def _resolve_private_endpoint(topology, source_vnet_id, host, endpoint, trace):
    cfg = config(endpoint)
    pl_name = privatelink_name(endpoint, host)
    zone_name = pl_name.split(".", 1)[1] if "." in pl_name else pl_name
    trace.append({
        "step": "privatelink-cname", "private_endpoint": endpoint["id"],
        "explanation": (f"public DNS CNAME {host} -> {pl_name} (private "
                        f"endpoint {endpoint['id']}); a linked private DNS "
                        f"zone {zone_name} overrides this to the private IP")})
    base = {"hostname": host, "private_endpoint_id": endpoint["id"],
            "privatelink_name": pl_name,
            "public_network_access": cfg.get("public_network_access")}
    for zone in of_type(topology, "azure.privateDnsZone"):
        if _zone_name(zone) != zone_name:
            continue
        linked = config(zone).get("linked_vnet_ids") or []
        if source_vnet_id not in linked:
            trace.append({"step": "private-zone-skip", "zone": zone["id"],
                          "explanation": f"privatelink zone {zone_name} ({zone['id']}) is not linked to VNet {source_vnet_id}; its private record is invisible here"})
            continue
        records = _zone_records(zone)
        answer = _record_for(records, zone_name, pl_name) or \
            _record_for(records, zone_name, host)
        if answer:
            return {**base, "answer": answer, "outcome": "resolved",
                    "via": "private", "trace": trace,
                    "explanation": f"{host} -> {pl_name} -> {answer} via private DNS zone {zone_name} linked to {source_vnet_id} (private endpoint {endpoint['id']})"}
        if cfg.get("dns_zone_group") or \
                cfg.get("private_dns_zone_id") == zone["id"]:
            answer = cfg.get("private_ip")
            trace.append({"step": "dns-zone-group", "zone": zone["id"],
                          "explanation": f"modelled DNS zone group on {endpoint['id']} maintains the A record in {zone_name}"})
            return {**base, "answer": answer, "outcome": "resolved",
                    "via": "private", "trace": trace,
                    "explanation": f"{host} -> {pl_name} -> {answer} via private DNS zone {zone_name} linked to {source_vnet_id} (private endpoint {endpoint['id']}, zone-group record)"}
        return {**base, "answer": None, "outcome": "dns-failure",
                "via": "private", "trace": trace,
                "explanation": (f"privatelink zone {zone_name} is linked to "
                                f"VNet {source_vnet_id} but has no A record "
                                f"for {pl_name}; resolution fails instead of "
                                "falling back to the public IP (model)")}
    public_ip = cfg.get("public_ip")
    if public_ip:
        return {**base, "answer": public_ip, "outcome": "resolved",
                "via": "public", "trace": trace,
                "explanation": (f"{host} -> {pl_name} -> {public_ip} (public IP): "
                                f"no privatelink zone {zone_name} linked to "
                                f"VNet {source_vnet_id}, so the private "
                                "endpoint is bypassed")}
    return {**base, "answer": None, "outcome": "dns-failure", "via": "public",
            "trace": trace,
            "explanation": (f"no privatelink zone {zone_name} linked to VNet "
                            f"{source_vnet_id} and no modelled public IP for "
                            f"{host}; resolution cannot be verified in this model")}
