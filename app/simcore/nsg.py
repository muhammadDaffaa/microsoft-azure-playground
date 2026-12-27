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
field when ANY element matches. A service tag (VirtualNetwork, Internet,
AzureLoadBalancer) must be the only element of its field — multiple
service tags in one field are invalid. "*" anywhere in a list matches
everything in that field. Protocol "Any" normalises to "*". Single
values keep working unchanged (backward compatible).
"""
from __future__ import annotations

from .ipam import parse_ip, parse_network

AZURE_LOAD_BALANCER_IP = "168.63.129.16"
PROTOCOLS = ("tcp", "udp", "icmp", "*")
SERVICE_TAGS = ("VirtualNetwork", "Internet", "AzureLoadBalancer")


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
    tags = [part for part in parts if part in SERVICE_TAGS]
    if len(tags) > 1:
        return (f"{value!r} names multiple service tags {tags}; an "
                "augmented rule field can carry only one service tag")
    if tags and len(parts) > 1:
        return (f"{value!r} mixes service tag {tags[0]} with other "
                "entries; a service tag must be the only entry in its field")
    for part in parts:
        if part == "*" or part in SERVICE_TAGS:
            continue
        try:
            parse_network(part) if "/" in part else parse_ip(part)
        except ValueError as e:
            return (f"{part!r} invalid ({e}); expected comma-separated "
                    "IPs, CIDRs, *, or one service tag")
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


def _endpoint_matches(spec, ip, context, asg_ids=None, packet_asg_ids=None):
    if asg_ids:
        # ASG endpoint: matches only member NICs, never by address.
        return bool(set(asg_ids) & set(packet_asg_ids or []))
    ip = parse_ip(ip)
    parts = split_list(spec)
    if "*" in parts:
        return True
    vnet_nets = None
    for part in parts:
        if part == "AzureLoadBalancer":
            if str(ip) == AZURE_LOAD_BALANCER_IP:
                return True
            continue
        if part in ("VirtualNetwork", "Internet"):
            if vnet_nets is None:
                vnet_nets = [parse_network(p) for p in
                             context.get("virtual_network_prefixes", [])]
            in_vnet = any(ip.version == n.version and ip in n
                          for n in vnet_nets)
            if part == "VirtualNetwork" and in_vnet:
                return True
            if part == "Internet" and not in_vnet and \
                    str(ip) != AZURE_LOAD_BALANCER_IP:
                return True
            continue
        try:
            if "/" in part:
                net = parse_network(part)
                if ip.version == net.version and ip in net:
                    return True
            elif ip == parse_ip(part):
                return True
        except ValueError:
            continue  # invalid entry never matches; validate_rules reports it
    return False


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


def evaluate_nsg(rules, direction, packet, context=None):
    """First-match evaluation of one NSG (custom rules + Azure defaults)."""
    context = context or {}
    direction = direction.lower()
    ordered = sorted(
        [r for r in (rules or []) if str(r.get("direction", "")).lower() == direction]
        + [r for r in DEFAULT_RULES if r["direction"] == direction],
        key=lambda r: r["priority"])
    for rule in ordered:
        proto = normalize_protocol(rule.get("protocol", "*"))
        if proto != "*" and proto != str(packet.get("protocol", "")).lower():
            continue
        if not _endpoint_matches(rule.get("source", "*"), packet["src_ip"],
                                 context, rule.get("source_asg_ids"),
                                 packet.get("src_asg_ids")):
            continue
        if not _endpoint_matches(rule.get("destination", "*"),
                                 packet["dst_ip"], context,
                                 rule.get("destination_asg_ids"),
                                 packet.get("dst_asg_ids")):
            continue
        if not _port_matches(rule.get("source_port", "*"), packet.get("src_port")):
            continue
        if not _port_matches(rule.get("destination_port", "*"), packet.get("dst_port")):
            continue
        access = str(rule["access"]).capitalize()
        asg_note = ""
        if rule.get("source_asg_ids") or rule.get("destination_asg_ids"):
            asg_note = (" via ASG membership (source ASGs "
                        f"{rule.get('source_asg_ids') or []}, destination "
                        f"ASGs {rule.get('destination_asg_ids') or []})")
        return {"decision": access.lower(), "rule": rule,
                "explanation": (
                    f"{direction} rule {rule['name']} (priority {rule['priority']}"
                    f"{', Azure default' if rule.get('default') else ''}) "
                    f"{access.lower()}s {packet.get('protocol')} "
                    f"{packet['src_ip']}:{packet.get('src_port')} -> "
                    f"{packet['dst_ip']}:{packet.get('dst_port')}"
                    f"{asg_note}; first match wins")}
    # Unreachable while defaults exist; kept explicit rather than assumed.
    return {"decision": "deny", "rule": None,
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
    for scope, rules in order:
        if rules is None:
            trace.append({"scope": scope, "decision": "allow", "rule": None,
                          "explanation": f"no {scope}-level NSG associated; "
                                         "traffic passes this scope"})
            continue
        result = evaluate_nsg(rules, direction, packet, context)
        trace.append({"scope": scope, **result})
        if result["decision"] == "deny":
            later = [s for s, _ in order[len(trace):]]
            return {"decision": "deny", "stateful_return": False, "trace": trace,
                    "explanation": result["explanation"] +
                    (f"; {later[0]}-level NSG not evaluated" if later else "")}
    return {"decision": "allow", "stateful_return": False, "trace": trace,
            "explanation": "allowed at every associated NSG scope "
                           f"({' -> '.join(s for s, _ in order)})"}
