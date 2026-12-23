"""Simcore: pure deterministic network simulation core.

No FastAPI/SQLite/network imports, no clock, no unseeded randomness.
Slice delivered 23 Dec 2026: IPAM + routing + NSG + topology validation.
Traffic/DNS/failure modules are later milestones (docs/engineering/MVP_BACKLOG.md).
"""
from .ipam import (allocate_ip, is_reserved, overlap_pairs, overlaps, parse_ip,
                   parse_network, reserved_addresses)
from .nsg import DEFAULT_RULES, evaluate_flow, evaluate_nsg, validate_rules
from .routing import effective_routes, select_route
from .topology import validate_topology

__all__ = ["allocate_ip", "is_reserved", "overlap_pairs", "overlaps",
           "parse_ip", "parse_network", "reserved_addresses",
           "DEFAULT_RULES", "evaluate_flow", "evaluate_nsg", "validate_rules",
           "effective_routes", "select_route", "validate_topology"]
