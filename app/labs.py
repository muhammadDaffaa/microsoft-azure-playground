"""MVP labs (Milestone 3): seven networking labs over simcore.

Each lab is data (objective/tasks/hints/initial topology/request/checks)
plus a validator that re-runs a fresh simcore simulation over the
submitted topology. No networking rules live here: routing, NSG, peering,
VPN and overlap behaviour all come from app.simcore; this module only
inspects the simulation result, topology findings and effective routes.

Public detail never exposes the intentional mistake, expected answers or
a solution topology. The NSG-blocking identification checks compare the
learner's answers against the denying rule in the fresh simulation trace,
so the expected values are not stored (or leaked) here either.
"""
from __future__ import annotations

import copy

from .simcore import (ENGINE_VERSION, effective_routes, select_route,
                      simulate_request, snapshot_hash, validate_topology)

MAX_RESOURCES = 200
MAX_CONNECTIONS = 400


def _res(rid, rtype, parent_id=None, name=None, **config):
    resource = {"id": rid, "type": rtype, "parent_id": parent_id,
                "config": config}
    if name:
        resource["name"] = name
    return resource


def _conn(cid, ctype, frm, to, **config):
    return {"id": cid, "type": ctype, "from": frm, "to": to, "config": config}


def _vm_pair(vnet, space, sn_a, prefix_a, ip_a, sn_b, prefix_b, ip_b):
    """One VNet, two subnets, a VM+NIC in each (ids vm-a/vm-b, nic-a/nic-b)."""
    return [
        _res(vnet, "azure.virtualNetwork", name=vnet, address_spaces=[space]),
        _res(sn_a, "azure.subnet", vnet, name=sn_a, prefix=prefix_a),
        _res(sn_b, "azure.subnet", vnet, name=sn_b, prefix=prefix_b),
        _res("nic-a", "azure.networkInterface", sn_a, name="nic-a",
             private_ip=ip_a),
        _res("nic-b", "azure.networkInterface", sn_b, name="nic-b",
             private_ip=ip_b),
        _res("vm-a", "azure.virtualMachine", sn_a, name="vm-a", nic_id="nic-a"),
        _res("vm-b", "azure.virtualMachine", sn_b, name="vm-b", nic_id="nic-b"),
    ]


def _basic_topology():
    return {"resources": _vm_pair("vnet-a", "10.0.0.0/16",
                                  "sn-web", "10.0.1.0/24", "10.0.1.4",
                                  "sn-app", "10.0.2.0/24", "10.0.2.4"),
            "connections": []}


def _deny_rule(name, priority):
    return {"name": name, "priority": priority, "direction": "inbound",
            "protocol": "icmp", "source": "10.0.1.0/24", "destination": "*",
            "source_port": "*", "destination_port": "*", "access": "Deny"}


def _nsg_topology(rule):
    topology = _basic_topology()
    topology["resources"].append(
        _res("nsg-app", "azure.networkSecurityGroup", name="nsg-app",
             rules=[rule]))
    for resource in topology["resources"]:
        if resource["id"] == "sn-app":
            resource["config"]["nsg_id"] = "nsg-app"
    return topology


def _route_table_topology():
    topology = _basic_topology()
    topology["resources"] += [
        _res("sn-fw", "azure.subnet", "vnet-a", name="sn-fw",
             prefix="10.0.3.0/24"),
        _res("nva-1", "azure.virtualAppliance", "sn-fw", name="nva-1",
             private_ip="10.0.3.4", forwarding=True),
        # Route table exists but carries no UDR and is not associated yet.
        _res("rt-1", "azure.routeTable", name="rt-1", routes=[]),
    ]
    return topology


def _cidr_overlap_topology():
    resources = [
        _res("vnet-a", "azure.virtualNetwork", name="vnet-a",
             address_spaces=["10.0.0.0/16"]),
        _res("sn-web", "azure.subnet", "vnet-a", name="sn-web",
             prefix="10.0.1.0/24"),
        _res("nic-a", "azure.networkInterface", "sn-web", name="nic-a",
             private_ip="10.0.1.4"),
        _res("vm-a", "azure.virtualMachine", "sn-web", name="vm-a",
             nic_id="nic-a"),
        # vnet-b space sits inside vnet-a: peering must be rejected.
        _res("vnet-b", "azure.virtualNetwork", name="vnet-b",
             address_spaces=["10.0.128.0/17"]),
        _res("sn-b", "azure.subnet", "vnet-b", name="sn-b",
             prefix="10.0.129.0/24"),
        _res("nic-b", "azure.networkInterface", "sn-b", name="nic-b",
             private_ip="10.0.129.4"),
        _res("vm-b", "azure.virtualMachine", "sn-b", name="vm-b",
             nic_id="nic-b"),
    ]
    return {"resources": resources,
            "connections": [_conn("peer-ab", "azure.virtualNetworkPeering",
                                  "vnet-a", "vnet-b")]}


def _hub_spoke_topology():
    def spoke(vnet, space, subnet, prefix, nic, ip, vm):
        return [
            _res(vnet, "azure.virtualNetwork", name=vnet,
                 address_spaces=[space]),
            _res(subnet, "azure.subnet", vnet, name=subnet, prefix=prefix),
            _res(nic, "azure.networkInterface", subnet, name=nic,
                 private_ip=ip),
            _res(vm, "azure.virtualMachine", subnet, name=vm, nic_id=nic),
        ]
    resources = [
        _res("vnet-hub", "azure.virtualNetwork", name="vnet-hub",
             address_spaces=["10.0.0.0/16"]),
        _res("sn-hub", "azure.subnet", "vnet-hub", name="sn-hub",
             prefix="10.0.1.0/24"),
        _res("nva-hub", "azure.virtualAppliance", "sn-hub", name="nva-hub",
             private_ip="10.0.1.10", forwarding=True),
    ]
    resources += spoke("vnet-a", "10.1.0.0/16", "sn-a", "10.1.1.0/24",
                       "nic-a", "10.1.1.4", "vm-a")
    resources += spoke("vnet-b", "10.2.0.0/16", "sn-b", "10.2.1.0/24",
                       "nic-b", "10.2.1.4", "vm-b")
    # Forwarded traffic is allowed on both peerings; what is missing is
    # routing: peering alone is non-transitive between the spokes.
    connections = [
        _conn("peer-ha", "azure.virtualNetworkPeering", "vnet-hub", "vnet-a",
              allow_forwarded_traffic=True),
        _conn("peer-hb", "azure.virtualNetworkPeering", "vnet-hub", "vnet-b",
              allow_forwarded_traffic=True),
    ]
    return {"resources": resources, "connections": connections}


def _hybrid_vpn_topology():
    topology = _basic_topology()
    topology["resources"] += [
        _res("sn-gateway", "azure.subnet", "vnet-a", name="sn-gateway",
             prefix="10.0.255.0/24"),
        _res("gw-1", "azure.vpnGateway", "vnet-a", name="gw-1"),
        # Tunnel is connected, but the local network gateway advertises
        # no on-premises prefix, so no gateway route is propagated.
        _res("lng-1", "azure.localNetworkGateway", name="lng-1",
             gateway_ip="203.0.113.1", address_prefixes=[]),
        _res("onprem", "hybrid.onPremisesNetwork", name="onprem",
             address_prefixes=["192.168.10.0/24"]),
        _res("host-1", "hybrid.host", "onprem", name="host-1",
             private_ip="192.168.10.5", listening_ports=[22]),
    ]
    topology["connections"] = [
        _conn("vpn-1", "azure.vpnConnection", "gw-1", "lng-1",
              state="connected")]
    return topology


def _check(cid, label, points):
    return {"id": cid, "label": label, "points": points}


_PING_AB = {"kind": "ping", "source": "vm-a", "destination": "vm-b"}

LABS = [
    {
        "id": "basic-vnet",
        "title": "Basic VNet connectivity",
        "objective": "Two VMs in two subnets of one VNet can ping each "
                     "other; trace the journey hop by hop.",
        "tasks": [
            "Inspect the VNet address space and both subnet prefixes.",
            "Run the ping from vm-a to vm-b and follow the route-selection "
            "and NSG events.",
            "Validate the unchanged topology to complete the lab.",
        ],
        "hints": [
            "Inside one VNet the system route (VirtualNetwork) carries "
            "traffic between subnets; no peering or UDR is needed.",
            "With no custom NSG rules, the Azure default rules allow "
            "VirtualNetwork traffic inbound and outbound.",
            "Return traffic is stateful: it needs routing back, not a "
            "separate NSG rule.",
        ],
        "initial_topology": _basic_topology(),
        "request": dict(_PING_AB),
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 25),
            _check("ping-delivered", "Ping vm-a -> vm-b is delivered", 50),
            _check("route-and-return",
                   "Route selection uses the VNet system route and the "
                   "stateful return path is walked", 25),
        ],
        "intentional_mistake": None,
    },
    {
        "id": "nsg-blocking",
        "title": "NSG blocking",
        "objective": "The ping is denied by an NSG rule. Identify the "
                     "blocking rule by name, priority and scope.",
        "tasks": [
            "Run the ping from vm-a to vm-b and read the NSG evaluation "
            "events in the simulation.",
            "Submit answers naming the blocking rule: rule_name, "
            "priority and scope (subnet or nic).",
            "Do not fix the rule in this lab; identification is the goal.",
        ],
        "hints": [
            "Inbound NSG evaluation order is subnet first, then NIC; the "
            "first deny stops evaluation of later scopes.",
            "Rules are evaluated by priority, lowest number first; the "
            "first matching rule wins.",
            "The simulation trace names the rule that matched and the "
            "scope it was evaluated at.",
        ],
        "initial_topology": _nsg_topology(_deny_rule("DenyPingFromWeb", 200)),
        "request": dict(_PING_AB),
        "answer_fields": [
            {"id": "rule_name", "label": "Blocking rule name"},
            {"id": "priority", "label": "Blocking rule priority"},
            {"id": "scope", "label": "Scope where it blocked (subnet or nic)"},
        ],
        "checks": [
            _check("traffic-denied",
                   "Fresh simulation is denied by an NSG rule", 40),
            _check("rule-name", "Identifies the blocking rule name", 20),
            _check("rule-priority", "Identifies the blocking rule priority", 20),
            _check("rule-scope", "Identifies the scope that blocked", 20),
        ],
        "intentional_mistake": "inbound deny rule on the destination subnet",
    },
    {
        "id": "nsg-troubleshooting",
        "title": "NSG troubleshooting",
        "objective": "The ping is denied by an NSG rule. Fix the NSG so "
                     "the ping is delivered, then re-run.",
        "tasks": [
            "Run the ping and find which NSG evaluation denies it.",
            "Change the NSG rules so vm-a can ping vm-b (remove, narrow "
            "or outrank the blocking rule).",
            "Validate the fixed topology; the ping must be delivered.",
        ],
        "hints": [
            "Compare the before/after snapshots: only the NSG change "
            "should flip the outcome from denied to delivered.",
            "An allow rule only helps if its priority number is lower "
            "(evaluated earlier) than the deny it must beat.",
            "Check both scopes: inbound is subnet first, then NIC.",
        ],
        "initial_topology": _nsg_topology(_deny_rule("DenyPingFromWeb", 200)),
        "request": dict(_PING_AB),
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 20),
            _check("ping-delivered", "Ping vm-a -> vm-b is delivered", 60),
            _check("inbound-allowed",
                   "Inbound NSG evaluation allows the ping", 20),
        ],
        "intentional_mistake": "inbound deny rule on the destination subnet",
    },
    {
        "id": "route-table-udr",
        "title": "Route table / UDR via appliance",
        "objective": "Force traffic from the web subnet to the app subnet "
                     "through the virtual appliance with a user-defined "
                     "route, and explain the route selection.",
        "tasks": [
            "Inspect the effective routes of sn-web for vm-b's address.",
            "Add a UDR for the app subnet prefix with next hop "
            "VirtualAppliance at the appliance address, and associate "
            "the route table with sn-web.",
            "Validate: the ping must be delivered via the appliance and "
            "the effective route must be the UDR.",
        ],
        "hints": [
            "Longest-prefix match wins: a UDR for the app subnet prefix "
            "beats the VNet system route for that destination.",
            "A route table only affects subnets it is associated with.",
            "The appliance must exist in the topology at the next-hop "
            "address and be forwarding.",
        ],
        "initial_topology": _route_table_topology(),
        "request": dict(_PING_AB),
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 20),
            _check("ping-delivered", "Ping vm-a -> vm-b is delivered", 30),
            _check("via-appliance",
                   "Packet is forwarded via the virtual appliance nva-1", 25),
            _check("effective-route-udr",
                   "Effective route from sn-web to vm-b is the UDR via "
                   "the appliance", 25),
        ],
        "intentional_mistake": "appliance present, UDR missing and route "
                               "table unassociated",
    },
    {
        "id": "cidr-overlap",
        "title": "CIDR overlap",
        "objective": "The peering between vnet-a and vnet-b is rejected "
                     "because their address spaces overlap. Renumber so "
                     "the peering is valid and the ping is delivered.",
        "tasks": [
            "Validate the initial topology and read the overlap finding.",
            "Renumber one VNet (address space, subnet and NIC address "
            "together) so the peered spaces no longer overlap.",
            "Keep the peering and validate until the ping is delivered.",
        ],
        "hints": [
            "Peering and VPN require non-overlapping address spaces on "
            "both sides; Azure rejects the connection otherwise.",
            "When you renumber a VNet, its subnet prefix and the NIC "
            "private IP must move with it.",
            "Deleting the peering hides the overlap but does not connect "
            "the VNets.",
        ],
        "initial_topology": _cidr_overlap_topology(),
        "request": dict(_PING_AB),
        "checks": [
            _check("no-overlap", "No address-space overlap findings", 35),
            _check("topology-valid", "Topology has no validation findings", 25),
            _check("peering-present",
                   "Peering between vnet-a and vnet-b is present", 15),
            _check("ping-delivered", "Ping vm-a -> vm-b is delivered", 25),
        ],
        "intentional_mistake": "vnet-b address space inside vnet-a, peered",
    },
    {
        "id": "hub-spoke",
        "title": "Hub-and-spoke",
        "objective": "Spoke-to-spoke ping fails because VNet peering is "
                     "non-transitive. Route both spokes through the hub "
                     "appliance with UDRs.",
        "tasks": [
            "Run the ping from vm-a (spoke A) to vm-b (spoke B) and read "
            "why there is no route.",
            "Add a UDR in each spoke subnet for the other spoke's space, "
            "next hop VirtualAppliance at the hub appliance address, "
            "and associate each route table with its spoke subnet.",
            "Validate: delivered via the hub appliance, both ways.",
        ],
        "hints": [
            "Peering gives each spoke routes to the hub only; it never "
            "transits spoke-to-spoke traffic by itself.",
            "Both directions need a UDR: the return path is routed too, "
            "even though NSG return traffic is stateful.",
            "Forwarded traffic must be allowed on the peerings for the "
            "hub appliance path to be accepted into a spoke.",
        ],
        "initial_topology": _hub_spoke_topology(),
        "request": dict(_PING_AB),
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 15),
            _check("ping-delivered", "Ping vm-a -> vm-b is delivered", 35),
            _check("via-hub-appliance",
                   "Packet is forwarded via the hub appliance nva-hub", 20),
            _check("spoke-a-udr",
                   "Effective route from sn-a to vm-b is a UDR via the "
                   "hub appliance", 15),
            _check("spoke-b-udr",
                   "Effective route from sn-b to vm-a is a UDR via the "
                   "hub appliance", 15),
        ],
        "intentional_mistake": "peerings only, no spoke UDRs (non-transitive)",
    },
    {
        "id": "hybrid-vpn",
        "title": "Hybrid VPN",
        "objective": "The VPN tunnel is connected but the on-premises "
                     "host is unreachable. Restore gateway route "
                     "propagation so the ping crosses the tunnel.",
        "tasks": [
            "Inspect the effective routes of sn-web for the on-premises "
            "host address.",
            "Make the local network gateway advertise the on-premises "
            "prefix so a gateway route is propagated.",
            "Validate: the ping must be delivered to host-1 through the "
            "tunnel.",
        ],
        "hints": [
            "A connected tunnel alone creates no route: the local "
            "network gateway's address prefixes become gateway routes "
            "in the VNet.",
            "Without a gateway route, private destinations fall back to "
            "the system None route and are dropped.",
            "The tunnel event in the simulation shows the packet "
            "entering the VPN connection.",
        ],
        "initial_topology": _hybrid_vpn_topology(),
        "request": {"kind": "ping", "source": "vm-a", "destination": "host-1"},
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 15),
            _check("ping-delivered", "Ping vm-a -> host-1 is delivered", 40),
            _check("tunnel-event", "Packet crosses the VPN tunnel", 20),
            _check("gateway-route",
                   "Effective route from sn-web to host-1 is a gateway "
                   "route", 25),
        ],
        "intentional_mistake": "local network gateway prefix missing",
    },
]

_LABS_BY_ID = {lab["id"]: lab for lab in LABS}


def _max_score(lab):
    return sum(check["points"] for check in lab["checks"])


def list_labs():
    """Summaries only: no topology, hints or checks detail."""
    return [{"id": lab["id"], "title": lab["title"],
             "objective": lab["objective"], "max_score": _max_score(lab),
             "task_count": len(lab["tasks"]),
             "check_count": len(lab["checks"])} for lab in LABS]


def get_lab(lab_id):
    lab = _LABS_BY_ID.get(lab_id)
    return copy.deepcopy(lab) if lab else None


def public_lab(lab):
    """Learner-facing detail. Deliberately excludes intentional_mistake
    and any expected answer / solution."""
    detail = {"id": lab["id"], "title": lab["title"],
              "objective": lab["objective"], "tasks": list(lab["tasks"]),
              "hints": list(lab["hints"]),
              "initial_topology": copy.deepcopy(lab["initial_topology"]),
              "request": dict(lab["request"]),
              "checks": copy.deepcopy(lab["checks"]),
              "max_score": _max_score(lab)}
    if lab.get("answer_fields"):
        detail["answer_fields"] = copy.deepcopy(lab["answer_fields"])
    return detail


# --- Validator -------------------------------------------------------------

def _finding(code, message, resource_id=None):
    return {"code": code, "severity": "error", "message": message,
            "resource_id": resource_id}


def _structural_findings(topology):
    """Shape guard so malformed submissions grade as invalid-configuration
    instead of crashing the validator/simcore."""
    if not isinstance(topology, dict):
        return [_finding("topology-invalid", "topology must be an object")]
    findings = []
    resources = topology.get("resources")
    connections = topology.get("connections") or []
    if not isinstance(resources, list):
        findings.append(_finding("topology-invalid",
                                 "topology.resources must be a list"))
        resources = []
    if len(resources) > MAX_RESOURCES:
        findings.append(_finding(
            "topology-invalid",
            f"topology.resources has {len(resources)} entries "
            f"(max {MAX_RESOURCES})"))
    if not isinstance(connections, list):
        findings.append(_finding("topology-invalid",
                                 "topology.connections must be a list"))
        connections = []
    if len(connections) > MAX_CONNECTIONS:
        findings.append(_finding(
            "topology-invalid",
            f"topology.connections has {len(connections)} entries "
            f"(max {MAX_CONNECTIONS})"))
    for resource in resources:
        if not isinstance(resource, dict) \
                or not isinstance(resource.get("id"), str) \
                or not resource["id"] \
                or not isinstance(resource.get("type"), str):
            findings.append(_finding(
                "resource-invalid",
                "every resource needs a string id and type"))
            continue
        if resource.get("config") is not None \
                and not isinstance(resource["config"], dict):
            findings.append(_finding(
                "resource-invalid",
                f"{resource['id']}: config must be an object",
                resource["id"]))
        parent = resource.get("parent_id")
        if parent is not None and not isinstance(parent, str):
            findings.append(_finding(
                "resource-invalid",
                f"{resource['id']}: parent_id must be a string or null",
                resource["id"]))
    for conn in connections:
        if not isinstance(conn, dict) \
                or not isinstance(conn.get("type"), str) \
                or not isinstance(conn.get("from"), str) \
                or not isinstance(conn.get("to"), str):
            findings.append(_finding(
                "connection-invalid",
                "every connection needs a type and string from/to"))
        elif conn.get("config") is not None \
                and not isinstance(conn["config"], dict):
            findings.append(_finding(
                "connection-invalid",
                f"{conn.get('id')}: config must be an object",
                conn.get("id")))
    return findings


def _invalid_simulation(topology, request, findings):
    explanation = "topology validation failed: " + "; ".join(
        f["message"] for f in findings)
    events = [
        {"seq": 1, "t_logical": 1, "kind": "validation",
         "from_resource": None, "to_resource": None, "packet": None,
         "evaluated": {"findings": findings}, "decision": "invalid",
         "explanation": explanation, "resulting_state": "invalid"},
        {"seq": 2, "t_logical": 2, "kind": "outcome",
         "from_resource": None, "to_resource": None, "packet": None,
         "evaluated": None, "decision": "invalid-configuration",
         "explanation": explanation,
         "resulting_state": "invalid-configuration"},
    ]
    return {"outcome": "invalid-configuration", "explanation": explanation,
            "events": events, "engine_version": ENGINE_VERSION,
            "snapshot_hash": snapshot_hash(topology, request),
            "request": copy.deepcopy(request), "findings": findings}


def _by_id(topology):
    if not isinstance(topology, dict):
        return {}
    return {r["id"]: r for r in topology.get("resources") or []
            if isinstance(r, dict) and isinstance(r.get("id"), str)}


def _config(resource):
    return (resource or {}).get("config") or {}


def _ip_of(by_id, resource_id, fallback):
    return _config(by_id.get(resource_id)).get("private_ip") or fallback


def _events(simulation, kind=None):
    events = simulation.get("events") or []
    return [e for e in events if kind is None or e.get("kind") == kind]


def _selected_route(topology, subnet_id, destination_ip):
    """(route, error) from simcore effective routes + LPM selection."""
    try:
        selection = select_route(effective_routes(topology, subnet_id),
                                 destination_ip)
    except Exception as exc:  # invalid route table / missing subnet
        return None, f"{type(exc).__name__}: {exc}"
    return selection.get("route"), selection.get("explanation")


def _udr_via_appliance(ctx, subnet_id, destination_ip, appliance_id,
                       fallback_appliance_ip):
    route, note = _selected_route(ctx["topology"], subnet_id, destination_ip)
    appliance_ip = _ip_of(ctx["by_id"], appliance_id, fallback_appliance_ip)
    if route is None:
        return False, f"no effective route from {subnet_id} to " \
                      f"{destination_ip}: {note}"
    passed = route.get("source") == "udr" \
        and route.get("next_hop_type") == "VirtualAppliance" \
        and route.get("next_hop_ip") == appliance_ip
    detail = (f"selected route {route.get('prefix')} via "
              f"{route.get('next_hop_type')} {route.get('next_hop_ip')} "
              f"({route.get('source')}) from {subnet_id} to "
              f"{destination_ip}")
    if not passed:
        detail += f"; expected a UDR via VirtualAppliance {appliance_ip}"
    return passed, detail


def _denying_trace(simulation):
    """(scope, rule) of the first NSG deny in the simulation, or None."""
    for event in _events(simulation, "nsg-evaluation"):
        trace = (event.get("evaluated") or {}).get("trace") or []
        for entry in trace:
            if entry.get("decision") == "deny" and entry.get("rule"):
                return entry.get("scope"), entry["rule"]
    return None


def _normalize_text(value):
    return " ".join(str(value or "").strip().lower()
                    .replace("_", " ").replace("-", " ").split())


def _check_topology_valid(ctx):
    if ctx["findings"]:
        return False, "; ".join(f["message"] for f in ctx["findings"])
    return True, "no validation findings"


def _check_delivered(ctx, label):
    outcome = ctx["simulation"].get("outcome")
    if outcome == "delivered":
        return True, ctx["simulation"].get("explanation", label)
    return False, f"outcome is {outcome}: " \
                  f"{ctx['simulation'].get('explanation', '')}"


def _lab_checks(lab_id, ctx):
    """{check_id: (passed, detail)} for one lab over a fresh simulation."""
    simulation = ctx["simulation"]
    if lab_id == "basic-vnet":
        route_ok = any(
            ((e.get("evaluated") or {}).get("route") or {})
            .get("next_hop_type") == "VirtualNetwork"
            for e in _events(simulation, "route-selection"))
        return_ok = bool(_events(simulation, "stateful-return"))
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "route-and-return": (
                route_ok and return_ok,
                "system VirtualNetwork route selected and stateful "
                "return walked" if route_ok and return_ok else
                f"VirtualNetwork route selected: {route_ok}; "
                f"stateful return walked: {return_ok}"),
        }
    if lab_id == "nsg-blocking":
        denying = _denying_trace(simulation)
        answers = ctx["answers"] if isinstance(ctx["answers"], dict) else {}
        denied = simulation.get("outcome") == "denied" and denying is not None
        # Details never echo the expected values; a wrong answer only
        # learns that it does not match the fresh simulation trace.
        name_answer = answers.get("rule_name", answers.get("name"))
        priority_answer = answers.get("priority")
        try:
            priority_answer = int(priority_answer)
        except (TypeError, ValueError):
            priority_answer = None
        scope_answer = _normalize_text(answers.get("scope"))
        if denying is None:
            identification = (False, "no denying NSG rule in the fresh "
                                     "simulation to identify")
            return {"traffic-denied": (False, "outcome is "
                                       f"{simulation.get('outcome')}, "
                                       "not an NSG deny"),
                    "rule-name": identification,
                    "rule-priority": identification,
                    "rule-scope": identification}
        scope, rule = denying
        scope_aliases = {scope, f"{scope} level"}
        if scope == "subnet":
            scope_aliases.add("sn app")
        if scope == "nic":
            scope_aliases.add("nic b")
        return {
            "traffic-denied": (denied,
                               "fresh simulation is denied by an NSG rule"
                               if denied else
                               f"outcome is {simulation.get('outcome')}"),
            "rule-name": (
                _normalize_text(name_answer) == _normalize_text(rule["name"]),
                "rule name matches the denying rule in the simulation"
                if _normalize_text(name_answer)
                == _normalize_text(rule["name"]) else
                "rule name does not match the denying rule in the "
                "simulation"),
            "rule-priority": (
                priority_answer == rule["priority"],
                "priority matches the denying rule in the simulation"
                if priority_answer == rule["priority"] else
                "priority does not match the denying rule in the "
                "simulation"),
            "rule-scope": (
                scope_answer in scope_aliases,
                "scope matches where the simulation was denied"
                if scope_answer in scope_aliases else
                "scope does not match where the simulation was denied "
                "(answer subnet or nic)"),
        }
    if lab_id == "nsg-troubleshooting":
        inbound_allow = any(
            (e.get("evaluated") or {}).get("scope") == "inbound"
            and e.get("decision") == "allow"
            for e in _events(simulation, "nsg-evaluation"))
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "inbound-allowed": (
                inbound_allow,
                "inbound NSG evaluation allows the ping" if inbound_allow
                else "no inbound NSG allow evaluation in the simulation"),
        }
    if lab_id == "route-table-udr":
        via = any(e.get("to_resource") == "nva-1"
                  for e in _events(simulation, "hop"))
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "via-appliance": (
                via, "packet forwarded via appliance nva-1" if via else
                "packet did not pass through appliance nva-1"),
            "effective-route-udr": _udr_via_appliance(
                ctx, "sn-web", _ip_of(ctx["by_id"], "nic-b", "10.0.2.4"),
                "nva-1", "10.0.3.4"),
        }
    if lab_id == "cidr-overlap":
        overlaps = [f for f in ctx["findings"] if "overlap" in f["code"]]
        peering = any(
            c.get("type") == "azure.virtualNetworkPeering"
            and {c.get("from"), c.get("to")} == {"vnet-a", "vnet-b"}
            for c in (ctx["topology"].get("connections") or [])
            if isinstance(c, dict)) if isinstance(ctx["topology"], dict) \
            else False
        return {
            "no-overlap": (
                not overlaps,
                "no overlap findings" if not overlaps else
                "; ".join(f["message"] for f in overlaps)),
            "topology-valid": _check_topology_valid(ctx),
            "peering-present": (
                peering, "peering vnet-a <-> vnet-b present" if peering
                else "no peering between vnet-a and vnet-b"),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
        }
    if lab_id == "hub-spoke":
        via = any(e.get("to_resource") == "nva-hub"
                  for e in _events(simulation, "hop"))
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "via-hub-appliance": (
                via, "packet forwarded via hub appliance nva-hub" if via
                else "packet did not pass through hub appliance nva-hub"),
            "spoke-a-udr": _udr_via_appliance(
                ctx, "sn-a", _ip_of(ctx["by_id"], "nic-b", "10.2.1.4"),
                "nva-hub", "10.0.1.10"),
            "spoke-b-udr": _udr_via_appliance(
                ctx, "sn-b", _ip_of(ctx["by_id"], "nic-a", "10.1.1.4"),
                "nva-hub", "10.0.1.10"),
        }
    if lab_id == "hybrid-vpn":
        tunnel = bool(_events(simulation, "tunnel"))
        host_ip = _ip_of(ctx["by_id"], "host-1", "192.168.10.5")
        route, note = _selected_route(ctx["topology"], "sn-web", host_ip)
        gateway_ok = bool(route) \
            and route.get("source") in ("gateway", "bgp") \
            and route.get("next_hop_type") == "VirtualNetworkGateway"
        if route is None:
            gateway_detail = f"no effective route from sn-web to " \
                             f"{host_ip}: {note}"
        else:
            gateway_detail = (
                f"selected route {route.get('prefix')} via "
                f"{route.get('next_hop_type')} ({route.get('source')}) "
                f"from sn-web to {host_ip}")
            if not gateway_ok:
                gateway_detail += "; expected a gateway/BGP route via " \
                                  "VirtualNetworkGateway"
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "tunnel-event": (
                tunnel, "packet crossed the VPN tunnel" if tunnel else
                "no tunnel event in the simulation"),
            "gateway-route": (gateway_ok, gateway_detail),
        }
    raise KeyError(lab_id)


def validate_lab(lab_id, topology, answers=None):
    """Grade a submitted topology (+ answers) with a fresh simulation.

    Invalid topologies grade as failed checks with an
    invalid-configuration simulation (findings included) instead of
    raising. Raises KeyError only for an unknown lab id.
    """
    lab = _LABS_BY_ID.get(lab_id)
    if lab is None:
        raise KeyError(lab_id)
    request = dict(lab["request"])
    structural = _structural_findings(topology)
    if structural:
        findings = structural
        simulation = _invalid_simulation(topology, request, findings)
    else:
        try:
            simulation = simulate_request(copy.deepcopy(topology), request)
        except Exception as exc:  # e.g. invalid UDR table reached routing
            findings = [_finding(
                "simulation-invalid",
                f"simulation rejected the topology: "
                f"{type(exc).__name__}: {exc}")]
            simulation = _invalid_simulation(topology, request, findings)
        else:
            findings = simulation.get("findings")
            if findings is None:
                try:
                    findings = validate_topology(topology)
                except Exception as exc:
                    findings = [_finding(
                        "topology-invalid",
                        f"{type(exc).__name__}: {exc}")]
    ctx = {"topology": topology, "answers": answers,
           "simulation": simulation, "findings": findings,
           "by_id": _by_id(topology)}
    results = _lab_checks(lab_id, ctx)
    checks = []
    for check in lab["checks"]:
        passed, detail = results[check["id"]]
        checks.append({"id": check["id"], "label": check["label"],
                       "passed": bool(passed), "detail": detail,
                       "points": check["points"]})
    score = sum(c["points"] for c in checks if c["passed"])
    max_score = _max_score(lab)
    passed_all = all(c["passed"] for c in checks)
    failed = [c["id"] for c in checks if not c["passed"]]
    completion_report = {
        "lab_id": lab_id,
        "title": lab["title"],
        "passed": passed_all,
        "score": score,
        "max_score": max_score,
        "summary": f"{lab['title']}: {score}/{max_score} — "
                   + ("lab complete" if passed_all else
                      "not complete yet; failed checks: "
                      + ", ".join(failed)),
        "failed_checks": failed,
        "simulation_outcome": simulation.get("outcome"),
        "snapshot_hash": simulation.get("snapshot_hash"),
        "engine_version": simulation.get("engine_version", ENGINE_VERSION),
    }
    return {"lab_id": lab_id, "passed": passed_all, "score": score,
            "max_score": max_score, "checks": checks,
            "simulation": simulation,
            "snapshot_hash": simulation.get("snapshot_hash"),
            "engine_version": simulation.get("engine_version",
                                             ENGINE_VERSION),
            "completion_report": completion_report}
