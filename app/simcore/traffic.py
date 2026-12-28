"""Traffic simulation: ICMP/TCP/UDP/HTTP requests over a topology (simcore).

Behaviour basis: docs/architecture/NETWORK_BEHAVIOR.md + SIMULATION_ENGINE.md
(Microsoft Learn, checked 23 Dec 2026). Deterministic discrete events:
same topology + request + seed => identical events and snapshot hash.
Outcomes: delivered | denied | no-route | dns-failure |
invalid-configuration | destination-unavailable | timeout.
Timeout is modelled only for forwarding loops / hop-bound exhaustion and a
destination explicitly configured responds=false (silent drop); NSG deny is
reported as denied with the rule named, per product requirement.
After-MVP (simcore-0.5.0): Azure Firewall network rules on a
VirtualAppliance next hop, Private Endpoint destinations + privatelink
DNS, Application Gateway / Load Balancer frontend->healthy-backend
behaviour, service-tag UDRs, dual-stack IPv6 (request ip_version=6 or an
IPv6 destination). Basis/limitations: docs/architecture/NETWORK_BEHAVIOR.md.
"""
from __future__ import annotations

import copy
import hashlib
import json

from .dns import resolve_dns
from .firewall import evaluate_firewall_rules, validate_firewall_rules
from .ipam import parse_ip, parse_network
from .loadbalancing import backend_health, choose_backend
from .nsg import evaluate_flow, validate_rules
from .routing import effective_routes, select_route
from .topology import (config, gateway_transits, of_type, peering_half,
                       resources_by_id, service_tag_prefixes,
                       validate_topology, virtual_network_tag_prefixes,
                       vnet_spaces, vpn_azure_vnet_id, vpn_connected)

ENGINE_VERSION = "simcore-0.9.0"
MAX_HOPS = 16
OUTCOMES = ("delivered", "denied", "no-route", "dns-failure",
            "invalid-configuration", "destination-unavailable", "timeout",
            "indeterminate", "unsupported-scenario")
SUPPORTED_KINDS = ("ping", "tcp", "udp", "dns", "http")
SIMULATION_LIMITATIONS = [
    "Rule-based model of documented Azure behaviour, not a real Azure "
    "environment; no packets leave the simulator.",
    "NETWORK_ALLOWED does not guarantee application connectivity "
    "(see application_outcome).",
    "Catalog-only resource behaviour is MISSING and never simulated.",
]
# Master-prompt decision vocabulary, mapped at the result boundary;
# engine outcome names above stay unchanged for replay compatibility.
NETWORK_DECISIONS = {
    "delivered": "NETWORK_ALLOWED", "denied": "NETWORK_DENIED",
    "no-route": "NETWORK_DENIED", "dns-failure": "INDETERMINATE",
    "invalid-configuration": "INDETERMINATE",
    "destination-unavailable": "NETWORK_ALLOWED", "timeout": "INDETERMINATE",
    "indeterminate": "INDETERMINATE",
    "unsupported-scenario": "UNSUPPORTED_SCENARIO",
}


def snapshot_hash(topology, request):
    """Hash of topology + request + engine version.

    Including ENGINE_VERSION means a behaviour change invalidates old
    snapshot hashes instead of silently reusing them for different results.
    """
    canonical = json.dumps({"engine_version": ENGINE_VERSION,
                            "topology": topology, "request": request},
                           sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


# Not Internet destinations: RFC1918, CGNAT, loopback, link-local,
# multicast, unspecified. Documentation ranges (192.0.2.0/24 etc.) are
# deliberately treated as public so example public IPs simulate as Internet.
_NON_INTERNET = tuple(parse_network(p) for p in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
    "127.0.0.0/8", "169.254.0.0/16", "224.0.0.0/4", "0.0.0.0/8",
    # IPv6: ULA, link-local, loopback, multicast, unspecified.
    # 2001:db8::/32 documentation space is treated as public, as with IPv4.
    "fc00::/7", "fe80::/10", "::1/128", "ff00::/8", "::/128"))


def _is_internet_ip(ip):
    addr = parse_ip(ip)
    return not any(addr.version == net.version and addr in net
                   for net in _NON_INTERNET)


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


def _ip_str(value):
    """Value as an IP string, or None (bool/dict config is not an address)."""
    if not isinstance(value, str):
        return None
    try:
        return str(parse_ip(value))
    except ValueError:
        return None


def _public_ip_of(by_id, *resources):
    """Public IP from NIC/VM config public_ip, or via public_ip_id resource."""
    for res in resources:
        if not res:
            continue
        cfg = config(res)
        if _ip_str(cfg.get("public_ip")):
            return _ip_str(cfg["public_ip"])
        pip = by_id.get(cfg.get("public_ip_id") or "")
        if pip:
            pcfg = config(pip)
            for key in ("ip_address", "public_ip", "address"):
                if _ip_str(pcfg.get(key)):
                    return _ip_str(pcfg[key])
    return None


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
                    "kind": "vm-no-nic", "resource": res,
                    "public_ip": _public_ip_of(by_id, res)}
        ep = _endpoint_of_resource(topology, by_id, nic)
        ep.update(resource_id=res["id"], kind="vm", resource=res,
                  public_ip=_public_ip_of(by_id, res, nic) or ep.get("public_ip"))
        return ep
    if rtype in ("azure.networkInterface", "azure.virtualAppliance",
                 "azure.azureFirewall", "azure.privateEndpoint"):
        subnet = by_id.get(res.get("parent_id"))
        kind = {"azure.networkInterface": "nic",
                "azure.virtualAppliance": "appliance",
                "azure.azureFirewall": "firewall",
                "azure.privateEndpoint": "private-endpoint"}[rtype]
        return {"resource_id": res["id"], "ip": cfg.get("private_ip"),
                "ip_v6": cfg.get("private_ip_v6"),
                "subnet_id": subnet["id"] if subnet else None,
                "vnet_id": subnet.get("parent_id") if subnet else None,
                "onprem_id": None,
                # Appliance carries its own NSG slot too (D4). Firewall /
                # private-endpoint subnet NSG policy is not modelled.
                "nic_id": res["id"] if kind in ("nic", "appliance") else None,
                "kind": kind,
                "asg_ids": list(cfg.get("asg_ids") or []),
                "resource": res, "public_ip": _public_ip_of(by_id, res)}
    if rtype in ("azure.applicationGateway", "azure.loadBalancer"):
        subnet = by_id.get(res.get("parent_id")) or \
            by_id.get(cfg.get("subnet_id") or "")
        frontend = cfg.get("frontend_ip") or cfg.get("private_ip") or \
            _public_ip_of(by_id, res)
        return {"resource_id": res["id"], "ip": frontend,
                "ip_v6": cfg.get("frontend_ip_v6"),
                "subnet_id": subnet["id"] if subnet else None,
                "vnet_id": subnet.get("parent_id") if subnet else None,
                "onprem_id": None, "nic_id": None,
                "kind": "application-gateway"
                        if rtype == "azure.applicationGateway"
                        else "load-balancer",
                "resource": res, "public_ip": _public_ip_of(by_id, res)}
    if rtype == "azure.localNetworkGateway" and cfg.get("test_host_ip"):
        # Modelled on-premises test host behind the LNG prefixes: the
        # hybrid path endpoint the canvas can ping through the tunnel.
        return {"resource_id": res["id"], "ip": cfg.get("test_host_ip"),
                "subnet_id": None, "vnet_id": None,
                "onprem_id": res["id"], "nic_id": None,
                "kind": "onprem-host", "resource": res}
    if rtype == "hybrid.host":
        return {"resource_id": res["id"], "ip": cfg.get("private_ip"),
                "subnet_id": None, "vnet_id": None,
                "onprem_id": res.get("parent_id"), "nic_id": None,
                "kind": "host", "resource": res}
    if cfg.get("private_ip"):
        return {"resource_id": res["id"], "ip": cfg.get("private_ip"),
                "ip_v6": cfg.get("private_ip_v6"),
                "subnet_id": res.get("parent_id"), "vnet_id": None,
                "onprem_id": None, "nic_id": None, "kind": "resource",
                "resource": res}
    return None


def _endpoint_by_ip(topology, by_id, ip):
    for res in topology.get("resources", []):
        if res.get("type") in (
                "azure.networkInterface", "azure.virtualAppliance",
                "azure.azureFirewall", "azure.privateEndpoint", "hybrid.host",
                "azure.localNetworkGateway") \
                and ip in (config(res).get("private_ip"),
                           config(res).get("private_ip_v6"),
                           config(res).get("test_host_ip")):
            ep = _endpoint_of_resource(topology, by_id, res)
            if ep is not None and parse_ip(ip).version == 6:
                ep = {**ep, "ip": ip}
            return ep
    # D1: a NIC/VM public_ip resolves inbound to that endpoint; the packet
    # is modelled after NAT, i.e. addressed to the private IP for NSG/routing.
    for res in topology.get("resources", []):
        if res.get("type") in ("azure.virtualMachine",
                               "azure.networkInterface",
                               "azure.virtualAppliance") and \
                _public_ip_of(by_id, res) == ip:
            ep = _endpoint_of_resource(topology, by_id, res)
            if ep is not None:
                ep.update(public_ip=ip, via_public_ip=True)
                return ep
    return None


def _subnet_containing(topology, vnet_id, ip):
    dst = parse_ip(ip)
    for sn in of_type(topology, "azure.subnet"):
        if sn.get("parent_id") != vnet_id:
            continue
        for key in ("prefix", "prefix_v6"):
            try:
                net = parse_network(config(sn).get(key, ""))
            except ValueError:
                continue
            if dst.version == net.version and dst in net:
                return sn
    return None


def _vnet_containing(topology, ip):
    dst = parse_ip(ip)
    for vnet in of_type(topology, "azure.virtualNetwork"):
        for space in vnet_spaces(vnet):
            try:
                net = parse_network(space)
            except ValueError:
                continue
            if dst.version == net.version and dst in net:
                return vnet
    return None


def _nsg_rules(by_id, resource):
    if resource is None:
        return None
    nsg = by_id.get(config(resource).get("nsg_id") or "")
    return list(config(nsg).get("rules") or []) if nsg else None


def _nsg_ctx(topology, vnet_id):
    """NSG service-tag context for the VNet where evaluation happens (D2).

    service_tag_prefixes carries the modelled prefixes for registry
    tags beyond VirtualNetwork/Internet/AzureLoadBalancer (M3); a tag
    with nothing modelled evaluates INDETERMINATE, never invented.
    """
    return {"virtual_network_prefixes":
            virtual_network_tag_prefixes(topology, vnet_id),
            "service_tag_prefixes": service_tag_prefixes(topology)}


class _Run:
    def __init__(self, topology, request):
        self.topology = topology
        self.by_id = resources_by_id(topology)
        self.request = request
        self.events = []
        self.packet = None
        self.egress_to_external = False

    def event(self, kind, decision, explanation, from_id=None, to_id=None,
              evaluated=None, state=None):
        e = {"seq": len(self.events) + 1, "t_logical": len(self.events) + 1,
             "kind": kind, "from_resource": from_id, "to_resource": to_id,
             "packet": dict(self.packet) if self.packet else None,
             "evaluated": evaluated, "decision": decision,
             "explanation": explanation, "resulting_state": state}
        self.events.append(e)
        return e

    def summary(self, outcome):
        """Master-prompt result fields, derived from the event trace."""
        routes, rules = [], []
        for e in self.events:
            ev = e.get("evaluated") or {}
            if e["kind"] == "route-selection" and isinstance(ev, dict):
                routes.append({"subnet_id": e.get("from_resource"),
                               "route": ev.get("route"),
                               "decision": e.get("decision")})
            if e["kind"] == "nsg-evaluation" and isinstance(ev, dict):
                for entry in ev.get("trace") or []:
                    rules.append({"direction": ev.get("scope"), **entry})
        deciding = next((r for r in reversed(rules)
                         if r.get("decision") == "deny"), None)
        indeterminate_rules = [
            {"direction": entry.get("direction"), "scope": entry.get("scope"),
             **rule}
            for entry in rules
            for rule in entry.get("indeterminate_rules") or []]
        limitations = list(SIMULATION_LIMITATIONS)
        if indeterminate_rules:
            tags = sorted({tag for rule in indeterminate_rules
                           for tag in rule.get("service_tags") or []})
            limitations.append(
                f"Service tag(s) {', '.join(tags)} have no modelled "
                "prefixes in this topology; real prefixes are "
                "Microsoft-managed and never invented here, so rules "
                "naming them are INDETERMINATE unless a modelled "
                "service_tag_prefixes entry decides them.")
        packet = self.packet or {}
        return {
            "source": self.request.get("source"),
            "destination": self.request.get("destination")
                or self.request.get("destination_host"),
            "kind": str(self.request.get("kind") or "ping").lower(),
            # From the request, not the packet: the return walk swaps
            # src/dst ports in the packet.
            "protocol": packet.get("protocol") or {
                "ping": "icmp", "udp": "udp", "dns": "udp"}.get(
                    str(self.request.get("kind") or "ping").lower(), "tcp"),
            "destination_port": self.request.get("destination_port"),
            "evaluated_routes": routes,
            "evaluated_rules": rules,
            "deciding_rule": deciding,
            "indeterminate_rules": indeterminate_rules,
            "decision": NETWORK_DECISIONS.get(outcome,
                                              "UNSUPPORTED_SCENARIO"),
            "limitations": limitations,
        }

    def finish(self, outcome, explanation, extra=None):
        self.event("outcome", outcome, explanation, state=outcome)
        result = {"outcome": outcome,
                  "network_decision": NETWORK_DECISIONS.get(
                      outcome, "UNSUPPORTED_SCENARIO"),
                  # Network-allowed never claims application connectivity.
                  "application_outcome": outcome if outcome in (
                      "delivered", "destination-unavailable", "timeout")
                  else None,
                  "explanation": explanation,
                  "summary": self.summary(outcome),
                  "events": self.events, "engine_version": ENGINE_VERSION,
                  "snapshot_hash": snapshot_hash(self.topology, self.request),
                  "request": copy.deepcopy(self.request)}
        if extra:
            result.update(extra)
        return result


def _apply_ip_version(endpoint, version):
    """Endpoint with ip set to the requested family, or None if MISSING."""
    if endpoint is None:
        return None
    if version == 6:
        ip6 = endpoint.get("ip_v6")
        if not ip6 and endpoint.get("ip") and \
                parse_ip(endpoint["ip"]).version == 6:
            ip6 = endpoint["ip"]
        return {**endpoint, "ip": ip6} if ip6 else None
    return endpoint


def _requested_version(request, destination_ref):
    if str(request.get("ip_version")) == "6":
        return 6
    try:
        return parse_ip(destination_ref).version
    except (ValueError, TypeError):
        return 4


def simulate_request(topology, request):
    """Simulate one ping/tcp/dns/http request. Pure and deterministic."""
    topology = copy.deepcopy(topology or {})
    request = dict(request or {})
    kind = str(request.get("kind") or "ping").lower()
    run = _Run(topology, request)
    if kind not in SUPPORTED_KINDS:
        return run.finish(
            "unsupported-scenario",
            f"request kind {kind!r} is not modelled; supported kinds: "
            + ", ".join(SUPPORTED_KINDS)
            + ". No Azure behaviour is invented for unsupported scenarios.")
    by_id = run.by_id

    findings = validate_topology(topology)
    for nsg in of_type(topology, "azure.networkSecurityGroup"):
        for err in validate_rules(config(nsg).get("rules")):
            findings.append({"code": "nsg-rule-invalid", "severity": "error",
                             "message": f"{nsg['id']}: {err}",
                             "resource_id": nsg["id"]})
    for fw in of_type(topology, "azure.azureFirewall"):
        for err in validate_firewall_rules(config(fw).get("network_rules")):
            findings.append({"code": "firewall-rule-invalid",
                             "severity": "error",
                             "message": f"{fw['id']}: {err}",
                             "resource_id": fw["id"]})
    if findings:
        run.event("validation", "invalid",
                  "; ".join(f["message"] for f in findings), state="invalid")
        return run.finish("invalid-configuration",
                          "topology validation failed: " +
                          "; ".join(f["message"] for f in findings),
                          {"findings": findings})

    version = _requested_version(request, request.get("destination"))
    source = _endpoint(topology, by_id, request.get("source"))
    if source is not None and version == 6 and source.get("kind") != "external":
        versioned = _apply_ip_version(source, 6)
        if versioned is None:
            return run.finish(
                "invalid-configuration",
                f"source {request.get('source')!r} has no IPv6 address "
                "(private_ip_v6 MISSING); dual-stack requires an IPv6 "
                "IP configuration on the NIC")
        source = versioned
    if source is None or not source.get("ip"):
        return run.finish("invalid-configuration",
                          f"source {request.get('source')!r} MISSING or has no IP/NIC in topology")
    if source.get("resource") is not None and \
            config(source["resource"]).get("power_state") == "stopped":
        return run.finish("invalid-configuration",
                          f"source {source['resource_id']} is stopped (power_state=stopped)")

    protocol = {"ping": "icmp", "udp": "udp", "dns": "udp"}.get(kind, "tcp")
    dst_port = request.get("destination_port")
    if dst_port is None and kind in ("udp", "dns"):
        dst_port = 53
    elif dst_port is None and kind in ("tcp", "http"):
        dst_port = 443 if request.get("scheme") == "https" else 80
    run.packet = {"protocol": protocol, "src_ip": source["ip"],
                  "src_asg_ids": list(source.get("asg_ids") or []),
                  "dst_asg_ids": [],
                  "dst_ip": None,
                  "src_port": (request.get("source_port", 50000)
                               if protocol in ("tcp", "udp") else None),
                  "dst_port": (int(dst_port) if dst_port is not None
                               and protocol in ("tcp", "udp") else None)}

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
        if dns.get("via") == "public" and \
                dns.get("public_network_access") == "disabled":
            # DNS and access control are independent (Microsoft Learn
            # private-endpoint DNS, checked 23 Dec 2026): the name
            # resolved publicly, then the service rejects the connection.
            extra = {"dns": dns}
            if kind == "http":
                extra["http_status"] = 403
            return run.finish(
                "denied",
                f"{hostname} resolved to the public IP {dst_ref} (no "
                "privatelink zone linked), but the service has public "
                "network access disabled and rejects the connection "
                "(modelled 403 for HTTP)", extra)
        if parse_ip(dst_ref).version == 6 and version != 6:
            version = 6
            versioned = _apply_ip_version(source, 6)
            if versioned is None:
                return run.finish(
                    "invalid-configuration",
                    f"source {request.get('source')!r} has no IPv6 address "
                    "(private_ip_v6 MISSING) for the AAAA answer "
                    f"{dst_ref}")
            source = versioned
            run.packet["src_ip"] = source["ip"]
    destination = _endpoint(topology, by_id, dst_ref)
    if destination is not None and version == 6 and \
            destination.get("kind") != "external":
        versioned = _apply_ip_version(destination, 6)
        if versioned is None:
            return run.finish(
                "invalid-configuration",
                f"destination {dst_ref!r} has no IPv6 address "
                "(private_ip_v6 MISSING)")
        destination = versioned
    if destination is None or not destination.get("ip"):
        return run.finish("invalid-configuration",
                          f"destination {dst_ref!r} MISSING or has no IP in topology")
    run.packet["dst_ip"] = destination["ip"]
    run.packet["dst_asg_ids"] = list(destination.get("asg_ids") or [])

    if destination.get("kind") in ("application-gateway", "load-balancer"):
        return _simulate_load_balanced(run, source, destination, kind,
                                       dst_port)

    forward = _forward(run, source, destination)
    if forward is not None:
        return forward
    if run.egress_to_external:
        # D1: egress to a public external destination is delivered at the
        # Internet model boundary; there is no modelled return walk (the
        # external host is not an on-premises network behind a tunnel).
        if kind == "http":
            status = int(config(destination.get("resource") or {}).get(
                "http_status", 200))
            return run.finish(
                "delivered",
                f"HTTP {status} from {destination['ip']} (modelled response; "
                "Internet egress, no return walk modelled)",
                {"http_status": status})
        label = {"ping": "ICMP echo reply received (modelled)",
                 "udp": f"UDP datagram delivered to {destination['ip']}:{dst_port} "
                        "(modelled response)"}.get(
            kind, f"TCP connection established to {destination['ip']}:{dst_port} "
                  "(modelled)")
        return run.finish(
            "delivered",
            f"{label}; {source['ip']} -> {destination['ip']} via Internet egress")
    # Return path: routing must also work; NSG return is stateful.
    run.packet = {**run.packet, "src_ip": destination["ip"],
                  "dst_ip": source["ip"],
                  "src_asg_ids": list(destination.get("asg_ids") or []),
                  "dst_asg_ids": list(source.get("asg_ids") or []),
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
    label = {"ping": "ICMP echo reply received",
             "udp": f"UDP datagram delivered to {destination['ip']}:{dst_port} "
                    "(modelled response)"}.get(
        kind, f"TCP connection established to {destination['ip']}:{dst_port}")
    return run.finish("delivered", f"{label}; {source['ip']} -> {destination['ip']} delivered hop by hop")


def _simulate_load_balanced(run, source, destination, kind, dst_port):
    """Frontend -> probe-filtered backend pool (AppGW / Load Balancer).

    Basis: docs/architecture/NETWORK_BEHAVIOR.md (Microsoft Learn,
    checked 23 Dec 2026). Unhealthy backends receive no new requests;
    Application Gateway with no healthy backend returns 502; Load
    Balancer (L4, no HTTP status) sends no new flows, modelled as a
    timeout. Return traffic via the frontend is stateful (model); the
    packet source is preserved through the frontend (SNAT not modelled).
    """
    topology, by_id = run.topology, run.by_id
    lb = destination["resource"]
    cfg = config(lb)
    is_appgw = destination["kind"] == "application-gateway"
    label = "Application Gateway" if is_appgw else "Load Balancer"
    frontend_port = cfg.get("frontend_port") or dst_port
    run.event(
        "frontend", "forward",
        f"request arrives at {label} {lb['id']} frontend "
        f"{destination['ip']}:{frontend_port} (model)",
        from_id=source["resource_id"], to_id=lb["id"],
        evaluated={"frontend_ip": destination["ip"],
                   "frontend_port": frontend_port},
        state="forwarding")
    health = backend_health(topology, lb)
    for entry in health:
        run.event(
            "health-probe", "healthy" if entry["healthy"] else "unhealthy",
            f"backend {entry['resource_id']} ({entry['ip']}): "
            f"{'healthy' if entry['healthy'] else 'unhealthy'} — "
            f"{entry['reason']}; "
            + ("eligible for new requests" if entry["healthy"]
               else "excluded from new requests"),
            from_id=lb["id"], to_id=entry["resource_id"],
            evaluated={"backend": entry}, state="probing")
    chosen = choose_backend(lb, health, run.packet)
    extra = {"backend_health": health,
             "backend_id": chosen["resource_id"] if chosen else None}
    if chosen is None:
        if is_appgw:
            return run.finish(
                "destination-unavailable",
                f"{label} {lb['id']} has no healthy backend; Application "
                "Gateway returns 502 Bad Gateway (Microsoft Learn "
                "troubleshooting 502, checked 23 Dec 2026)",
                {**extra, "http_status": 502})
        return run.finish(
            "timeout",
            f"{label} {lb['id']} has no healthy backend; no new flows "
            "are sent to the pool (modelled silent drop — Load Balancer "
            "is L4 and returns no HTTP status)", extra)
    backend = _endpoint(topology, by_id, chosen["resource_id"]) or {
        "resource_id": chosen["resource_id"], "ip": chosen["ip"],
        "subnet_id": None, "vnet_id": None, "onprem_id": None,
        "nic_id": None, "kind": "external", "resource": None}
    if chosen.get("ip"):
        backend = {**backend, "ip": chosen["ip"]}
    backend_port = cfg.get("backend_port") or dst_port
    run.event(
        "backend-selection", "forward",
        f"{label} {lb['id']} selects healthy backend "
        f"{chosen['resource_id']} ({chosen['ip']}:{backend_port}); "
        f"{sum(1 for h in health if not h['healthy'])} unhealthy "
        "backend(s) excluded (model)",
        from_id=lb["id"], to_id=chosen["resource_id"],
        evaluated={"backend": chosen}, state="forwarding")
    # Forward from the gateway/LB subnet when modelled (AppGW originates
    # the backend connection); otherwise from the backend subnet. The
    # original source IP stays in the packet (SNAT not modelled).
    origin_subnet = destination.get("subnet_id") or backend.get("subnet_id")
    origin = {"resource_id": lb["id"], "ip": run.packet["src_ip"],
              "subnet_id": origin_subnet,
              "vnet_id": destination.get("vnet_id") or backend.get("vnet_id"),
              "onprem_id": None, "nic_id": None, "kind": destination["kind"],
              "resource": lb, "asg_ids": list(source.get("asg_ids") or [])}
    run.packet = {**run.packet, "dst_ip": backend["ip"],
                  "dst_port": int(backend_port) if backend_port else None,
                  "dst_asg_ids": list(backend.get("asg_ids") or [])}
    if origin_subnet:
        forward = _forward(run, origin, backend)
        if forward is not None:
            return forward
    run.event("stateful-return", "allow",
              f"response returns via {label} frontend {destination['ip']} "
              "(stateful, model; no separate return walk)",
              from_id=chosen["resource_id"], to_id=source["resource_id"],
              state="returning")
    if kind == "http":
        status = int(config(backend.get("resource") or {}).get(
            "http_status", 200))
        return run.finish(
            "delivered",
            f"HTTP {status} from backend {chosen['resource_id']} via "
            f"{label} {lb['id']} frontend {destination['ip']} (modelled)",
            {**extra, "http_status": status})
    return run.finish(
        "delivered",
        f"{run.packet['protocol'].upper()} connection established to "
        f"backend {chosen['resource_id']} ({chosen['ip']}:{backend_port}) "
        f"via {label} {lb['id']} frontend {destination['ip']} (modelled)",
        extra)


def _forward(run, source, destination, returning=False):
    """Walk source -> destination. Returns a finish() result or None if arrived."""
    topology, by_id = run.topology, run.by_id
    packet = {"protocol": run.packet["protocol"], "src_ip": run.packet["src_ip"],
              "dst_ip": run.packet["dst_ip"], "src_port": run.packet["src_port"],
              "dst_port": run.packet["dst_port"],
              "src_asg_ids": list(run.packet.get("src_asg_ids") or []),
              "dst_asg_ids": list(run.packet.get("dst_asg_ids") or [])}
    dst_ip = destination["ip"]

    # Outbound NSG at the source (NIC first, then subnet) for Azure sources.
    if source.get("subnet_id") and not returning:
        subnet = by_id.get(source["subnet_id"])
        nic = by_id.get(source.get("nic_id") or "")
        result = evaluate_flow(_nsg_rules(by_id, subnet), _nsg_rules(by_id, nic),
                               "outbound", packet,
                               _nsg_ctx(topology, source.get("vnet_id")))
        run.event("nsg-evaluation", result["decision"], result["explanation"],
                  from_id=source["resource_id"], to_id=source["subnet_id"],
                  evaluated={"scope": "outbound", "trace": result["trace"]},
                  state="forwarding" if result["decision"] == "allow" else "dropped")
        if result["decision"] == "deny":
            return run.finish("denied", "outbound NSG denied: " + result["explanation"])
        if result["decision"] == "indeterminate":
            return run.finish(
                "indeterminate",
                "outbound NSG decision INDETERMINATE: "
                + result["explanation"])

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
            if source.get("kind") == "external" and _is_internet_ip(source["ip"]):
                # D1 inbound: Internet source enters only via a public IP
                # on the destination NIC/VM (modelled NAT to private IP).
                if destination.get("subnet_id") and destination.get("public_ip"):
                    run.event(
                        "hop", "forward",
                        f"packet from Internet source {source['ip']} arrives via "
                        f"public IP {destination['public_ip']} on "
                        f"{destination['resource_id']}, NAT to private IP "
                        f"{dst_ip} in subnet {destination['subnet_id']} (model)",
                        from_id=None, to_id=destination["resource_id"],
                        state="forwarding")
                    current_subnet_id = destination["subnet_id"]
                    current_vnet_id = destination.get("vnet_id")
                    continue
                return run.finish(
                    "no-route",
                    f"Internet source {source['ip']} has no path to {dst_ip}: "
                    "destination has no public IP configured and no tunnel "
                    "serves an Internet source (model)")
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
                # D5: on-prem -> hub gateway -> spoke via gateway transit.
                target_vnet = _vnet_containing(topology, dst_ip)
                transit = None
                if target_vnet is not None:
                    transit = next(
                        (t for t in gateway_transits(topology, target_vnet["id"])
                         if t["hub_vnet_id"] == gw_vnet), None)
                if transit is None:
                    return run.finish("no-route",
                                      f"destination {dst_ip} is not in gateway VNet {gw_vnet} and no gateway-transit peering from {gw_vnet} reaches it (allow_gateway_transit + use_remote_gateways required)")
                run.event(
                    "hop", "forward",
                    f"packet crosses gateway-transit peering "
                    f"{transit['peering']['id']} {gw_vnet} -> "
                    f"{target_vnet['id']} toward {dst_ip} (model)",
                    from_id=gw_vnet, to_id=target_vnet["id"],
                    evaluated={"connection": transit["peering"]["id"]},
                    state="forwarding")
                sn = _subnet_containing(topology, target_vnet["id"], dst_ip)
                if sn is None:
                    return run.finish(
                        "destination-unavailable",
                        f"destination {dst_ip} is inside VNet "
                        f"{target_vnet['id']} address space but in no modelled subnet")
                current_vnet_id = target_vnet["id"]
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
        if hop == "VirtualNetworkServiceEndpoint":
            # Service endpoint: direct to the Azure service over the
            # backbone from this subnet (Learn, checked 28 Dec 2026);
            # the service itself is outside the modelled topology.
            if destination.get("kind") == "external" and _is_internet_ip(dst_ip):
                run.egress_to_external = True
                run.event("hop", "delivered",
                          f"egress via service endpoint "
                          f"{route.get('service')} toward {dst_ip} over "
                          "the Azure backbone (model boundary; service "
                          "prefixes are modelled, not Microsoft's live "
                          "ranges)",
                          from_id=current_subnet_id, state="delivered")
                return None
            return run.finish(
                "no-route",
                f"service endpoint route {route.get('service')} from "
                f"{current_subnet_id} reaches Azure service public "
                f"prefixes only; {dst_ip} is not an external service "
                "address in this topology")
        if hop == "Internet":
            if destination.get("kind") == "external" and _is_internet_ip(dst_ip):
                run.egress_to_external = True
                run.event("hop", "delivered",
                          f"egress to Internet toward {dst_ip} (model boundary)",
                          from_id=current_subnet_id, state="delivered")
                return None
            return run.finish("no-route",
                              f"route from {current_subnet_id} sends private destination "
                              f"{dst_ip} to Internet; no private path exists in this topology")
        if hop == "VirtualAppliance":
            appliance = _endpoint_by_ip(topology, by_id, route.get("next_hop_ip") or "")
            # D6: a next hop in a VNet with no peering to the current VNet
            # is unreachable; the packet cannot teleport to the appliance.
            if appliance is not None and appliance.get("vnet_id") and \
                    appliance["vnet_id"] != current_vnet_id:
                peering = _peering_between(run, current_vnet_id,
                                           appliance["vnet_id"])
                half = peering_half(peering, current_vnet_id) if peering else None
                if peering is None or not (half or {}).get(
                        "allow_virtual_network_access", True):
                    return run.finish(
                        "no-route",
                        f"UDR next hop {route.get('next_hop_ip')} is in VNet "
                        f"{appliance['vnet_id']}, which has no peering with "
                        f"virtual-network access from {current_vnet_id}; "
                        "a VirtualAppliance next hop must be in the same or a "
                        "peered VNet")
            if appliance is None or appliance.get("kind") not in \
                    ("appliance", "firewall") or not appliance.get("subnet_id"):
                return run.finish("destination-unavailable",
                                  f"UDR next hop {route.get('next_hop_ip')} is not a modelled virtual appliance/firewall in this topology")
            acfg = config(appliance["resource"])
            if acfg.get("power_state") == "stopped" or acfg.get("forwarding") is False:
                return run.finish("destination-unavailable",
                                  f"virtual appliance {appliance['resource_id']} is not forwarding (power_state/forwarding config)")
            if appliance.get("kind") == "firewall" and not returning:
                # Azure Firewall network rules: terminating, default deny.
                # Return traffic is stateful and not re-evaluated (model).
                result = evaluate_firewall_rules(
                    config(appliance["resource"]).get("network_rules"),
                    packet,
                    {"virtual_network_prefixes":
                     virtual_network_tag_prefixes(
                         topology, appliance.get("vnet_id")),
                     "service_tag_prefixes":
                     service_tag_prefixes(topology)})
                run.event("firewall-evaluation", result["decision"],
                          result["explanation"],
                          from_id=current_subnet_id,
                          to_id=appliance["resource_id"],
                          evaluated={"scope": "network-rules",
                                     "trace": result["trace"]},
                          state="forwarding" if result["decision"] == "allow"
                          else "dropped")
                if result["decision"] == "deny":
                    return run.finish(
                        "denied",
                        f"Azure Firewall {appliance['resource_id']} denied: "
                        + result["explanation"])
                if result["decision"] == "indeterminate":
                    return run.finish(
                        "indeterminate",
                        f"Azure Firewall {appliance['resource_id']} "
                        "decision INDETERMINATE: " + result["explanation"])
            if not returning and appliance.get("kind") != "firewall":
                # D4: forwarded traffic is NSG-evaluated inbound to the
                # appliance (subnet -> appliance) and outbound from it
                # (appliance -> subnet), with the original 5-tuple.
                # Return traffic is stateful and not re-evaluated (model).
                denied = _evaluate_appliance_nsgs(run, appliance, packet)
                if denied is not None:
                    return denied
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
                # D5: spoke route via hub gateway (gateway transit).
                transit = next(
                    (t for t in gateway_transits(topology, current_vnet_id)
                     if any(parse_ip(dst_ip).version ==
                            parse_network(pfx).version and
                            parse_ip(dst_ip) in parse_network(pfx)
                            for pfx in t["prefixes"])), None)
                if transit is not None:
                    run.event(
                        "hop", "forward",
                        f"packet crosses gateway-transit peering "
                        f"{transit['peering']['id']} {current_vnet_id} -> "
                        f"{transit['hub_vnet_id']} to use the hub gateway "
                        f"toward {dst_ip} (model)",
                        from_id=current_vnet_id, to_id=transit["hub_vnet_id"],
                        evaluated={"connection": transit["peering"]["id"]},
                        state="forwarding")
                    tunnel = transit["vpn"]
            if tunnel is None:
                return run.finish("no-route",
                                  "gateway route selected but no connected VPN tunnel exists for this VNet (directly or via gateway transit)")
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
                    # D3: allow_forwarded_traffic is read from the receiving
                    # VNet's half of the peering, not the sending half.
                    half = peering_half(peering, target_vnet["id"]) or {}
                    forwarded = half.get("allow_forwarded_traffic", False)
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
    if destination.get("kind") in ("private-endpoint", "firewall") \
            and not returning:
        run.event("hop", "forward",
                  f"packet arrives at {destination['kind']} "
                  f"{destination['resource_id']} ({dst_ip}); subnet NSG "
                  "policy for this resource type is not modelled",
                  to_id=destination["resource_id"], state="forwarding")
    elif destination.get("subnet_id") and not returning:
        subnet = by_id.get(destination["subnet_id"])
        nic = by_id.get(destination.get("nic_id") or "")
        result = evaluate_flow(_nsg_rules(by_id, subnet), _nsg_rules(by_id, nic),
                               "inbound", packet,
                               _nsg_ctx(topology, destination.get("vnet_id")))
        run.event("nsg-evaluation", result["decision"], result["explanation"],
                  from_id=destination["subnet_id"],
                  to_id=destination["resource_id"],
                  evaluated={"scope": "inbound", "trace": result["trace"]},
                  state="forwarding" if result["decision"] == "allow" else "dropped")
        if result["decision"] == "deny":
            return run.finish("denied", "inbound NSG denied: " + result["explanation"])
        if result["decision"] == "indeterminate":
            return run.finish(
                "indeterminate",
                "inbound NSG decision INDETERMINATE: "
                + result["explanation"])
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
    if packet["protocol"] in ("tcp", "udp"):
        listening = config(res).get("listening_ports") if res else None
        if listening is not None and packet["dst_port"] not in [int(p) for p in listening]:
            return run.finish("destination-unavailable",
                              f"{packet['protocol'].upper()} {packet['dst_port']} refused: destination {destination['resource_id']} "
                              f"listens on {listening} only (model)")
    run.event("hop", "delivered",
              f"packet arrived at {destination['resource_id']} ({dst_ip})",
              to_id=destination["resource_id"], state="delivered")
    return None


def _evaluate_appliance_nsgs(run, appliance, packet):
    """D4: inbound + outbound NSG evaluation at a forwarding appliance.

    Returns a finish() result on deny, else None. The packet keeps its
    original source/destination, as Azure NSGs on the appliance subnet see
    the forwarded flow.
    """
    topology, by_id = run.topology, run.by_id
    subnet = by_id.get(appliance["subnet_id"])
    ctx = _nsg_ctx(topology, appliance.get("vnet_id"))
    for direction in ("inbound", "outbound"):
        result = evaluate_flow(_nsg_rules(by_id, subnet),
                               _nsg_rules(by_id, appliance["resource"]),
                               direction, packet, ctx)
        run.event("nsg-evaluation", result["decision"],
                  f"appliance {appliance['resource_id']} {direction}: "
                  + result["explanation"],
                  from_id=appliance["subnet_id"],
                  to_id=appliance["resource_id"],
                  evaluated={"scope": f"appliance-{direction}",
                             "trace": result["trace"]},
                  state="forwarding" if result["decision"] == "allow" else "dropped")
        if result["decision"] == "deny":
            return run.finish(
                "denied",
                f"{direction} NSG at virtual appliance "
                f"{appliance['resource_id']} denied forwarded traffic: "
                + result["explanation"])
        if result["decision"] == "indeterminate":
            return run.finish(
                "indeterminate",
                f"{direction} NSG at virtual appliance "
                f"{appliance['resource_id']} decision INDETERMINATE for "
                "forwarded traffic: " + result["explanation"])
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
        if not vpn_connected(conn):
            continue
        if _vpn_azure_vnet(run, conn) == vnet_id:
            return conn
    return None


def _vpn_azure_vnet(run, conn):
    return vpn_azure_vnet_id(run.by_id, conn)


def _tunnel_for_onprem(run, source, destination):
    for conn in run.topology.get("connections", []):
        if conn.get("type") != "azure.vpnConnection":
            continue
        if not vpn_connected(conn):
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
