"""Simcore: pure deterministic network simulation core.

No FastAPI/SQLite/network imports, no clock, no unseeded randomness.
Slices delivered 23 Dec 2026: IPAM + routing + NSG + topology validation,
then traffic (ICMP/TCP/HTTP) + DNS + diagnostics views.
"""
from .diagnostics import (dns_lookup, effective_routes_view, http_test,
                          nsg_trace, ping, tcp_test, traceroute)
from .dns import resolve_dns
from .ipam import (allocate_ip, is_reserved, overlap_pairs, overlaps, parse_ip,
                   parse_network, reserved_addresses)
from .nsg import DEFAULT_RULES, evaluate_flow, evaluate_nsg, validate_rules
from .routing import effective_routes, select_route
from .topology import validate_topology
from .traffic import ENGINE_VERSION, OUTCOMES, simulate_request, snapshot_hash

__all__ = ["allocate_ip", "is_reserved", "overlap_pairs", "overlaps",
           "parse_ip", "parse_network", "reserved_addresses",
           "DEFAULT_RULES", "evaluate_flow", "evaluate_nsg", "validate_rules",
           "effective_routes", "select_route", "validate_topology",
           "simulate_request", "snapshot_hash", "resolve_dns",
           "ping", "tcp_test", "http_test", "traceroute", "dns_lookup",
           "effective_routes_view", "nsg_trace",
           "ENGINE_VERSION", "OUTCOMES"]
