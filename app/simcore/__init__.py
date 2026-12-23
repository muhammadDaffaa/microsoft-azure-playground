"""Simcore: pure deterministic network simulation core.

No FastAPI/SQLite/network imports, no clock, no unseeded randomness.
Slices delivered 23 Dec 2026: IPAM + routing + NSG + topology validation,
then traffic (ICMP/TCP/UDP/HTTP) + DNS + diagnostics views.
B1 (simcore-0.3.0): defects D1-D7 fixed; see tests/test_simcore_defects.py.
"""
from .diagnostics import (dns_lookup, effective_routes_view, http_test,
                          nsg_trace, ping, tcp_test, traceroute,
                          udp_test)
from .dns import resolve_dns
from .ipam import (allocate_ip, is_reserved, overlap_pairs, overlaps, parse_ip,
                   parse_network, reserved_addresses)
from .nsg import DEFAULT_RULES, evaluate_flow, evaluate_nsg, validate_rules
from .routing import effective_routes, select_route
from .topology import validate_topology, virtual_network_tag_prefixes
from .traffic import ENGINE_VERSION, OUTCOMES, simulate_request, snapshot_hash

__all__ = ["allocate_ip", "is_reserved", "overlap_pairs", "overlaps",
           "parse_ip", "parse_network", "reserved_addresses",
           "DEFAULT_RULES", "evaluate_flow", "evaluate_nsg", "validate_rules",
           "effective_routes", "select_route", "validate_topology",
           "virtual_network_tag_prefixes",
           "simulate_request", "snapshot_hash", "resolve_dns",
           "ping", "tcp_test", "udp_test", "http_test", "traceroute",
           "dns_lookup",
           "effective_routes_view", "nsg_trace",
           "ENGINE_VERSION", "OUTCOMES"]
