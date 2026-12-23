"""Traffic simulation: ICMP/TCP/HTTP requests over a topology (simcore).

Behaviour basis: docs/architecture/NETWORK_BEHAVIOR.md + SIMULATION_ENGINE.md
(Microsoft Learn, checked 23 Dec 2026). Deterministic discrete events:
same topology + request + seed => identical events and snapshot hash.
Outcomes: delivered | denied | no-route | dns-failure |
invalid-configuration | destination-unavailable | timeout.
Timeout is modelled only for forwarding loops / hop-bound exhaustion and a
destination explicitly configured responds=false (silent drop); NSG deny is
reported as denied with the rule named, per product requirement.
"""
from __future__ import annotations

import copy
import hashlib
import json

from .dns import resolve_dns
from .ipam import parse_ip, parse_network
from .nsg import evaluate_flow, validate_rules
from .routing import effective_routes, select_route
from .topology import config, of_type, resources_by_id, validate_topology, vnet_spaces

ENGINE_VERSION = "simcore-0.2.0"
MAX_HOPS = 16
OUTCOMES = ("delivered", "denied", "no-route", "dns-failure",
            "invalid-configuration", "destination-unavailable", "timeout")


def snapshot_hash(topology, request):
    canonical = json.dumps({"topology": topology, "request": request},
                           sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _endpoint(topology, by_id, ref):
    """Resolve a resource id or IP to an endpoint dict, or None."""
    res = by_id.get(ref)
    if res is None:
        try:
            ip = str(parse_ip(ref))
        except ValueError:
            return None
        return _endpoint_by_ip(topology, by_id, ip) or {
            "resource_id": None, "ip": ip, "subnet_id": None, "vnet_id": None,
            "onprem_id": None, "nic_id": None, "kind": "external"}
    return _endpoint_of_resource(topology, by_id, res)


def _endpoint_of_resource(topology, by_id, res):
    cfg = config(res)
    rtype = res.get("type")
    if rtype == "azure.virtualMachine":
        nic = by_id.get(cfg.get("nic_id") or "")
        if nic is None:  # fall back to a NIC whose parent chain names the VM
            nic = next((n for n in of_type(topology, "azure.networkInterface")
                        if config(n).get("vm_id") == res["id"]), None)
        if nic is None:
            return {"resource_id": res["id"], "ip": None, "subnet_id": None,
                    "vnet_id": None, "onprem_id": None, "nic_id": None,
                    "kind": "vm-no-nic", "resource": res}
        ep = _endpoint_of_resource(topology, by_id, nic)
        ep.update(resource_id=res["id"], kind="vm", resource=res)
        return ep
    if rtype in ("azure.networkInterface", "azure.virtualAppliance"):
        subnet = by_id.get(res.get("parent_id"))
        return {"resource_id": res["id"], "ip": cfg.get("private_ip"),
                "subnet_id": subnet["id"] if subnet else None,
                "vnet_id": subnet.get("parent_id") if subnet else None,
                "onprem_id": None,
                "nic_id": res["id"] if rtype == "azure.networkInterface" else None,
                "kind": "nic" if rtype == "azure.networkInterface" else "appliance",
                "resource": res}
    if rtype == "hybrid.host":
        return {"resource_id": res["id"], "ip": cfg.get("private_ip"),
                "subnet_id": None, "vnet_id": None,
                "onprem_id": res.get("parent_id"), "nic_id": None,
                "kind": "host", "resource": res}
    if cfg.get("private_ip"):
        return {"resource_id": res["id"], "ip": cfg.get("private_ip"),
                "subnet_id": res.get("parent_id"), "vnet_id": None,
                "onprem_id": None, "nic_id": None, "kind": "resource",
                "resource": res}
    return None


def _endpoint_by_ip(topology, by_id, ip):
    for res in topology.get("resources", []):
        if config(res).get("private_ip") == ip and res.get("type") in (
                "azure.networkInterface", "azure.virtualAppliance", "hybrid.host"):
            return _endpoint_of_resource(topology, by_id, res)
    return None


def _subnet_containing(topology, vnet_id, ip):
    dst = parse_ip(ip)
    for sn in of_type(topology, "azure.subnet"):
        if sn.get("parent_id") == vnet_id:
            try:
                if dst in parse_network(config(sn).get("prefix", "")):
                    return sn
            except ValueError:
                continue
    return None


def _vnet_containing(topology, ip):
    dst = parse_ip(ip)
    for vnet in of_type(topology, "azure.virtualNetwork"):
        for space in vnet_spaces(vnet):
            try:
                if dst in parse_network(space):
                    return vnet
            except ValueError:
                continue
    return None


def _nsg_rules(by_id, resource):
    if resource is None:
        return None
    nsg = by_id.get(config(resource).get("nsg_id") or "")
    return list(config(nsg).get("rules") or []) if nsg else None


def _vnet_prefixes(topology):
    prefixes = []
    for vnet in of_type(topology, "azure.virtualNetwork"):
        prefixes += vnet_spaces(vnet)
    return prefixes


class _Run:
    def __init__(self, topology, request):
        self.topology = topology
        self.by_id = resources_by_id(topology)
        self.request = request
        self.events = []
        self.packet = None

    def event(self, kind, decision, explanation, from_id=None, to_id=None,
              evaluated=None, state=None):
        e = {"seq": len(self.events) + 1, "t_logical": len(self.events) + 1,
             "kind": kind, "from_resource": from_id, "to_resource": to_id,
             "packet": dict(self.packet) if self.packet else None,
             "evaluated": evaluated, "decision": decision,
             "explanation": explanation, "resulting_state": state}
        self.events.append(e)
        return e

    def finish(self, outcome, explanation, extra=None):
        self.event("outcome", outcome, explanation, state=outcome)
        result = {"outcome": outcome, "explanation": explanation,
                  "events": self.events, "engine_version": ENGINE_VERSION,
                  "snapshot_hash": snapshot_hash(self.topology, self.request),
                  "request": copy.deepcopy(self.request)}
        if extra:
            result.update(extra)
        return result


def simulate_request(topology, request):
    """Simulate one ping/tcp/dns/http request. Pure and deterministic."""
    topology = copy.deepcopy(topology or {})
    request = dict(request or {})
    kind = str(request.get("kind") or "ping").lower()
    run = _Run(topology, request)
    by_id = run.by_id

    findings = validate_topology(topology)
    for nsg in of_type(topology, "azure.networkSecurityGroup"):
        for err in validate_rules(config(nsg).get("rules")):
            findings.append({"code": "nsg-rule-invalid", "severity": "error",
                             "message": f"{nsg['id']}: {err}",
                             "resource_id": nsg["id"]})
    if findings:
        run.event("validation", "invalid",
                  "; ".join(f["message"] for f in findings), state="invalid")
        return run.finish("invalid-configuration",
                          "topology validation failed: " +
                          "; ".join(f["message"] for f in findings),
                          {"findings": findings})

    source = _endpoint(topology, by_id, request.get("source"))
    if source is None or not source.get("ip"):
        return run.finish("invalid-configuration",
                          f"source {request.get('source')!r} MISSING or has no IP/NIC in topology")
    if source.get("resource") is not None and \
            config(source["resource"]).get("power_state") == "stopped":
        return run.finish("invalid-configuration",
                          f"source {source['resource_id']} is stopped (power_state=stopped)")

    protocol = "icmp" if kind == "ping" else "tcp"
    dst_port = request.get("destination_port")
    if kind in ("tcp", "http") and dst_port is None:
        dst_port = 443 if request.get("scheme") == "https" else 80
    run.packet = {"protocol": protocol, "src_ip": source["ip"],
                  "dst_ip": None,
                  "src_port": (request.get("source_port", 50000)
                               if protocol == "tcp" else None),
                  "dst_port": int(dst_port) if protocol == "tcp" else None}

    # Destination: hostname (DNS first) or IP/resource.
    dst_ref = request.get("destination")
    if kind == "dns" or request.get("destination_host"):
        hostname = request.get("destination_host") or dst_ref
        dns = resolve_dns(topology, source.get("vnet_id"), hostname)
        for step in dns["trace"]:
            run.event("dns", "info", step["explanation"],
                      from_id=source["resource_id"], evaluated=step,
                      state="resolving")
        if dns["outcome"] != "resolved":
            return run.finish("dns-failure", dns["explanation"], {"dns": dns})
        run.event("dns", "resolved", dns["explanation"],
                  from_id=source["resource_id"], evaluated={"answer": dns["answer"]},
                  state="resolved")
        if kind == "dns":
            return run.finish("delivered", dns["explanation"], {"dns": dns})
        dst_ref = dns["answer"]
    destination = _endpoint(topology, by_id, dst_ref)
    if destination is None or not destination.get("ip"):
        return run.finish("invalid-configuration",
                          f"destination {dst_ref!r} MISSING or has no IP in topology")
    run.packet["dst_ip"] = destination["ip"]

    forward = _forward(run, source, destination)
    if forward is not None:
        return forward
    # Return path: routing must also work; NSG return is stateful.
    run.packet = {**run.packet, "src_ip": destination["ip"],
                  "dst_ip": source["ip"],
                  "src_port": run.packet["dst_port"],
                  "dst_port": run.packet["src_port"]}
    run.event("stateful-return", "allow",
              "return traffic of an established flow; NSGs are stateful, no "
              "separate rule required (model); return routing still evaluated",
              from_id=destination["resource_id"], to_id=source["resource_id"],
              state="returning")
    back = _forward(run, destination, source, returning=True)
    if back is not None:
        return back
    extra = {}
    if kind == "http":
        status = int(config(destination.get("resource") or {}).get("http_status", 200))
        extra = {"http_status": status}
        return run.finish("delivered",
                          f"HTTP {status} from {destination['ip']} (modelled response)",
                          extra)
    label = "ICMP echo reply received" if kind == "ping" else \
        f"TCP connection established to {destination['ip']}:{run.request.get('destination_port', dst_port)}"
    return run.finish("delivered", f"{label}; {source['ip']} -> {destination['ip']} delivered hop by hop")


def _forward(run, source, destination, returning=False):
    """Walk source -> destination. Returns a finish() result or None if arrived."""
    topology, by_id = run.topology, run.by_id
    packet = {"protocol": run.packet["protocol"], "src_ip": run.packet["src_ip"],
              "dst_ip": run.packet["dst_ip"], "src_port": run.packet["src_port"],
              "dst_port": run.packet["dst_port"]}
    ctx = {"virtual_network_prefixes": _vnet_prefixes(topology)}
    dst_ip = destination["ip"]

    # Outbound NSG at the source (NIC first, then subnet) for Azure sources.
    if source.get("subnet_id") and not returning:
        subnet = by_id.get(source["subnet_id"])
        nic = by_id.get(source.get("nic_id") or "")
        result = evaluate_flow(_nsg_rules(by_id, subnet), _nsg_rules(by_id, nic),
                               "outbound", packet, ctx)
        run.event("nsg-evaluation", result["decision"], result["explanation"],
                  from_id=source["resource_id"], to_id=source["subnet_id"],
                  evaluated={"scope": "outbound", "trace": result["trace"]},
                  state="forwarding" if result["decision"] == "allow" else "dropped")
        if result["decision"] == "deny":
            return run.finish("denied", "outbound NSG denied: " + result["explanation"])

    current_subnet_id = source.get("subnet_id")
    current_vnet_id = source.get("vnet_id")
    origin_vnet_id = current_vnet_id
    visited = set()
    hops = 0
    while True:
        hops += 1
        if hops > MAX_HOPS:
            return run.finish("timeout",
                              f"hop bound {MAX_HOPS} exceeded; forwarding loop suspected (modelled silent drop)")
        # Arrived in destination subnet / on-prem network?
        if destination.get("subnet_id") and current_subnet_id == destination["subnet_id"]:
            break
        if destination.get("onprem_id") and source.get("onprem_id") == destination["onprem_id"] \
                and current_subnet_id is None:
            break
        if current_subnet_id is None:
            # On-prem source heading to Azure: needs a connected VPN tunnel.
            tunnel = _tunnel_for_onprem(run, source, destination)
            if tunnel is None:
                return run.finish("no-route",
                                  "no connected VPN tunnel from the on-premises "
                                  "network toward Azure (tunnel state/prefix MISSING)")
            run.event("tunnel", "forward",
                      f"packet enters VPN tunnel {tunnel['id']} toward Azure (modelled state, no crypto/telemetry)",
                      from_id=source["resource_id"], evaluated={"connection": tunnel["id"]},
                      state="in-tunnel")
            gw_vnet = _vpn_azure_vnet(run, tunnel)
            current_vnet_id = gw_vnet
            sn = _subnet_containing(topology, gw_vnet, dst_ip)
            if sn is None:
                return run.finish("no-route",
                                  f"destination {dst_ip} is not in gateway VNet {gw_vnet} and no further route is modelled from the gateway")
            current_subnet_id = sn["id"]
            continue

        routes = effective_routes(topology, current_subnet_id)
        selection = select_route(routes, dst_ip)
        route = selection["route"]
        run.event("route-selection",
                  "forward" if route and route["next_hop_type"] != "None" else "no-route",
                  selection["explanation"], from_id=current_subnet_id,
                  evaluated={"route": route, "candidates": selection["candidates"]},
                  state="forwarding")
        if route is None or route["next_hop_type"] == "None":
            return run.finish("no-route",
                              f"no route from subnet {current_subnet_id} to {dst_ip}: "
                              + selection["explanation"] +
                              " (peering is non-transitive; a UDR via an appliance/firewall or direct peering is required)" if route and route["source"] == "system" else
                              f"no route from subnet {current_subnet_id} to {dst_ip}: " + selection["explanation"])
        hop_key = (current_subnet_id, route["prefix"], route["next_hop_type"],
                   route.get("next_hop_ip"))
        if hop_key in visited:
            return run.finish("timeout",
                              f"forwarding loop detected at subnet {current_subnet_id} "
                              f"via {route['prefix']} -> {route['next_hop_type']} (modelled silent drop)")
        visited.add(hop_key)
        hop = route["next_hop_type"]
        if hop == "Internet":
            if destination.get("kind") == "external" and \
                    not parse_ip(dst_ip).is_private:
                run.event("hop", "delivered",
                          f"egress to Internet toward {dst_ip} (model boundary)",
                          from_id=current_subnet_id, state="delivered")
                return None
            return run.finish("no-route",
                              f"route from {current_subnet_id} sends private destination "
                              f"{dst_ip} to Internet; no private path exists in this topology")
        if hop == "VirtualAppliance":
            appliance = _endpoint_by_ip(topology, by_id, route.get("next_hop_ip") or "")
            if appliance is None or appliance.get("kind") != "appliance":
                return run.finish("destination-unavailable",
                                  f"UDR next hop {route.get('next_hop_ip')} is not a modelled virtual appliance in this topology")
            acfg = config(appliance["resource"])
            if acfg.get("power_state") == "stopped" or acfg.get("forwarding") is False:
                return run.finish("destination-unavailable",
                                  f"virtual appliance {appliance['resource_id']} is not forwarding (power_state/forwarding config)")
            run.event("hop", "forward",
                      f"packet forwarded to virtual appliance {appliance['resource_id']} ({route['next_hop_ip']}) in subnet {appliance['subnet_id']}",
                      from_id=current_subnet_id, to_id=appliance["resource_id"],
                      evaluated={"route": route}, state="forwarding")
            current_subnet_id = appliance["subnet_id"]
            current_vnet_id = appliance["vnet_id"]
            continue
        if hop == "VirtualNetworkGateway":
            tunnel = _tunnel_for_vnet(run, current_vnet_id)
            if tunnel is None:
                return run.finish("no-route",
                                  "gateway route selected but no connected VPN tunnel exists for this VNet")
            run.event("tunnel", "forward",
                      f"packet enters VPN tunnel {tunnel['id']} toward on-premises prefix containing {dst_ip} (modelled state, no crypto/telemetry)",
                      from_id=current_subnet_id, evaluated={"connection": tunnel["id"]},
                      state="in-tunnel")
            if destination.get("onprem_id"):
                break
            return run.finish("no-route",
                              f"destination {dst_ip} is behind the tunnel but no modelled on-premises host owns it")
        if hop == "VirtualNetwork":
            target_vnet = _vnet_containing(topology, dst_ip)
            if target_vnet is None:
                return run.finish("no-route",
                                  f"route says VirtualNetwork but {dst_ip} is in no modelled VNet")
            if target_vnet["id"] != current_vnet_id:
                peering = _peering_between(run, current_vnet_id, target_vnet["id"])
                if peering is None:
                    return run.finish("no-route",
                                      f"no peering between {current_vnet_id} and {target_vnet['id']} (peering is non-transitive)")
                if origin_vnet_id not in (None, current_vnet_id, target_vnet["id"]):
                    half = (config(peering).get("from") if peering.get("from") == current_vnet_id
                            else config(peering).get("to")) or {}
                    forwarded = half.get("allow_forwarded_traffic",
                                         config(peering).get("allow_forwarded_traffic", False))
                    if not forwarded:
                        return run.finish("denied",
                                          f"peering {peering['id']} does not allow forwarded traffic from {origin_vnet_id} into {target_vnet['id']} (allow_forwarded_traffic=false)")
                run.event("hop", "forward",
                          f"packet crosses VNet peering {peering['id']} {current_vnet_id} -> {target_vnet['id']} over the Azure backbone (model)",
                          from_id=current_vnet_id, to_id=target_vnet["id"],
                          evaluated={"connection": peering["id"]}, state="forwarding")
            sn = _subnet_containing(topology, target_vnet["id"], dst_ip)
            if sn is None:
                return run.finish("destination-unavailable",
                                  f"destination {dst_ip} is inside VNet {target_vnet['id']} address space but in no modelled subnet")
            run.event("hop", "forward",
                      f"packet delivered into subnet {sn['id']} of VNet {target_vnet['id']}",
                      from_id=current_subnet_id, to_id=sn["id"], state="forwarding")
            current_subnet_id, current_vnet_id = sn["id"], target_vnet["id"]
            continue
        return run.finish("no-route", f"next hop type {hop!r} is MISSING in this model")

    # Arrival: inbound NSG (subnet first, then NIC), destination state/ports.
    if destination.get("subnet_id") and not returning:
        subnet = by_id.get(destination["subnet_id"])
        nic = by_id.get(destination.get("nic_id") or "")
        result = evaluate_flow(_nsg_rules(by_id, subnet), _nsg_rules(by_id, nic),
                               "inbound", packet, ctx)
        run.event("nsg-evaluation", result["decision"], result["explanation"],
                  from_id=destination["subnet_id"],
                  to_id=destination["resource_id"],
                  evaluated={"scope": "inbound", "trace": result["trace"]},
                  state="forwarding" if result["decision"] == "allow" else "dropped")
        if result["decision"] == "deny":
            return run.finish("denied", "inbound NSG denied: " + result["explanation"])
    if returning:
        run.event("hop", "delivered", f"return packet arrived at {destination['ip']}",
                  to_id=destination["resource_id"], state="delivered")
        return None
    res = destination.get("resource")
    if res is not None and config(res).get("power_state") == "stopped":
        return run.finish("destination-unavailable",
                          f"destination {destination['resource_id']} is stopped (power_state=stopped)")
    if destination.get("kind") == "external":
        return run.finish("destination-unavailable",
                          f"no modelled resource owns {dst_ip}; destination unavailable in this topology")
    if res is not None and config(res).get("responds") is False:
        return run.finish("timeout",
                          f"destination {destination['resource_id']} silently drops traffic (responds=false, modelled timeout)")
    if packet["protocol"] == "tcp":
        listening = config(res).get("listening_ports") if res else None
        if listening is not None and packet["dst_port"] not in [int(p) for p in listening]:
            return run.finish("destination-unavailable",
                              f"TCP {packet['dst_port']} refused: destination {destination['resource_id']} "
                              f"listens on {listening} only (model)")
    run.event("hop", "delivered",
              f"packet arrived at {destination['resource_id']} ({dst_ip})",
              to_id=destination["resource_id"], state="delivered")
    return None


def _peering_between(run, a, b):
    for conn in run.topology.get("connections", []):
        if conn.get("type") == "azure.virtualNetworkPeering" and \
                {conn.get("from"), conn.get("to")} == {a, b}:
            return conn
    return None


def _tunnel_for_vnet(run, vnet_id):
    for conn in run.topology.get("connections", []):
        if conn.get("type") != "azure.vpnConnection":
            continue
        if config(conn).get("state", "connected") != "connected":
            continue
        if _vpn_azure_vnet(run, conn) == vnet_id:
            return conn
    return None


def _vpn_azure_vnet(run, conn):
    for end in ("from", "to"):
        res = run.by_id.get(conn.get(end))
        if not res:
            continue
        if res.get("type") == "azure.virtualNetwork":
            return res["id"]
        if res.get("type") == "azure.vpnGateway":
            return res.get("parent_id")
    return None


def _tunnel_for_onprem(run, source, destination):
    for conn in run.topology.get("connections", []):
        if conn.get("type") != "azure.vpnConnection":
            continue
        if config(conn).get("state", "connected") != "connected":
            continue
        for end in ("from", "to"):
            res = run.by_id.get(conn.get(end))
            if res and res.get("type") in ("azure.localNetworkGateway",
                                           "hybrid.onPremisesNetwork"):
                prefixes = config(res).get("address_prefixes") or []
                src = parse_ip(source["ip"])
                if any(src in parse_network(p) for p in prefixes):
                    return conn
    return None
