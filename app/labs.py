"""MVP labs (Milestone 3 + after-MVP ASG/firewall labs): labs over simcore.

Each lab is data (objective/tasks/hints/initial topology/request/checks)
plus a validator that re-runs a fresh simcore simulation over the
submitted topology. No networking rules live here: routing, NSG, peering,
VPN and overlap behaviour all come from app.simcore; this module only
inspects the simulation result, topology findings and effective routes.

Public detail never exposes the intentional mistake, expected answers or
a solution topology. The NSG-blocking identification checks compare the
learner's answers against the denying rule in the fresh simulation trace,
so the expected values are not stored (or leaked) here either.

Lab resources are resolved in the submitted topology by structure, not
by exact id alone: renaming or recreating a resource on the canvas (new
id, possibly new name) still validates when its type, private IP, parent
subnet/VNet CIDR and role in the initial topology match uniquely. A
missing or ambiguous endpoint grades as failed checks, never a crash.
"""
from __future__ import annotations

import copy
import ipaddress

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


def _nic_nsg_topology(rule):
    topology = _basic_topology()
    topology["resources"].append(
        _res("nsg-nic-b", "azure.networkSecurityGroup", name="nsg-nic-b",
             rules=[rule]))
    for resource in topology["resources"]:
        if resource["id"] == "nic-b":
            resource["config"]["nsg_id"] = "nsg-nic-b"
    return topology


def _stopped_vm_topology():
    topology = _basic_topology()
    for resource in topology["resources"]:
        if resource["id"] == "vm-b":
            resource["config"]["power_state"] = "stopped"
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


def _asg_topology():
    topology = _basic_topology()
    for resource in topology["resources"]:
        if resource["id"] == "nic-a":
            resource["config"]["asg_ids"] = ["asg-web"]
        if resource["id"] == "vm-b":
            resource["config"]["listening_ports"] = [443]
        if resource["id"] == "sn-app":
            resource["config"]["nsg_id"] = "nsg-app"
    topology["resources"] += [
        _res("asg-web", "azure.applicationSecurityGroup", name="asg-web"),
        _res("asg-app", "azure.applicationSecurityGroup", name="asg-app"),
        # Allow web-tier -> app-tier on 443 by ASG role, deny the rest.
        # nic-b is not in asg-app yet, so the allow cannot match it.
        _res("nsg-app", "azure.networkSecurityGroup", name="nsg-app",
             rules=[
                 {"name": "AllowWebToApp443", "priority": 100,
                  "direction": "inbound", "protocol": "tcp",
                  "source": "*", "destination": "*",
                  "source_asg_ids": ["asg-web"],
                  "destination_asg_ids": ["asg-app"],
                  "source_port": "*", "destination_port": "443",
                  "access": "Allow"},
                 {"name": "DenyApp443", "priority": 200,
                  "direction": "inbound", "protocol": "tcp",
                  "source": "*", "destination": "*",
                  "source_port": "*", "destination_port": "443",
                  "access": "Deny"},
             ]),
    ]
    return topology


def _firewall_topology():
    topology = _basic_topology()
    for resource in topology["resources"]:
        if resource["id"] == "vm-b":
            resource["config"]["listening_ports"] = [443]
        if resource["id"] == "sn-web":
            resource["config"]["route_table_id"] = "rt-web"
    topology["resources"] += [
        _res("sn-fw", "azure.subnet", "vnet-a", name="sn-fw",
             prefix="10.0.3.0/24"),
        # The only network rule allows HTTP; HTTPS hits default deny.
        _res("fw-1", "azure.azureFirewall", "sn-fw", name="fw-1",
             private_ip="10.0.3.4", network_rules=[
                 {"name": "AllowHttp", "priority": 100, "action": "Allow",
                  "protocol": "tcp", "source_addresses": ["10.0.1.0/24"],
                  "destination_addresses": ["10.0.2.4"],
                  "destination_ports": ["80"]}]),
        _res("rt-web", "azure.routeTable", name="rt-web", routes=[
            {"name": "via-fw", "prefix": "10.0.2.0/24",
             "next_hop_type": "VirtualAppliance",
             "next_hop_ip": "10.0.3.4"}]),
    ]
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
    {
        "id": "application-security-groups",
        "title": "Application security groups",
        "objective": "TCP 443 from vm-a to vm-b is denied although an "
                     "allow rule exists. Make the role-based (ASG) rule "
                     "match so the connection is delivered.",
        "tasks": [
            "Run the TCP 443 test and read which NSG rule matches.",
            "Inspect the allow rule: it names application security "
            "groups, not IP addresses, as source and destination.",
            "Add vm-b's NIC to the app-tier ASG and validate; do not "
            "weaken the deny rule.",
        ],
        "hints": [
            "An ASG rule matches only NICs that are members of the "
            "named group; a non-member in the same subnet is not "
            "affected by that rule.",
            "All NICs in one ASG must be in the same VNet, and a rule "
            "naming ASGs on both sides needs both groups in one VNet.",
            "Membership is on the NIC (asg_ids), not on the subnet or "
            "the VM resource.",
        ],
        "initial_topology": _asg_topology(),
        "request": {"kind": "tcp", "source": "vm-a",
                    "destination": "vm-b", "destination_port": 443},
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 20),
            _check("tcp-delivered", "TCP 443 vm-a -> vm-b is delivered", 40),
            _check("asg-rule-matched",
                   "The allowing rule is the ASG source/destination rule", 25),
            _check("nic-in-asg",
                   "vm-b's NIC is a member of the app-tier ASG", 15),
        ],
        "intentional_mistake": "destination NIC not in the app-tier ASG",
    },
    {
        "id": "azure-firewall-default-deny",
        "title": "Azure Firewall default deny",
        "objective": "TCP 443 from vm-a to vm-b is routed via the Azure "
                     "Firewall but denied. Allow it with a network rule "
                     "so the connection is delivered.",
        "tasks": [
            "Run the TCP 443 test and read the firewall evaluation trace.",
            "Inspect the firewall network rules: only HTTP is allowed, "
            "and Azure Firewall denies everything else by default.",
            "Add or fix a network rule allowing TCP 443 from the web "
            "subnet to vm-b and validate.",
        ],
        "hints": [
            "Azure Firewall denies all traffic by default until a rule "
            "allows it; network rules are terminating and evaluated by "
            "priority (lower first).",
            "The UDR already forces web -> app traffic through the "
            "firewall; routing is not the problem.",
            "A rule matches on protocol, source, destination, and "
            "destination port — all four must match.",
        ],
        "initial_topology": _firewall_topology(),
        "request": {"kind": "tcp", "source": "vm-a",
                    "destination": "vm-b", "destination_port": 443},
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 20),
            _check("tcp-delivered", "TCP 443 vm-a -> vm-b is delivered", 40),
            _check("firewall-allow",
                   "An Azure Firewall network rule allows the flow", 40),
        ],
        "intentional_mistake": "network rule allows port 80, not 443",
    },
    {
        "id": "nic-nsg-troubleshooting",
        "title": "NIC-level NSG troubleshooting",
        "objective": "The subnet allows the ping but it is still denied. "
                     "Find the second NSG scope and fix it.",
        "tasks": [
            "Run the ping and read both inbound NSG evaluations "
            "(subnet first, then NIC).",
            "Fix the NIC-level NSG so vm-a can ping vm-b.",
            "Validate the fixed topology; the ping must be delivered.",
        ],
        "hints": [
            "Inbound traffic is evaluated at the subnet NSG first, "
            "then the NIC NSG; both must allow it.",
            "A clean subnet NSG does not prove the NIC scope is clean.",
        ],
        "initial_topology": _nic_nsg_topology(
            _deny_rule("DenyPingAtNic", 150)),
        "request": dict(_PING_AB),
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 20),
            _check("ping-delivered", "Ping vm-a -> vm-b is delivered", 60),
            _check("inbound-allowed",
                   "Inbound NSG evaluation allows the ping", 20),
        ],
        "intentional_mistake": "inbound deny rule on destination NIC NSG",
    },
    {
        "id": "stopped-vm-failure",
        "title": "Failure scenario: stopped VM",
        "objective": "Connectivity fails although routing and NSGs are "
                     "correct. Diagnose the endpoint state and restore it.",
        "tasks": [
            "Run the ping and read why the destination does not answer.",
            "Start the stopped VM (power state running).",
            "Validate; the ping must be delivered without NSG changes.",
        ],
        "hints": [
            "Network-allowed is not application connectivity: a stopped "
            "endpoint cannot answer.",
            "Check endpoint power state before changing rules.",
        ],
        "initial_topology": _stopped_vm_topology(),
        "request": dict(_PING_AB),
        "checks": [
            _check("topology-valid", "Topology has no validation findings", 20),
            _check("ping-delivered", "Ping vm-a -> vm-b is delivered", 60),
            _check("destination-running",
                   "Destination VM power state is running", 20),
        ],
        "intentional_mistake": "destination VM power_state=stopped",
    },
]

_LABS_BY_ID = {lab["id"]: lab for lab in LABS}

# Phase 7 learning path: ordered tracks, level per lab.
LAB_PATH = {
    "basic-vnet": ("Foundations", 1),
    "nsg-blocking": ("Foundations", 1),
    "nsg-troubleshooting": ("Foundations", 2),
    "nic-nsg-troubleshooting": ("Foundations", 2),
    "stopped-vm-failure": ("Failure scenarios", 2),
    "route-table-udr": ("Routing", 2),
    "cidr-overlap": ("Routing", 2),
    "hub-spoke": ("Routing", 3),
    "hybrid-vpn": ("Hybrid", 3),
    "application-security-groups": ("Security", 3),
    "azure-firewall-default-deny": ("Security", 3),
}
for _lab in LABS:
    _track, _level = LAB_PATH.get(_lab["id"], ("General", 2))
    _lab["track"], _lab["level"] = _track, _level


def _max_score(lab):
    return sum(check["points"] for check in lab["checks"])


def list_labs():
    """Summaries only: no topology, hints or checks detail."""
    return [{"id": lab["id"], "title": lab["title"],
             "objective": lab["objective"], "max_score": _max_score(lab),
             "track": lab["track"], "level": lab["level"],
             "task_count": len(lab["tasks"]),
             "check_count": len(lab["checks"])} for lab in LABS]


def get_lab(lab_id):
    lab = _LABS_BY_ID.get(lab_id)
    return copy.deepcopy(lab) if lab else None


def public_lab(lab):
    """Learner-facing detail. Deliberately excludes intentional_mistake
    and any expected answer / solution."""
    detail = {"id": lab["id"], "title": lab["title"],
              "objective": lab["objective"], "track": lab["track"],
              "level": lab["level"], "tasks": list(lab["tasks"]),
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


def _invalid_simulation(topology, request, findings, explanation=None):
    if explanation is None:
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
    config = (resource or {}).get("config")
    return config if isinstance(config, dict) else {}


# --- Structural resolution of lab resources ---------------------------------
# Identity is recovered from the initial topology's structure: type is a
# hard gate, then name / private IP / CIDR / parent subnet-or-VNet CIDR /
# children / config references / connections score each candidate, and
# already-resolved neighbours (parent, children, references, connection
# peers) propagate evidence iteratively -- e.g. a renumbered, renamed
# peered VNet resolves via its peering to the resolved VNet, then its
# subnet, NIC and VM resolve via their parent chain. Exact ids score so
# high they always anchor first, preserving unchanged-id behaviour. A
# resource with no candidate at/above the threshold, or no unique best
# candidate by the margin, stays unresolved (missing/ambiguous) and the
# checks that need it fail honestly instead of guessing.

_RESOLVE_THRESHOLD = 40
_RESOLVE_MARGIN = 15


def _cidr_values(resource):
    config = _config(resource)
    values = []
    if isinstance(config.get("prefix"), str):
        values.append(config["prefix"])
    for key in ("address_spaces", "address_prefixes"):
        entries = config.get(key)
        if isinstance(entries, list):
            values += [entry for entry in entries
                       if isinstance(entry, str)]
    return values


def _ip_values(resource):
    config = _config(resource)
    return [config[key] for key in ("private_ip", "gateway_ip")
            if isinstance(config.get(key), str)]


def _cidrs_overlap(left, right):
    for a in left:
        for b in right:
            try:
                if ipaddress.ip_network(a, strict=False).overlaps(
                        ipaddress.ip_network(b, strict=False)):
                    return True
            except ValueError:
                continue
    return False


def _field_match(initial, candidate, name=0, ip=0, cidr=0):
    score = 0
    if name and isinstance(initial.get("name"), str) \
            and initial["name"] \
            and initial["name"] == candidate.get("name"):
        score += name
    if ip and set(_ip_values(initial)) & set(_ip_values(candidate)):
        score += ip
    if cidr:
        left, right = _cidr_values(initial), _cidr_values(candidate)
        if set(left) & set(right):
            score += cidr
        elif _cidrs_overlap(left, right):
            score += cidr // 2
    return score


def _topology_index(topology):
    if not isinstance(topology, dict):
        topology = {}
    raw_resources = topology.get("resources")
    resources = [r for r in raw_resources
                 if isinstance(r, dict)
                 and isinstance(r.get("id"), str)
                 and isinstance(r.get("type"), str)] \
        if isinstance(raw_resources, list) else []
    by_id = {}
    for resource in resources:
        by_id[resource["id"]] = resource
    children = {}
    for index, resource in enumerate(resources):
        children.setdefault(resource.get("parent_id"), []).append(index)
    incident = {}
    raw_connections = topology.get("connections")
    for conn in raw_connections if isinstance(raw_connections, list) \
            else []:
        if not isinstance(conn, dict) \
                or not isinstance(conn.get("type"), str):
            continue
        for here, other in ((conn.get("from"), conn.get("to")),
                            (conn.get("to"), conn.get("from"))):
            if isinstance(here, str) and isinstance(other, str):
                incident.setdefault(here, []).append((conn["type"], other))
    type_counts = {}
    for resource in resources:
        type_counts[resource["type"]] = \
            type_counts.get(resource["type"], 0) + 1
    return {"resources": resources, "by_id": by_id, "children": children,
            "incident": incident, "type_counts": type_counts}


def _parent_of(index, resource):
    parent = resource.get("parent_id")
    return index["by_id"].get(parent) if isinstance(parent, str) else None


def _ref_targets(index, resource):
    """{config key: referenced resource} for id references that resolve."""
    refs = {}
    for key, value in _config(resource).items():
        if key.endswith("_id") and isinstance(value, str) \
                and value in index["by_id"]:
            refs[key] = index["by_id"][value]
    return refs


def _static_match_score(initial, candidate, initial_index, candidate_index):
    if initial["type"] != candidate["type"]:
        return None
    score = 1000 if initial["id"] == candidate["id"] else 0
    score += _field_match(initial, candidate, name=45, ip=70, cidr=70)
    init_cfg, cand_cfg = _config(initial), _config(candidate)
    if init_cfg.get("address_prefixes") == [] \
            and cand_cfg.get("address_prefixes") == []:
        score += 5  # e.g. LNG before its prefix is restored
    if init_cfg.get("listening_ports") \
            and init_cfg.get("listening_ports") \
            == cand_cfg.get("listening_ports"):
        score += 10
    if init_cfg.get("forwarding") is True \
            and cand_cfg.get("forwarding") is True:
        score += 5
    for key, fields in (("rules", ("name",)),
                        ("routes", ("prefix", "next_hop_type",
                                    "next_hop_ip"))):
        def entries(config):
            values = config.get(key)
            if not isinstance(values, list):
                return set()
            return {tuple(str(entry.get(field)) for field in fields)
                    for entry in values if isinstance(entry, dict)}
        score += min(60, 30 * len(entries(init_cfg) & entries(cand_cfg)))
    if initial_index["type_counts"][initial["type"]] == 1 \
            and candidate_index["type_counts"][candidate["type"]] == 1:
        score += 25  # sole resource of its type: role is unambiguous
    init_parent = _parent_of(initial_index, initial)
    cand_parent = _parent_of(candidate_index, candidate)
    if init_parent is None and cand_parent is None:
        score += 10
    elif init_parent is not None and cand_parent is not None:
        if init_parent["type"] == cand_parent["type"]:
            score += 5
        score += _field_match(init_parent, cand_parent,
                              name=15, ip=20, cidr=40)
        init_grand = _parent_of(initial_index, init_parent)
        cand_grand = _parent_of(candidate_index, cand_parent)
        if init_grand is not None and cand_grand is not None:
            if init_grand["type"] == cand_grand["type"]:
                score += 3
            score += _field_match(init_grand, cand_grand,
                                  name=8, cidr=20)
    init_children = [initial_index["resources"][i] for i in
                     initial_index["children"].get(initial["id"], [])]
    cand_children = [candidate_index["resources"][i] for i in
                     candidate_index["children"].get(candidate["id"], [])]
    child_types = {}
    for child in cand_children:
        child_types[child["type"]] = child_types.get(child["type"], 0) + 1
    overlap = 0
    for child in init_children:
        if child_types.get(child["type"]):
            child_types[child["type"]] -= 1
            overlap += 1
    score += min(15, 5 * overlap)
    child_score = 0
    for child in init_children:
        child_score += max(
            [_field_match(child, other, name=15, ip=25, cidr=25)
             for other in cand_children if other["type"] == child["type"]]
            or [0])
    score += min(50, child_score)
    cand_refs = _ref_targets(candidate_index, candidate)
    for key, target in _ref_targets(initial_index, initial).items():
        other = cand_refs.get(key)
        if other is not None:
            if other["type"] == target["type"]:
                score += 5
            score += _field_match(target, other, name=15, ip=40, cidr=40)
    cand_incident = candidate_index["incident"].get(candidate["id"], [])
    cand_conn_types = {}
    for conn_type, _peer in cand_incident:
        cand_conn_types[conn_type] = cand_conn_types.get(conn_type, 0) + 1
    conn_overlap = 0
    peer_score = 0
    for conn_type, peer_id in initial_index["incident"].get(
            initial["id"], []):
        if cand_conn_types.get(conn_type):
            cand_conn_types[conn_type] -= 1
            conn_overlap += 1
        peer = initial_index["by_id"].get(peer_id)
        if peer is not None:
            peer_score += max(
                [_field_match(peer, candidate_index["by_id"][other_id],
                              name=10, ip=15, cidr=25)
                 for other_type, other_id in cand_incident
                 if other_type == conn_type
                 and other_id in candidate_index["by_id"]] or [0])
    score += min(20, 10 * conn_overlap) + min(25, peer_score)
    return score


def _relational_match_score(initial, candidate, initial_index,
                            candidate_index, assignments, reverse):
    """Evidence from neighbours already resolved to submitted resources."""
    assigned_ids = {candidate_index["resources"][i]["id"]
                    for i in reverse}
    score = 0
    init_parent, cand_parent = initial.get("parent_id"), \
        candidate.get("parent_id")
    if (init_parent is None) != (cand_parent is None):
        score -= 30
    elif init_parent is not None:
        if init_parent in assignments:
            mapped = candidate_index["resources"][
                assignments[init_parent]]["id"]
            if cand_parent == mapped:
                score += 70
            elif cand_parent in assigned_ids:
                score -= 70
            else:
                score -= 20
        elif cand_parent in assigned_ids:
            score -= 50  # parent is known to be a different lab resource
    child_score = 0
    for child_index in initial_index["children"].get(initial["id"], []):
        child = initial_index["resources"][child_index]
        if child["id"] in assignments:
            mapped = candidate_index["resources"][
                assignments[child["id"]]]
            child_score += 35 if mapped.get("parent_id") \
                == candidate["id"] else -15
    for child_index in candidate_index["children"].get(candidate["id"],
                                                       []):
        if child_index in reverse:
            owner = initial_index["by_id"][reverse[child_index]]
            if owner.get("parent_id") != initial["id"]:
                child_score -= 35
    score += max(-70, min(70, child_score))
    for key, target in _ref_targets(initial_index, initial).items():
        if target["id"] in assignments:
            mapped = candidate_index["resources"][
                assignments[target["id"]]]["id"]
            cand_ref = _config(candidate).get(key)
            if cand_ref == mapped:
                score += 50
            elif cand_ref in assigned_ids:
                score -= 50
            else:
                score -= 10
    cand_incident = candidate_index["incident"].get(candidate["id"], [])
    for conn_type, peer_id in initial_index["incident"].get(
            initial["id"], []):
        if peer_id in assignments:
            mapped = candidate_index["resources"][
                assignments[peer_id]]["id"]
            peers = [other for other_type, other in cand_incident
                     if other_type == conn_type]
            if mapped in peers:
                score += 50
            elif any(peer in assigned_ids for peer in peers):
                score -= 25
    return score


def _resolve_lab_resources(initial_topology, topology):
    """{initial resource id: submitted resource id or None}.

    One-to-one assignment, most confident pair first; unresolved means
    missing or ambiguous in the submitted topology.
    """
    initial_index = _topology_index(initial_topology)
    candidate_index = _topology_index(topology)
    static = {}
    for initial in initial_index["resources"]:
        for cand_index, candidate in enumerate(
                candidate_index["resources"]):
            score = _static_match_score(initial, candidate,
                                        initial_index, candidate_index)
            if score is not None:
                static[(initial["id"], cand_index)] = score
    assignments = {}  # initial id -> submitted resource index
    reverse = {}      # submitted resource index -> initial id
    while True:
        best_pair = None  # (margin, score, initial id, candidate index)
        for initial in initial_index["resources"]:
            if initial["id"] in assignments:
                continue
            scored = []
            for cand_index, candidate in enumerate(
                    candidate_index["resources"]):
                if cand_index in reverse \
                        or (initial["id"], cand_index) not in static:
                    continue
                scored.append((
                    static[(initial["id"], cand_index)]
                    + _relational_match_score(
                        initial, candidate, initial_index, candidate_index,
                        assignments, reverse),
                    cand_index))
            if not scored:
                continue
            scored.sort(reverse=True)
            best_score, best_index = scored[0]
            margin = best_score - scored[1][0] if len(scored) > 1 \
                else best_score
            if best_score >= _RESOLVE_THRESHOLD \
                    and margin >= _RESOLVE_MARGIN:
                pair = (margin, best_score, initial["id"], best_index)
                if best_pair is None or pair[:2] > best_pair[:2]:
                    best_pair = pair
        if best_pair is None:
            break
        _margin, _score, initial_id, cand_index = best_pair
        assignments[initial_id] = cand_index
        reverse[cand_index] = initial_id
    return {initial["id"]: (candidate_index["resources"][
                                assignments[initial["id"]]]["id"]
                            if initial["id"] in assignments else None)
            for initial in initial_index["resources"]}


def _resolved(ctx, initial_id):
    return (ctx.get("resolved") or {}).get(initial_id)


def _unresolved_detail(initial_id):
    return f"could not uniquely identify {initial_id} in the submitted " \
           "topology (missing or ambiguous)"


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


def _via_appliance(ctx, initial_appliance_id, label):
    resolved = _resolved(ctx, initial_appliance_id)
    if resolved is None:
        return False, _unresolved_detail(initial_appliance_id)
    via = any(e.get("to_resource") == resolved
              for e in _events(ctx["simulation"], "hop"))
    return via, f"packet forwarded via {label} {resolved}" if via else \
        f"packet did not pass through {label} {resolved}"


def _udr_check(ctx, initial_subnet_id, initial_nic_id, fallback_ip,
               initial_appliance_id, fallback_appliance_ip):
    subnet_id = _resolved(ctx, initial_subnet_id)
    if subnet_id is None:
        return False, _unresolved_detail(initial_subnet_id)
    return _udr_via_appliance(
        ctx, subnet_id,
        _ip_of(ctx["by_id"], _resolved(ctx, initial_nic_id), fallback_ip),
        _resolved(ctx, initial_appliance_id), fallback_appliance_ip)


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
            resolved_subnet = ctx["by_id"].get(_resolved(ctx, "sn-app"))
            if resolved_subnet is not None:
                scope_aliases.add(
                    _normalize_text(resolved_subnet.get("name")))
        if scope == "nic":
            scope_aliases.add("nic b")
            resolved_nic = ctx["by_id"].get(_resolved(ctx, "nic-b"))
            if resolved_nic is not None:
                scope_aliases.add(_normalize_text(resolved_nic.get("name")))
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
    if lab_id == "nic-nsg-troubleshooting":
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
    if lab_id == "stopped-vm-failure":
        dest = ctx["by_id"].get(_resolved(ctx, "vm-b")) or {}
        running = (dest.get("config") or {}).get(
            "power_state", "running") == "running"
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "destination-running": (
                running,
                "destination VM is running" if running
                else "destination VM is not running"),
        }
    if lab_id == "route-table-udr":
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "via-appliance": _via_appliance(ctx, "nva-1", "appliance"),
            "effective-route-udr": _udr_check(
                ctx, "sn-web", "nic-b", "10.0.2.4", "nva-1", "10.0.3.4"),
        }
    if lab_id == "cidr-overlap":
        overlaps = [f for f in ctx["findings"] if "overlap" in f["code"]]
        vnet_a, vnet_b = _resolved(ctx, "vnet-a"), _resolved(ctx, "vnet-b")
        if vnet_a is None or vnet_b is None:
            peering_check = (False, _unresolved_detail(
                "vnet-a" if vnet_a is None else "vnet-b"))
        else:
            peering = any(
                c.get("type") == "azure.virtualNetworkPeering"
                and {c.get("from"), c.get("to")} == {vnet_a, vnet_b}
                for c in (ctx["topology"].get("connections") or [])
                if isinstance(c, dict)) \
                if isinstance(ctx["topology"], dict) else False
            peering_check = (
                peering,
                f"peering {vnet_a} <-> {vnet_b} present" if peering
                else f"no peering between {vnet_a} and {vnet_b}")
        return {
            "no-overlap": (
                not overlaps,
                "no overlap findings" if not overlaps else
                "; ".join(f["message"] for f in overlaps)),
            "topology-valid": _check_topology_valid(ctx),
            "peering-present": peering_check,
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
        }
    if lab_id == "hub-spoke":
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "via-hub-appliance": _via_appliance(ctx, "nva-hub",
                                                "hub appliance"),
            "spoke-a-udr": _udr_check(
                ctx, "sn-a", "nic-b", "10.2.1.4", "nva-hub", "10.0.1.10"),
            "spoke-b-udr": _udr_check(
                ctx, "sn-b", "nic-a", "10.1.1.4", "nva-hub", "10.0.1.10"),
        }
    if lab_id == "hybrid-vpn":
        tunnel = bool(_events(simulation, "tunnel"))
        host_ip = _ip_of(ctx["by_id"], _resolved(ctx, "host-1"),
                         "192.168.10.5")
        subnet_id = _resolved(ctx, "sn-web")
        if subnet_id is None:
            gateway_ok, gateway_detail = False, _unresolved_detail("sn-web")
        else:
            route, note = _selected_route(ctx["topology"], subnet_id,
                                          host_ip)
            gateway_ok = bool(route) \
                and route.get("source") in ("gateway", "bgp") \
                and route.get("next_hop_type") == "VirtualNetworkGateway"
            if route is None:
                gateway_detail = f"no effective route from {subnet_id} " \
                                 f"to {host_ip}: {note}"
            else:
                gateway_detail = (
                    f"selected route {route.get('prefix')} via "
                    f"{route.get('next_hop_type')} ({route.get('source')}) "
                    f"from {subnet_id} to {host_ip}")
                if not gateway_ok:
                    gateway_detail += "; expected a gateway/BGP route " \
                                      "via VirtualNetworkGateway"
        return {
            "topology-valid": _check_topology_valid(ctx),
            "ping-delivered": _check_delivered(ctx, "ping delivered"),
            "tunnel-event": (
                tunnel, "packet crossed the VPN tunnel" if tunnel else
                "no tunnel event in the simulation"),
            "gateway-route": (gateway_ok, gateway_detail),
        }
    if lab_id == "application-security-groups":
        asg_rule = None
        for event in _events(simulation, "nsg-evaluation"):
            for entry in (event.get("evaluated") or {}).get("trace") or []:
                rule = entry.get("rule") or {}
                if entry.get("decision") == "allow" and (
                        rule.get("source_asg_ids")
                        or rule.get("destination_asg_ids")):
                    asg_rule = rule
        nic_b = ctx["by_id"].get(_resolved(ctx, "nic-b"))
        asg_app = _resolved(ctx, "asg-app")
        member = bool(nic_b) and asg_app in (
            _config(nic_b).get("asg_ids") or [])
        return {
            "topology-valid": _check_topology_valid(ctx),
            "tcp-delivered": _check_delivered(ctx, "tcp delivered"),
            "asg-rule-matched": (
                asg_rule is not None,
                f"allowing rule {asg_rule.get('name')!r} matched via ASG "
                "membership" if asg_rule else
                "no allowing ASG rule in the simulation trace"),
            "nic-in-asg": (
                member,
                f"{_resolved(ctx, 'nic-b')} is a member of {asg_app}"
                if member else
                f"{_resolved(ctx, 'nic-b')} is not a member of {asg_app}"),
        }
    if lab_id == "azure-firewall-default-deny":
        fw_allow = any(
            e.get("decision") == "allow"
            for e in _events(simulation, "firewall-evaluation"))
        return {
            "topology-valid": _check_topology_valid(ctx),
            "tcp-delivered": _check_delivered(ctx, "tcp delivered"),
            "firewall-allow": (
                fw_allow,
                "a firewall network rule allowed the flow in the "
                "simulation trace" if fw_allow else
                "no allowing firewall network-rule evaluation in the "
                "simulation (default deny still applies)"),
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
    resolved = _resolve_lab_resources(lab["initial_topology"], topology)
    if structural:
        findings = structural
        simulation = _invalid_simulation(topology, request, findings)
    else:
        # Remap the lab request onto the structurally resolved
        # endpoints, so renamed/recreated resources simulate as the
        # learner actually built them.
        unresolved = []
        for field in ("source", "destination"):
            endpoint = resolved.get(request[field])
            if endpoint is None:
                unresolved.append(field)
            else:
                request[field] = endpoint
        if unresolved:
            # Missing/ambiguous endpoint: grade honestly with the
            # topology's own findings (partial credit unchanged), not
            # a crash and not a guessed endpoint.
            try:
                findings = validate_topology(topology)
            except Exception as exc:
                findings = [_finding("topology-invalid",
                                     f"{type(exc).__name__}: {exc}")]
            simulation = _invalid_simulation(
                topology, request, findings,
                explanation="could not uniquely identify the lab "
                            + " and ".join(unresolved)
                            + " endpoint in the submitted topology "
                              "(missing or ambiguous); simulation not run")
        else:
            try:
                simulation = simulate_request(copy.deepcopy(topology),
                                              request)
            except Exception as exc:  # invalid UDR table reached routing
                findings = [_finding(
                    "simulation-invalid",
                    f"simulation rejected the topology: "
                    f"{type(exc).__name__}: {exc}")]
                simulation = _invalid_simulation(topology, request,
                                                 findings)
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
           "by_id": _by_id(topology), "resolved": resolved}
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
