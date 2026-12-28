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
from .service_tags import (indeterminate_note, is_service_tag,
                           service_tag_error, tag_match_state)

PROTOCOLS = ("tcp", "udp", "icmp", "any", "*")


def normalize_protocols(value):
    """Rule protocols in canonical form (Phase 1, 28 Dec 2026).

    Azure Firewall network rules name protocols TCP/UDP/ICMP/Any; the
    ARM form is an array (``protocols: ["Any"]``). Accept the singular
    ``protocol`` string, the plural ``protocols`` array, comma lists,
    any case; "Any" and "*" both normalise to "*". Returns a list.
    """
    if value is None:
        return ["*"]
    values = value if isinstance(value, (list, tuple)) else [value]
    out = []
    for item in values:
        for part in str(item).split(","):
            proto = part.strip().lower()
            out.append("*" if proto == "any" else proto)
    return out or [""]


def _rule_protocols(rule):
    if rule.get("protocols") is not None:
        return normalize_protocols(rule.get("protocols"))
    return normalize_protocols(rule.get("protocol", "any"))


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
        if any(proto not in ("tcp", "udp", "icmp", "*")
               for proto in _rule_protocols(rule)):
            findings.append(
                f"firewall rule {name}: protocol must be one of "
                "tcp, udp, icmp, Any (or an ARM protocols array)")
        for field in ("source", "destination"):
            for value in _rule_addresses(rule, field):
                if value == "*":
                    continue
                if is_service_tag(value):
                    err = service_tag_error(value)
                    if err:
                        findings.append(
                            f"firewall rule {name}: {field} {err}")
                    continue
                try:
                    parse_network(value) if "/" in value else parse_ip(value)
                except ValueError:
                    findings.append(
                        f"firewall rule {name}: {field} "
                        f"{service_tag_error(value)}")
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


def _address_match_state(spec, ip, context):
    """True | False | None (INDETERMINATE unmodelled service tag)."""
    addr = parse_ip(ip)
    if spec == "*":
        return True
    if is_service_tag(spec):
        return tag_match_state(spec, addr, context)
    try:
        if "/" in spec:
            net = parse_network(spec)
            return addr.version == net.version and addr in net
        return addr == parse_ip(spec)
    except ValueError:
        return False  # invalid entry; validate_firewall_rules reports it


def _field_match_state(specs, ip, context):
    """(state, [indeterminate tags]) over a rule address list."""
    tags = []
    for spec in specs:
        state = _address_match_state(spec, ip, context)
        if state is True:
            return True, []
        if state is None:
            tags.append(spec)
    return (None, tags) if tags else (False, [])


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
    Decision is allow | deny | indeterminate: an earlier rule naming an
    unmodelled service tag (service_tags.py) that could match first
    with a different action makes the outcome INDETERMINATE, never a
    silent default deny on invented prefixes.
    """
    context = context or {}
    ordered = sorted(
        (r for r in (rules or []) if isinstance(r, dict)),
        key=lambda r: r.get("priority", 65000))
    trace = []
    indeterminate = []
    flow = (f"{packet.get('protocol')} {packet['src_ip']} -> "
            f"{packet['dst_ip']}:{packet.get('dst_port')}")
    for rule in ordered:
        protos = _rule_protocols(rule)
        src_state, src_tags = _field_match_state(
            _rule_addresses(rule, "source"), packet["src_ip"], context)
        dst_state, dst_tags = _field_match_state(
            _rule_addresses(rule, "destination"), packet["dst_ip"], context)
        checks = {
            "protocol": "*" in protos or
                        str(packet.get("protocol", "")).lower() in protos,
            "source": src_state,
            "destination": dst_state,
            "destination_port": _port_matches(
                _rule_ports(rule), packet.get("dst_port")),
        }
        action = str(rule.get("action", "")).capitalize()
        if any(state is False for state in checks.values()):
            state = False
        elif any(state is None for state in checks.values()):
            state = None
        else:
            state = True
        trace.append({"rule": rule.get("name"), "priority": rule.get("priority"),
                      "action": action,
                      "matched": state is True,
                      "indeterminate": state is None,
                      "failed": [k for k, ok in checks.items() if ok is False]})
        if state is None:
            indeterminate.append({
                "name": rule.get("name"), "priority": rule.get("priority"),
                "access": action,
                "service_tags": sorted(set(src_tags + dst_tags))})
            continue
        if state is True:
            decision = action.lower()
            conflicting = [entry for entry in indeterminate
                           if entry["access"] != action]
            if conflicting:
                first = conflicting[0]
                all_tags = [tag for entry in conflicting
                            for tag in entry["service_tags"]]
                return {
                    "decision": "indeterminate", "rule": None,
                    "trace": trace, "indeterminate_rules": indeterminate,
                    "explanation": (
                        f"Azure Firewall decision INDETERMINATE for {flow}: "
                        f"rule {first['name']} (priority "
                        f"{first['priority']}, {first['access']}) may match "
                        f"before rule {rule.get('name')} (priority "
                        f"{rule.get('priority')}, {action}), but "
                        f"{indeterminate_note(all_tags)}")}
            return {
                "decision": decision, "rule": rule, "trace": trace,
                "indeterminate_rules": indeterminate,
                "explanation": (
                    f"Azure Firewall network rule {rule.get('name')} "
                    f"(priority {rule.get('priority')}) " 
                    f"{'denies' if decision == 'deny' else 'allows'} "
                    f"{flow}; rules are terminating, processing stops on "
                    "this match")}
    trace.append({"rule": None, "priority": None, "action": "Deny",
                  "matched": True, "indeterminate": False,
                  "failed": [], "default": True})
    conflicting = [entry for entry in indeterminate
                   if entry["access"] != "Deny"]
    if conflicting:
        first = conflicting[0]
        all_tags = [tag for entry in conflicting
                    for tag in entry["service_tags"]]
        return {
            "decision": "indeterminate", "rule": None, "trace": trace,
            "indeterminate_rules": indeterminate,
            "explanation": (
                f"Azure Firewall decision INDETERMINATE for {flow}: rule "
                f"{first['name']} (priority {first['priority']}, "
                f"{first['access']}) may match before the default deny, "
                f"but {indeterminate_note(all_tags)}")}
    return {
        "decision": "deny", "rule": None, "trace": trace,
        "indeterminate_rules": indeterminate,
        "explanation": (
            f"no Azure Firewall network rule matched {flow}; "
            "Azure Firewall denies all traffic by default until a rule "
            "allows it")}
