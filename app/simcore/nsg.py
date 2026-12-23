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
"""
from __future__ import annotations

from .ipam import parse_ip, parse_network

AZURE_LOAD_BALANCER_IP = "168.63.129.16"
PROTOCOLS = ("tcp", "udp", "icmp", "*")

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
        if str(r.get("protocol", "*")).lower() not in PROTOCOLS:
            findings.append(f"rule {name}: protocol must be one of {PROTOCOLS}")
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
    if value in ("*", "VirtualNetwork", "Internet", "AzureLoadBalancer"):
        return None
    try:
        parse_network(value) if "/" in str(value) else parse_ip(value)
        return None
    except ValueError as e:
        return f"{value!r} invalid ({e}); expected IP, CIDR, *, or service tag"


def _port_error(value):
    if value in ("*", None):
        return None
    try:
        for part in str(value).split(","):
            part = part.strip()
            if "-" in part:
                lo, hi = (int(x) for x in part.split("-", 1))
                if not (0 <= lo <= hi <= 65535):
                    return f"{value!r} range outside 0-65535"
            elif not 0 <= int(part) <= 65535:
                return f"{value!r} outside 0-65535"
        return None
    except ValueError:
        return f"{value!r} is not a port, range, list, or *"


def _endpoint_matches(spec, ip, context, asg_ids=None, packet_asg_ids=None):
    if asg_ids:
        # ASG endpoint: matches only member NICs, never by address.
        return bool(set(asg_ids) & set(packet_asg_ids or []))
    ip = parse_ip(ip)
    if spec == "*":
        return True
    if spec == "AzureLoadBalancer":
        return str(ip) == AZURE_LOAD_BALANCER_IP
    vnet_nets = [parse_network(p) for p in context.get("virtual_network_prefixes", [])]
    in_vnet = any(ip.version == n.version and ip in n for n in vnet_nets)
    if spec == "VirtualNetwork":
        return in_vnet
    if spec == "Internet":
        return not in_vnet and str(ip) != AZURE_LOAD_BALANCER_IP
    if "/" in str(spec):
        net = parse_network(spec)
        return ip.version == net.version and ip in net
    return ip == parse_ip(spec)


def _port_matches(spec, port):
    if spec in ("*", None):
        return True
    if port is None:  # e.g. ICMP has no ports; only * matches (model)
        return False
    for part in str(spec).split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = (int(x) for x in part.split("-", 1))
            if lo <= port <= hi:
                return True
        elif int(part) == port:
            return True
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
        proto = str(rule.get("protocol", "*")).lower()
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
