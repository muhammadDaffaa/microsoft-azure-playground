"""NSG policy evaluation.

Behaviour basis: docs/architecture/NETWORK_BEHAVIOR.md (Microsoft Learn NSG
filtering/troubleshooting docs, checked 23 Dec 2026): five-tuple match,
custom priority 100-4096 unique per direction, first match wins, default
rules, inbound subnet->NIC / outbound NIC->subnet, both must allow,
stateful return traffic. Service tags modelled: VirtualNetwork, Internet,
AzureLoadBalancer (168.63.129.16). Application security groups (ASGs,
Microsoft Learn "Implement application security groups", checked
23 Dec 2026): a rule may name source_asg_ids / destination_asg_ids
instead of an address; it then matches only packets whose source /
destination NIC is a member of one of those ASGs (packet fields
src_asg_ids / dst_asg_ids, filled by traffic from NIC config asg_ids).
The caller passes
context["virtual_network_prefixes"] scoped to the VNet where the NSG is
evaluated (own + peered + connected on-premises; D2) — the tag set is
per-VNet, never global. Internet = outside that set (and not the
AzureLoadBalancer address), so connected on-premises is not Internet.

Augmented rules (Microsoft Learn "Create network security group rules",
checked 27 Dec 2026): source/destination combine multiple IPs/ranges and
source/destination ports combine multiple ports/ranges, comma-separated
in the stored string (a list value is also accepted); a packet matches a
field when ANY element matches. A service tag must be the only element
of its field — multiple service tags in one field are invalid. "*"
anywhere in a list matches everything in that field. Protocol "Any"
normalises to "*". Single values keep working unchanged (backward
compatible).

Service tags (M3 registry, app/simcore/service_tags.py; Microsoft Learn
"Azure service tags overview", checked 27 Dec 2026): VirtualNetwork,
Internet and AzureLoadBalancer match exactly as above. AzureCloud,
Storage, Sql, AzureKeyVault, AzureMonitor, AzureTrafficManager,
ApiManagement, AzureResourceManager and AzureActiveDirectory (the
Microsoft Entra ID tag), incl. regional forms such as Storage.WestUS
where Learn allows regional scope, match only prefixes modelled in
topology config service_tag_prefixes (passed via
context["service_tag_prefixes"]). With nothing modelled, a rule whose
other fields match is INDETERMINATE: evaluation reports decision
"indeterminate" whenever such a rule could be the first match and its
access differs from the first definitive match — never a silent
allow/deny on invented prefixes. Unknown tag names are validation
findings naming the known registry.
"""
from __future__ import annotations

from .ipam import parse_ip, parse_network
from .service_tags import (AZURE_LOAD_BALANCER_IP, SERVICE_TAGS,
                           indeterminate_note, is_service_tag,
                           service_tag_error, tag_match_state)

__all__ = ["AZURE_LOAD_BALANCER_IP", "PROTOCOLS", "SERVICE_TAGS",
           "DEFAULT_RULES", "normalize_protocol", "split_list",
           "validate_rules", "evaluate_nsg", "evaluate_flow"]

PROTOCOLS = ("tcp", "udp", "icmp", "*")


def normalize_protocol(value):
    """Rule protocol in canonical form: "Any" (any case) means "*"."""
    proto = str(value if value is not None else "*").strip().lower()
    return "*" if proto == "any" else proto


def split_list(value):
    """Comma-list field -> stripped elements (empty elements kept so
    validation can flag them). Accepts a string, a number, or a list of
    those (ARM plural arrays); None means the "*" default."""
    if value is None:
        return ["*"]
    if isinstance(value, (list, tuple)):
        parts = []
        for item in value:
            parts.extend(split_list(item))
        return parts or [""]
    return [part.strip() for part in str(value).split(",")]


DEFAULT_RULES = [
    {"name": "AllowVnetInBound", "priority": 65000, "direction": "inbound",
     "protocol": "*", "source": "VirtualNetwork", "destination": "VirtualNetwork",
     "source_port": "*", "destination_port": "*", "access": "Allow", "default": True},
    {"name": "AllowAzureLoadBalancerInBound", "priority": 65001, "direction": "inbound",
     "protocol": "*", "source": "AzureLoadBalancer", "destination": "*",
     "source_port": "*", "destination_port": "*", "access": "Allow", "default": True},
    {"name": "DenyAllInBound", "priority": 65500, "direction": "inbound",
     "protocol": "*", "source": "*", "destination": "*",
     "source_port": "*", "destination_port": "*", "access": "Deny", "default": True},
    {"name": "AllowVnetOutBound", "priority": 65000, "direction": "outbound",
     "protocol": "*", "source": "VirtualNetwork", "destination": "VirtualNetwork",
     "source_port": "*", "destination_port": "*", "access": "Allow", "default": True},
    {"name": "AllowInternetOutBound", "priority": 65001, "direction": "outbound",
     "protocol": "*", "source": "*", "destination": "Internet",
     "source_port": "*", "destination_port": "*", "access": "Allow", "default": True},
    {"name": "DenyAllOutBound", "priority": 65500, "direction": "outbound",
     "protocol": "*", "source": "*", "destination": "*",
     "source_port": "*", "destination_port": "*", "access": "Deny", "default": True},
]


def validate_rules(rules):
    """Findings for a rule list; empty = valid. Never raises on user data."""
    findings, seen = [], set()
    for r in rules or []:
        name = r.get("name") or "<unnamed>"
        direction = str(r.get("direction", "")).lower()
        if direction not in ("inbound", "outbound"):
            findings.append(f"rule {name}: direction must be inbound|outbound")
            continue
        priority = r.get("priority")
        if not isinstance(priority, int) or not 100 <= priority <= 4096:
            findings.append(
                f"rule {name}: priority {priority!r} outside 100-4096 "
                "(65000+ is reserved for Azure default rules)")
        elif (direction, priority) in seen:
            findings.append(
                f"rule {name}: duplicate {direction} priority {priority} "
                "(priority must be unique per direction)")
        seen.add((direction, priority))
        if normalize_protocol(r.get("protocol", "*")) not in PROTOCOLS:
            findings.append(
                f"rule {name}: protocol must be one of {PROTOCOLS} or Any")
        if str(r.get("access", "")).capitalize() not in ("Allow", "Deny"):
            findings.append(f"rule {name}: access must be Allow|Deny")
        for field in ("source", "destination"):
            asg_ids = r.get(f"{field}_asg_ids")
            if asg_ids:
                if not isinstance(asg_ids, list) or not all(
                        isinstance(a, str) and a for a in asg_ids):
                    findings.append(
                        f"rule {name}: {field}_asg_ids must be a list of "
                        "ASG resource ids")
                continue  # ASG endpoint replaces the address endpoint
            err = _endpoint_error(r.get(field, "*"))
            if err:
                findings.append(f"rule {name}: {field} {err}")
        for field in ("source_port", "destination_port"):
            err = _port_error(r.get(field, "*"))
            if err:
                findings.append(f"rule {name}: {field} {err}")
    return findings


def _endpoint_error(value):
    parts = split_list(value)
    if any(not part for part in parts):
        return (f"{value!r} has an empty entry; expected comma-separated "
                "IPs, CIDRs, *, or one service tag")
    tags = [part for part in parts if is_service_tag(part)]
    if len(tags) > 1:
        return (f"{value!r} names multiple service tags {tags}; an "
                "augmented rule field can carry only one service tag")
    if tags and len(parts) > 1:
        return (f"{value!r} mixes service tag {tags[0]} with other "
                "entries; a service tag must be the only entry in its field")
    for part in parts:
        if part == "*":
            continue
        if is_service_tag(part):
            err = service_tag_error(part)  # regional suffix not allowed?
            if err:
                return err
            continue
        try:
            parse_network(part) if "/" in part else parse_ip(part)
        except ValueError:
            # Not an address: it was meant as a service tag. Name the
            # known registry instead of a generic invalid-address error.
            return service_tag_error(part)
    return None


def _port_error(value):
    parts = split_list(value)
    for part in parts:
        if part == "*":
            continue
        if not part:
            return (f"{value!r} has an empty entry; expected "
                    "comma-separated ports, ranges, or *")
        try:
            if "-" in part:
                lo_s, hi_s = part.split("-", 1)
                lo, hi = int(lo_s), int(hi_s)
                if not (0 <= lo <= hi <= 65535):
                    return f"{part!r} range outside 0-65535 or reversed"
            elif not 0 <= int(part) <= 65535:
                return f"{part!r} outside 0-65535"
        except ValueError:
            return (f"{part!r} is not a port, range, or *; expected "
                    "comma-separated ports, ranges, or *")
    return None


def _endpoint_match_state(spec, ip, context, asg_ids=None,
                          packet_asg_ids=None):
    """(True|False|None, [indeterminate tags]) for one endpoint field.

    None = INDETERMINATE: the field names a service tag with no
    modelled prefixes, so the model cannot decide the match.
    """
    if asg_ids:
        # ASG endpoint: matches only member NICs, never by address.
        return bool(set(asg_ids) & set(packet_asg_ids or [])), []
    addr = parse_ip(ip)
    parts = split_list(spec)
    if "*" in parts:
        return True, []
    indeterminate = []
    for part in parts:
        if is_service_tag(part):
            state = tag_match_state(part, addr, context)
            if state is True:
                return True, []
            if state is None:
                indeterminate.append(part)
            continue
        try:
            if "/" in part:
                net = parse_network(part)
                if addr.version == net.version and addr in net:
                    return True, []
            elif addr == parse_ip(part):
                return True, []
        except ValueError:
            continue  # invalid entry never matches; validate_rules reports it
    return (None, indeterminate) if indeterminate else (False, [])


def _port_matches(spec, port):
    parts = split_list(spec)
    if "*" in parts:
        return True
    if port is None:  # e.g. ICMP has no ports; only * matches (model)
        return False
    for part in parts:
        try:
            if "-" in part:
                lo_s, hi_s = part.split("-", 1)
                if int(lo_s) <= port <= int(hi_s):
                    return True
            elif int(part) == port:
                return True
        except ValueError:
            continue  # invalid entry never matches; validate_rules reports it
    return False


def _rule_match_state(rule, packet, context):
    """(True|False|None, [indeterminate tags]) for one rule vs a packet.

    A definitively failing field makes the rule a non-match even when
    another field names an unmodelled service tag.
    """
    proto = normalize_protocol(rule.get("protocol", "*"))
    if proto != "*" and proto != str(packet.get("protocol", "")).lower():
        return False, []
    states, tags = [], []
    for spec, ip, asg_key, packet_key in (
            (rule.get("source", "*"), packet["src_ip"],
             "source_asg_ids", "src_asg_ids"),
            (rule.get("destination", "*"), packet["dst_ip"],
             "destination_asg_ids", "dst_asg_ids")):
        state, found = _endpoint_match_state(
            spec, ip, context, rule.get(asg_key), packet.get(packet_key))
        states.append(state)
        tags.extend(found)
    states.append(_port_matches(rule.get("source_port", "*"),
                                packet.get("src_port")))
    states.append(_port_matches(rule.get("destination_port", "*"),
                                packet.get("dst_port")))
    if any(state is False for state in states):
        return False, []
    if any(state is None for state in states):
        return None, tags
    return True, []


def evaluate_nsg(rules, direction, packet, context=None):
    """First-match evaluation of one NSG (custom rules + Azure defaults).

    Decision is allow | deny | indeterminate. Indeterminate means an
    earlier rule naming an unmodelled service tag could be the first
    match and its access differs from the first definitive match, so
    the model cannot honestly decide (see service_tags.py).
    """
    context = context or {}
    direction = direction.lower()
    ordered = sorted(
        [r for r in (rules or []) if str(r.get("direction", "")).lower() == direction]
        + [r for r in DEFAULT_RULES if r["direction"] == direction],
        key=lambda r: r["priority"])
    indeterminate = []  # earlier rules that might match, in order
    for rule in ordered:
        state, tags = _rule_match_state(rule, packet, context)
        if state is False:
            continue
        access = str(rule["access"]).capitalize()
        if state is None:
            indeterminate.append({
                "name": rule.get("name"), "priority": rule.get("priority"),
                "access": access, "service_tags": sorted(set(tags))})
            continue
        conflicting = [entry for entry in indeterminate
                       if entry["access"] != access]
        asg_note = ""
        if rule.get("source_asg_ids") or rule.get("destination_asg_ids"):
            asg_note = (" via ASG membership (source ASGs "
                        f"{rule.get('source_asg_ids') or []}, destination "
                        f"ASGs {rule.get('destination_asg_ids') or []})")
        flow = (f"{packet.get('protocol')} {packet['src_ip']}:"
                f"{packet.get('src_port')} -> {packet['dst_ip']}:"
                f"{packet.get('dst_port')}")
        if conflicting:
            first = conflicting[0]
            all_tags = [tag for entry in conflicting
                        for tag in entry["service_tags"]]
            return {
                "decision": "indeterminate", "rule": None,
                "indeterminate_rules": indeterminate,
                "explanation": (
                    f"{direction} decision INDETERMINATE for {flow}: rule "
                    f"{first['name']} (priority {first['priority']}, "
                    f"{first['access']}) may match before rule "
                    f"{rule['name']} (priority {rule['priority']}, "
                    f"{access}), but {indeterminate_note(all_tags)}")}
        note = ""
        if indeterminate:
            names = ", ".join(
                f"{entry['name']} (priority {entry['priority']})"
                for entry in indeterminate)
            all_tags = [tag for entry in indeterminate
                        for tag in entry["service_tags"]]
            note = (f"; earlier rule(s) {names} are indeterminate "
                    f"({indeterminate_note(all_tags)}) but have the same "
                    f"{access} access, so the decision stands either way")
        return {"decision": access.lower(), "rule": rule,
                "indeterminate_rules": indeterminate,
                "explanation": (
                    f"{direction} rule {rule['name']} (priority {rule['priority']}"
                    f"{', Azure default' if rule.get('default') else ''}) "
                    f"{'denies' if access == 'Deny' else 'allows'} {flow}{asg_note}; first match wins"
                    f"{note}")}
    # Unreachable while defaults exist; kept explicit rather than assumed.
    return {"decision": "deny", "rule": None,
            "indeterminate_rules": indeterminate,
            "explanation": f"no {direction} rule matched (defaults MISSING?)"}


def evaluate_flow(subnet_rules, nic_rules, direction, packet, context=None,
                  established=False):
    """Combined subnet+NIC evaluation in Azure order; both must allow.

    subnet_rules/nic_rules: rule list or None when no NSG is associated.
    established=True models stateful return traffic of an allowed flow.
    """
    if established:
        return {"decision": "allow", "stateful_return": True, "trace": [],
                "explanation": "return traffic of an established flow; NSGs are "
                               "stateful, no separate rule required (model)"}
    direction = direction.lower()
    order = ([("subnet", subnet_rules), ("nic", nic_rules)] if direction == "inbound"
             else [("nic", nic_rules), ("subnet", subnet_rules)])
    trace = []
    indeterminate = None  # first scope that could not decide
    for scope, rules in order:
        if rules is None:
            trace.append({"scope": scope, "decision": "allow", "rule": None,
                          "indeterminate_rules": [],
                          "explanation": f"no {scope}-level NSG associated; "
                                         "traffic passes this scope"})
            continue
        result = evaluate_nsg(rules, direction, packet, context)
        trace.append({"scope": scope, **result})
        if result["decision"] == "deny":
            # A definitive deny decides the flow even when an earlier
            # scope was indeterminate (deny either way).
            later = [s for s, _ in order[len(trace):]]
            return {"decision": "deny", "stateful_return": False, "trace": trace,
                    "explanation": result["explanation"] +
                    (f"; {later[0]}-level NSG not evaluated" if later else "")}
        if result["decision"] == "indeterminate" and indeterminate is None:
            indeterminate = (scope, result)
    if indeterminate is not None:
        scope, result = indeterminate
        return {"decision": "indeterminate", "stateful_return": False,
                "trace": trace,
                "explanation": f"{scope}-level NSG: {result['explanation']}"}
    return {"decision": "allow", "stateful_return": False, "trace": trace,
            "explanation": "allowed at every associated NSG scope "
                           f"({' -> '.join(s for s, _ in order)})"}
