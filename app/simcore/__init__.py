"""Simcore: pure deterministic network simulation core.

No FastAPI/SQLite/network imports, no clock, no unseeded randomness.
Slices delivered 23 Dec 2026: IPAM + routing + NSG + topology validation,
then traffic (ICMP/TCP/UDP/HTTP) + DNS + diagnostics views.
B1 (simcore-0.3.0): defects D1-D7 fixed; see tests/test_simcore_defects.py.
After-MVP (simcore-0.5.0): Azure Firewall network rules, Private Endpoint
+ privatelink DNS, Application Gateway / Load Balancer backend health,
service-tag UDRs, dual-stack IPv6; see tests/test_after_mvp.py.
"""
from .diagnostics import (dns_lookup, effective_routes_view, http_test,
                          nsg_trace, ping, tcp_test, traceroute,
                          udp_test)
from .dns import resolve_dns
from .firewall import evaluate_firewall_rules, validate_firewall_rules
from .loadbalancing import backend_health, choose_backend
from .ipam import (allocate_ip, is_reserved, overlap_pairs, overlaps, parse_ip,
                   parse_network, reserved_addresses)
from .nsg import DEFAULT_RULES, evaluate_flow, evaluate_nsg, validate_rules
from .routing import effective_routes, select_route
from .service_tags import (SERVICE_TAG_REGISTRY, SERVICE_TAGS,
                           parse_service_tag, tag_match_state)
from .topology import (collect_issues, validate_topology,
                       virtual_network_tag_prefixes)
from .traffic import ENGINE_VERSION, OUTCOMES, simulate_request, snapshot_hash

__all__ = ["allocate_ip", "is_reserved", "overlap_pairs", "overlaps",
           "parse_ip", "parse_network", "reserved_addresses",
           "DEFAULT_RULES", "evaluate_flow", "evaluate_nsg", "validate_rules",
           "effective_routes", "select_route", "validate_topology", "collect_issues",
           "virtual_network_tag_prefixes",
           "simulate_request", "snapshot_hash", "resolve_dns",
           "evaluate_firewall_rules", "validate_firewall_rules",
           "backend_health", "choose_backend",
           "ping", "tcp_test", "udp_test", "http_test", "traceroute",
           "dns_lookup",
           "effective_routes_view", "nsg_trace",
           "SERVICE_TAG_REGISTRY", "SERVICE_TAGS", "parse_service_tag",
           "tag_match_state",
           "ENGINE_VERSION", "OUTCOMES"]
