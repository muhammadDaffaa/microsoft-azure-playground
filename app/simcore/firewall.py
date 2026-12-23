"""Azure Firewall network-rule evaluation (after-MVP slice, simcore-0.5.0).

Behaviour basis: Microsoft Learn "Azure Firewall rule processing logic"
(checked 23 Dec 2026) https://learn.microsoft.com/azure/firewall/rule-processing
— by default Azure Firewall denies all traffic until rules allow it; rules
are terminating (processing stops on a match); network rules are processed
before application rules. Modelled here: network rules only, one flat rule
list ordered by priority (100-65000, lower first), match on protocol,
source/destination addresses (IP, CIDR, *, or a service tag whose prefixes
are modelled in the topology/context), and destination ports. Default deny
when nothing matches.

Not modelled (MISSING, labelled in docs/architecture/NETWORK_BEHAVIOR.md):
DNAT rules, application/FQDN rules, rule collection groups / Firewall
Policy inheritance, threat-intelligence filtering, IDPS/TLS inspection,
SNAT behaviour, and the built-in infrastructure rule collection.
"""
from __future__ import annotations

from .ipam import parse_ip, parse_network

PROTOCOLS = ("tcp", "udp", "icmp", "any", "*")
# Tags whose meaning the model can resolve without invented prefixes:
# VirtualNetwork/Internet from context, others only via modelled prefixes.
_CONTEXT_TAGS = ("VirtualNetwork", "Internet", "AzureLoadBalancer")
AZURE_LOAD_BALANCER_IP = "168.63.129.16"


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _rule_addresses(rule, field):
    """source_addresses/destination_addresses, singular forms accepted."""
    values = _as_list(rule.get(f"{field}_addresses"))
    if not values:
        values = _as_list(rule.get(field))
    return [str(v) for v in values] or ["*"]


def _rule_ports(rule):
    values = _as_list(rule.get("destination_ports"))
    if not values:
        values = _as_list(rule.get("destination_port"))
    return [str(v) for v in values] or ["*"]


def validate_firewall_rules(rules):
    """Findings for a network-rule list; empty = valid. Never raises."""
    findings = []
    for rule in rules or []:
        if not isinstance(rule, dict):
            findings.append(f"firewall rule {rule!r} is not an object")
            continue
        name = rule.get("name") or "<unnamed>"
        priority = rule.get("priority")
        if not isinstance(priority, int) or not 100 <= priority <= 65000:
            findings.append(
                f"firewall rule {name}: priority {priority!r} outside "
                "100-65000")
        if str(rule.get("action", "")).capitalize() not in ("Allow", "Deny"):
            findings.append(
                f"firewall rule {name}: action must be Allow|Deny")
        if str(rule.get("protocol", "any")).lower() not in PROTOCOLS:
            findings.append(
                f"firewall rule {name}: protocol must be one of {PROTOCOLS}")
        for field in ("source", "destination"):
            for value in _rule_addresses(rule, field):
                if value == "*" or value in _CONTEXT_TAGS or \
                        value[0].isalpha():
                    continue  # service tag; prefixes resolved at evaluation
                try:
                    parse_network(value) if "/" in value else parse_ip(value)
                except ValueError as e:
                    findings.append(
                        f"firewall rule {name}: {field} {value!r} invalid ({e})")
        for value in _rule_ports(rule):
            if value == "*":
                continue
            try:
                for part in value.split(","):
                    part = part.strip()
                    if "-" in part:
                        lo, hi = (int(x) for x in part.split("-", 1))
                        if not 0 <= lo <= hi <= 65535:
                            raise ValueError
                    elif not 0 <= int(part) <= 65535:
                        raise ValueError
            except ValueError:
                findings.append(
                    f"firewall rule {name}: destination port {value!r} "
                    "is not a port, range, list, or *")
    return findings


def _address_matches(spec, ip, context):
    addr = parse_ip(ip)
    if spec == "*":
        return True
    if spec == "AzureLoadBalancer":
        return str(addr) == AZURE_LOAD_BALANCER_IP
    tag_prefixes = (context.get("service_tag_prefixes") or {})
    if spec == "VirtualNetwork":
        prefixes = context.get("virtual_network_prefixes") or []
    elif spec == "Internet":
        prefixes = context.get("virtual_network_prefixes") or []
        return not _in_prefixes(addr, prefixes) and \
            str(addr) != AZURE_LOAD_BALANCER_IP
    elif spec[0].isalpha():
        # Service tag (e.g. AzureCloud): only modelled prefixes match.
        # No modelled prefixes = no match, never an invented Azure range.
        prefixes = tag_prefixes.get(spec) or []
    elif "/" in spec:
        net = parse_network(spec)
        return addr.version == net.version and addr in net
    else:
        return addr == parse_ip(spec)
    return _in_prefixes(addr, prefixes)


def _in_prefixes(addr, prefixes):
    for prefix in prefixes:
        try:
            net = parse_network(prefix)
        except ValueError:
            continue
        if addr.version == net.version and addr in net:
            return True
    return False


def _port_matches(specs, port):
    for spec in specs:
        if spec == "*":
            return True
        if port is None:  # ICMP has no ports; only * matches (model)
            continue
        for part in spec.split(","):
            part = part.strip()
            if "-" in part:
                lo, hi = (int(x) for x in part.split("-", 1))
                if lo <= port <= hi:
                    return True
            elif int(part) == port:
                return True
    return False


def evaluate_firewall_rules(rules, packet, context=None):
    """Terminating first-match network-rule evaluation with a full trace.

    Returns {decision, rule, trace, explanation}. No match = default deny,
    per Microsoft Learn rule-processing logic (checked 23 Dec 2026).
    """
    context = context or {}
    ordered = sorted(
        (r for r in (rules or []) if isinstance(r, dict)),
        key=lambda r: r.get("priority", 65000))
    trace = []
    for rule in ordered:
        proto = str(rule.get("protocol", "any")).lower()
        checks = {
            "protocol": proto in ("any", "*") or
                        proto == str(packet.get("protocol", "")).lower(),
            "source": any(_address_matches(s, packet["src_ip"], context)
                          for s in _rule_addresses(rule, "source")),
            "destination": any(
                _address_matches(s, packet["dst_ip"], context)
                for s in _rule_addresses(rule, "destination")),
            "destination_port": _port_matches(
                _rule_ports(rule), packet.get("dst_port")),
        }
        matched = all(checks.values())
        trace.append({"rule": rule.get("name"), "priority": rule.get("priority"),
                      "action": str(rule.get("action", "")).capitalize(),
                      "matched": matched,
                      "failed": [k for k, ok in checks.items() if not ok]})
        if matched:
            decision = str(rule["action"]).capitalize().lower()
            return {
                "decision": decision, "rule": rule, "trace": trace,
                "explanation": (
                    f"Azure Firewall network rule {rule.get('name')} "
                    f"(priority {rule.get('priority')}) {decision}s "
                    f"{packet.get('protocol')} {packet['src_ip']} -> "
                    f"{packet['dst_ip']}:{packet.get('dst_port')}; rules are "
                    "terminating, processing stops on this match")}
    trace.append({"rule": None, "priority": None, "action": "Deny",
                  "matched": True, "failed": [], "default": True})
    return {
        "decision": "deny", "rule": None, "trace": trace,
        "explanation": (
            f"no Azure Firewall network rule matched {packet.get('protocol')} "
            f"{packet['src_ip']} -> {packet['dst_ip']}:{packet.get('dst_port')}; "
            "Azure Firewall denies all traffic by default until a rule "
            "allows it")}
