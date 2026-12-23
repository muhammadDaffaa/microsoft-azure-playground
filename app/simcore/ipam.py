"""IP addressing (IPAM) — pure IPv4/IPv6 CIDR logic.

Behaviour basis: docs/architecture/NETWORK_BEHAVIOR.md (Microsoft Learn,
checked 23 Dec 2026). Azure reserves the first four and last address of
each IPv4 subnet; auto-allocation excludes them and manual use is flagged.
IPv6 (simcore-0.5.0): dual-stack addressing; the reserved-address model is
IPv4-only (no IPv6 reserved set is claimed), so IPv6 allocation simply
skips used addresses.
"""
from __future__ import annotations

import ipaddress

RESERVED_HEAD = 4  # network, default gateway, Azure DNS x2 (model)


def parse_network(value):
    """Strict IPv4/IPv6 network or raise ValueError with a user-facing reason."""
    if not isinstance(value, str) or "/" not in value:
        raise ValueError(f"{value!r} is not a CIDR prefix (expected e.g. 10.0.1.0/24)")
    try:
        net = ipaddress.ip_network(value.strip(), strict=True)
    except ValueError:
        # Distinguish host-bits-set from garbage for a teachable message.
        try:
            loose = ipaddress.ip_network(value.strip(), strict=False)
        except ValueError:
            raise ValueError(f"{value!r} is not a valid CIDR prefix") from None
        raise ValueError(
            f"{value!r} has host bits set; network address is {loose}") from None
    return net


def parse_ip(value):
    try:
        ip = ipaddress.ip_address(str(value).strip())
    except ValueError:
        raise ValueError(f"{value!r} is not a valid IP address") from None
    return ip


def reserved_addresses(subnet) -> list:
    """Azure-reserved addresses in an IPv4 subnet: first four + last.

    IPv6 returns []: no reserved set is modelled/claimed for IPv6.
    """
    net = parse_network(subnet) if isinstance(subnet, str) else subnet
    if net.version != 4:
        return []
    addrs = [net.network_address + i for i in range(min(RESERVED_HEAD, net.num_addresses))]
    if net.broadcast_address not in addrs:
        addrs.append(net.broadcast_address)
    return addrs


def is_reserved(ip, subnet) -> bool:
    ip = parse_ip(ip) if isinstance(ip, str) else ip
    return ip in reserved_addresses(subnet)


def allocate_ip(subnet, used=()):
    """Next free, non-reserved address in subnet, or None if exhausted."""
    net = parse_network(subnet) if isinstance(subnet, str) else subnet
    taken = {parse_ip(u) if isinstance(u, str) else u for u in used}
    reserved = set(reserved_addresses(net))
    for ip in net.hosts():
        if ip not in taken and ip not in reserved:
            return str(ip)
    return None


def overlaps(a, b) -> bool:
    na = parse_network(a) if isinstance(a, str) else a
    nb = parse_network(b) if isinstance(b, str) else b
    if na.version != nb.version:
        return False  # different families never overlap
    return na.overlaps(nb)


def overlap_pairs(prefixes):
    """[(prefix_a, prefix_b)] for every overlapping pair, input order kept."""
    nets = [(p, parse_network(p)) for p in prefixes]
    out = []
    for i, (pa, na) in enumerate(nets):
        for pb, nb in nets[i + 1:]:
            if na.overlaps(nb):
                out.append((pa, pb))
    return out


def finding(code, message, resource_id=None, severity="error"):
    return {"code": code, "severity": severity, "message": message,
            "resource_id": resource_id}
