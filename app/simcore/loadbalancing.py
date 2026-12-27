"""Application Gateway / Load Balancer backend health (simcore-0.5.0).

Behaviour basis (Microsoft Learn, checked 23 Dec 2026):
- Application Gateway health monitoring: the gateway monitors backend-pool
  servers with probes and automatically stops sending traffic to unhealthy
  servers; incoming requests go only to healthy servers; a healthy HTTP
  probe response is 200-399.
  https://learn.microsoft.com/lt-lt/azure/application-gateway/application-gateway-probe-overview
  (locale URL as returned by search)
- Application Gateway with no healthy backend returns 502 Bad Gateway
  (not 503): https://learn.microsoft.com/en-us/azure/application-gateway/application-gateway-troubleshooting-502
- Load Balancer health probes decide whether a backend can receive new
  flows; an unhealthy instance stops receiving new connections, and when
  all probes are down no new flows are sent to the pool (default
  AllProbedDown). Load Balancer is L4: it produces no HTTP status.
  https://learn.microsoft.com/en-us/azure/load-balancer/components

Model: probe outcome is derived deterministically from modelled backend
state (power_state, responds, listening_ports vs probe port, http_status
for HTTP probes, inbound NSG vs the probe source). An explicit
config health="healthy"|"unhealthy" (or probe_healthy bool) on the
backend resource overrides derivation, for failure injection.
Not modelled: probe interval/threshold timing, cookie affinity,
path-based routing, WAF, TLS termination, SNAT port behaviour, and
established-flow preservation when a backend turns unhealthy.
"""
from __future__ import annotations

import hashlib

from .nsg import AZURE_LOAD_BALANCER_IP, evaluate_flow
from .topology import (config, resources_by_id, service_tag_prefixes,
                       virtual_network_tag_prefixes)


def backend_specs(lb_resource):
    """Normalised backend pool: [{resource_id|ip, port?}] in config order."""
    cfg = config(lb_resource)
    specs = []
    for entry in cfg.get("backend_pool") or []:
        if isinstance(entry, str):
            specs.append({"resource_id": entry})
        elif isinstance(entry, dict):
            specs.append(dict(entry))
    for rid in cfg.get("backend_ids") or cfg.get("backend_pool_ids") or []:
        specs.append({"resource_id": rid})
    return specs


def probe_config(lb_resource):
    cfg = config(lb_resource)
    probe = dict(cfg.get("probe") or {})
    is_appgw = lb_resource.get("type") == "azure.applicationGateway"
    probe.setdefault("protocol", "http" if is_appgw else "tcp")
    probe.setdefault("port", cfg.get("backend_port") or
                     cfg.get("frontend_port") or 80)
    probe.setdefault("path", "/")
    return probe


def _backend_endpoint(topology, by_id, spec):
    """(resource, ip, subnet_id, vnet_id, nic_id) for one pool entry."""
    res = by_id.get(spec.get("resource_id") or "")
    if res is None:
        return None, spec.get("ip"), None, None, None
    cfg = config(res)
    if res.get("type") == "azure.virtualMachine":
        nic = by_id.get(cfg.get("nic_id") or "")
        if nic is None:
            nic = next((n for n in topology.get("resources", [])
                        if n.get("type") == "azure.networkInterface"
                        and config(n).get("vm_id") == res["id"]), None)
        if nic is not None:
            subnet = by_id.get(nic.get("parent_id"))
            return (res, config(nic).get("private_ip"),
                    subnet["id"] if subnet else None,
                    subnet.get("parent_id") if subnet else None, nic["id"])
        return res, cfg.get("private_ip"), None, None, None
    subnet = by_id.get(res.get("parent_id"))
    if subnet is not None and subnet.get("type") == "azure.subnet":
        return (res, cfg.get("private_ip"), subnet["id"],
                subnet.get("parent_id"), res["id"])
    return res, cfg.get("private_ip") or spec.get("ip"), None, None, None


def _nsg_rules(by_id, resource):
    if resource is None:
        return None
    nsg = by_id.get(config(resource).get("nsg_id") or "")
    return list(config(nsg).get("rules") or []) if nsg else None


def backend_health(topology, lb_resource):
    """Probe every backend; returns [{resource_id, ip, healthy, reason}]."""
    by_id = resources_by_id(topology)
    cfg = config(lb_resource)
    probe = probe_config(lb_resource)
    is_appgw = lb_resource.get("type") == "azure.applicationGateway"
    # LB probes originate from 168.63.129.16 (AzureLoadBalancer tag).
    # AppGW probes originate from the gateway subnet; modelled source is
    # the configured private frontend IP when present.
    probe_source = cfg.get("probe_source_ip") or (
        cfg.get("frontend_ip") if is_appgw else AZURE_LOAD_BALANCER_IP)
    results = []
    for spec in backend_specs(lb_resource):
        res, ip, subnet_id, vnet_id, nic_id = _backend_endpoint(
            topology, by_id, spec)
        rid = spec.get("resource_id") or ip
        entry = {"resource_id": rid, "ip": ip, "healthy": False,
                 "reason": "", "probe": dict(probe)}
        if res is None and not ip:
            entry["reason"] = "backend MISSING in topology"
            results.append(entry)
            continue
        bcfg = config(res) if res else {}
        explicit = bcfg.get("health") or spec.get("health")
        if explicit in ("healthy", "unhealthy"):
            entry["healthy"] = explicit == "healthy"
            entry["reason"] = f"explicit modelled health={explicit}"
            results.append(entry)
            continue
        if isinstance(bcfg.get("probe_healthy"), bool):
            entry["healthy"] = bcfg["probe_healthy"]
            entry["reason"] = ("explicit modelled probe_healthy="
                               f"{bcfg['probe_healthy']}")
            results.append(entry)
            continue
        if bcfg.get("power_state") == "stopped":
            entry["reason"] = "backend is stopped (power_state=stopped)"
        elif bcfg.get("responds") is False:
            entry["reason"] = "backend silently drops traffic (responds=false)"
        elif not ip:
            entry["reason"] = "backend has no modelled IP"
        elif bcfg.get("listening_ports") is not None and \
                int(probe["port"]) not in [int(p) for p in bcfg["listening_ports"]]:
            entry["reason"] = (
                f"nothing listens on probe port {probe['port']} "
                f"(listening_ports={bcfg['listening_ports']})")
        elif str(probe["protocol"]).lower() in ("http", "https") and \
                not 200 <= int(bcfg.get("http_status", 200)) <= 399:
            entry["reason"] = (
                f"HTTP probe {probe.get('path', '/')} returned "
                f"{bcfg.get('http_status')} (healthy is 200-399)")
        elif probe_source and subnet_id:
            packet = {"protocol": "tcp", "src_ip": probe_source,
                      "dst_ip": ip, "src_port": 50000,
                      "dst_port": int(probe["port"]),
                      "src_asg_ids": [], "dst_asg_ids": []}
            result = evaluate_flow(
                _nsg_rules(by_id, by_id.get(subnet_id)),
                _nsg_rules(by_id, by_id.get(nic_id or "")),
                "inbound", packet,
                {"virtual_network_prefixes":
                 virtual_network_tag_prefixes(topology, vnet_id),
                 "service_tag_prefixes": service_tag_prefixes(topology)})
            if result["decision"] == "deny":
                entry["reason"] = (
                    f"probe from {probe_source} blocked by NSG: "
                    + result["explanation"])
            elif result["decision"] == "indeterminate":
                # Health cannot be claimed either way in this model.
                entry["reason"] = (
                    f"probe from {probe_source} INDETERMINATE: "
                    + result["explanation"])
            else:
                entry["healthy"] = True
                entry["reason"] = (
                    f"probe {probe['protocol']} {ip}:{probe['port']} "
                    "succeeded (model)")
        else:
            entry["healthy"] = True
            entry["reason"] = (
                f"probe {probe['protocol']} {ip}:{probe['port']} "
                "succeeded (model; no NSG probe-source check modelled)")
        results.append(entry)
    return results


def choose_backend(lb_resource, health, packet):
    """Deterministic healthy-backend selection, or None if none healthy.

    Load Balancer: hash of the flow 5-tuple over healthy backends (model
    of Azure's default hash-based distribution). Application Gateway:
    first healthy backend in pool order (round-robin state is not
    modelled, so a single request deterministically lands there).
    """
    healthy = [h for h in health if h["healthy"]]
    if not healthy:
        return None
    if lb_resource.get("type") == "azure.loadBalancer" and len(healthy) > 1:
        key = "|".join(str(packet.get(k)) for k in
                       ("protocol", "src_ip", "src_port", "dst_ip", "dst_port"))
        index = int(hashlib.sha256(key.encode()).hexdigest(), 16) % len(healthy)
        return healthy[index]
    return healthy[0]
