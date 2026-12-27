"""Service-tag registry (M3): the common tags this model knows by name.

Behaviour basis: Microsoft Learn "Azure service tags overview"
(checked 27 Dec 2026) https://learn.microsoft.com/en-us/azure/virtual-network/service-tags-overview
— a service tag represents a group of IP address prefixes from a given
Azure service, managed by Microsoft and updated as addresses change.
By default a tag reflects the ranges for the entire cloud; tags that
support regional scope narrow to one region with a ".Region" suffix
(e.g. Storage.WestUS). AzureCloud = all datacenter public IP addresses
(no IPv6). AzureLoadBalancer = the host virtual IP 168.63.129.16 where
health probes originate. The Microsoft Entra ID tag is still named
AzureActiveDirectory (sign-in, MS Graph, other Entra services); there
is no "Entra" service tag. Direction below is the Learn recommendation,
not a hard restriction, so validation does not enforce it.

Modelled matching (never invented prefixes):
- VirtualNetwork / Internet / AzureLoadBalancer are exact in this
  model (per-VNet prefixes / complement / 168.63.129.16).
- Every other tag matches only prefixes modelled in topology config
  ``service_tag_prefixes`` (the same mechanism service-tag UDRs and
  Azure Firewall rules already use). A modelled base key ("Storage")
  is the model's complete representation of that tag: inside = match,
  outside = no match. Modelled regional keys ("Storage.WestUS") are a
  partial representation: inside = match, outside = INDETERMINATE for
  the base tag, and a regional tag is resolved only by its exact key.
  AzureCloud additionally matches any modelled service-tag prefix
  (those represent Azure datacenter public IPs); with no AzureCloud
  key modelled, a non-matching public IP is INDETERMINATE, while a
  private/non-public IP definitively does not match (datacenter
  *public* IPs only).
- With nothing modelled for a tag, matching is INDETERMINATE (None):
  callers must surface that limitation explicitly instead of silently
  allowing or denying. Real tag prefixes are Microsoft-managed and
  change weekly; this model never invents them.
"""
from __future__ import annotations

import re

from .ipam import parse_ip, parse_network

AZURE_LOAD_BALANCER_IP = "168.63.129.16"

# name -> purpose / recommended direction / regional scope / how the
# model resolves it. Order is the UI datalist order.
SERVICE_TAG_REGISTRY = {
    "VirtualNetwork": {
        "purpose": "VNet address space + peered VNets + connected "
                   "on-premises + host virtual IP",
        "direction": "Both", "regional": False, "modelled": "exact"},
    "Internet": {
        "purpose": "IP space outside the virtual network, reachable "
                   "by the public internet (incl. Azure-owned public IP space)",
        "direction": "Both", "regional": False, "modelled": "exact"},
    "AzureLoadBalancer": {
        "purpose": "Azure infrastructure load balancer health probes "
                   "(168.63.129.16)",
        "direction": "Both", "regional": False, "modelled": "exact"},
    "AzureCloud": {
        "purpose": "All Azure datacenter public IP addresses (no IPv6)",
        "direction": "Both", "regional": True,
        "modelled": "modelled-prefixes"},
    "Storage": {
        "purpose": "Azure Storage service (not a specific account)",
        "direction": "Outbound", "regional": True,
        "modelled": "modelled-prefixes"},
    "Sql": {
        "purpose": "Azure SQL Database / MariaDB / Synapse Analytics "
                   "service (not a specific instance; not SQL MI)",
        "direction": "Outbound", "regional": True,
        "modelled": "modelled-prefixes"},
    "AzureKeyVault": {
        "purpose": "Azure Key Vault (depends on AzureActiveDirectory)",
        "direction": "Outbound", "regional": True,
        "modelled": "modelled-prefixes"},
    "AzureMonitor": {
        "purpose": "Log Analytics, Application Insights, Azure Monitor "
                   "Workspace and custom metrics",
        "direction": "Outbound", "regional": False,
        "modelled": "modelled-prefixes"},
    "AzureTrafficManager": {
        "purpose": "Azure Traffic Manager probe IP addresses",
        "direction": "Inbound", "regional": False,
        "modelled": "modelled-prefixes"},
    "ApiManagement": {
        "purpose": "API Management control-plane management traffic",
        "direction": "Inbound", "regional": True,
        "modelled": "modelled-prefixes"},
    "AzureResourceManager": {
        "purpose": "Azure Resource Manager",
        "direction": "Outbound", "regional": False,
        "modelled": "modelled-prefixes"},
    "AzureActiveDirectory": {
        "purpose": "Microsoft Entra ID services (sign-in, MS Graph, "
                   "other Entra services)",
        "direction": "Outbound", "regional": False,
        "modelled": "modelled-prefixes"},
}
SERVICE_TAGS = tuple(SERVICE_TAG_REGISTRY)
EXACT_TAGS = tuple(name for name, meta in SERVICE_TAG_REGISTRY.items()
                   if meta["modelled"] == "exact")
REGIONAL_TAGS = tuple(name for name, meta in SERVICE_TAG_REGISTRY.items()
                      if meta["regional"])

_REGION_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")
# Not Azure datacenter public space: RFC1918, CGNAT, loopback,
# link-local, multicast, unspecified (+ IPv6 equivalents). Documentation
# ranges stay "public", consistent with the traffic model.
_NON_PUBLIC = tuple(parse_network(p) for p in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
    "127.0.0.0/8", "169.254.0.0/16", "224.0.0.0/4", "0.0.0.0/8",
    "fc00::/7", "fe80::/10", "::1/128", "ff00::/8", "::/128"))


def parse_service_tag(value):
    """(name, region|None) for a known registry tag, else None.

    Region is the raw suffix as written (e.g. "WestUS"); whether the
    suffix is allowed for that tag is service_tag_error's job.
    """
    if not isinstance(value, str):
        return None
    name, dot, region = value.partition(".")
    if name not in SERVICE_TAG_REGISTRY:
        return None
    if dot and not _REGION_RE.match(region):
        return None
    return name, region or None


def is_service_tag(value):
    """True when value is a known tag (regional suffix allowed or not)."""
    return parse_service_tag(value) is not None


def service_tag_error(value):
    """Validation message for a tag-shaped value, or None when valid.

    Callers use this for any non-IP/CIDR/* token: an unknown name is an
    unknown service tag, reported with the known registry names rather
    than a generic invalid-address error.
    """
    parsed = parse_service_tag(value)
    if parsed is None:
        suggestion = ""
        if isinstance(value, str):
            base = value.partition(".")[0].lower()
            match = next((name for name in SERVICE_TAGS
                          if name.lower() == base), None)
            if match:
                suggestion = f"; did you mean {match!r} (tags are case-sensitive)?"
        return (f"{value!r} is not a known service tag{suggestion}; known "
                f"tags: {', '.join(SERVICE_TAGS)} (regional form "
                "Tag.Region, e.g. Storage.WestUS, where supported)")
    name, region = parsed
    if region and not SERVICE_TAG_REGISTRY[name]["regional"]:
        return (f"{value!r}: service tag {name} does not support regional "
                "scope (Microsoft Learn service tags overview); use "
                f"{name!r} without a region suffix")
    return None


def _in_prefixes(addr, prefixes):
    for prefix in prefixes or []:
        try:
            net = parse_network(prefix)
        except (ValueError, TypeError):
            continue
        if addr.version == net.version and addr in net:
            return True
    return False


def _modelled_keys(name, region, modelled):
    """(complete_prefixes, partial_prefixes) modelled for one tag.

    complete: a modelled base key (or exact regional key) — inside and
    outside are both decidable. partial: modelled subsets (regional
    keys for a base tag; any service-tag prefixes for AzureCloud) —
    inside matches, outside stays indeterminate.
    """
    if region:
        exact = modelled.get(f"{name}.{region}")
        return (list(exact), []) if exact else (None, [])
    complete = modelled.get(name)
    partial = []
    for key, prefixes in modelled.items():
        key_name, _, key_region = str(key).partition(".")
        if key_region and key_name == name:
            partial.extend(prefixes or [])
        elif name == "AzureCloud" and key != name:
            # Any modelled service-tag prefix represents Azure
            # datacenter public IPs, i.e. a subset of AzureCloud.
            partial.extend(prefixes or [])
    return (list(complete) if complete else None), partial


def tag_match_state(value, ip, context=None):
    """True / False / None (INDETERMINATE) for one service tag vs an IP.

    context: {"virtual_network_prefixes": [...],
              "service_tag_prefixes": {tag: [prefix, ...]}}
    Unknown tags never match (False); validate_rules reports them.
    """
    context = context or {}
    parsed = parse_service_tag(value)
    if parsed is None:
        return False
    name, region = parsed
    if region and not SERVICE_TAG_REGISTRY[name]["regional"]:
        return False  # invalid form; validation reports it
    addr = parse_ip(ip)
    if name == "AzureLoadBalancer":
        return str(addr) == AZURE_LOAD_BALANCER_IP
    if name in ("VirtualNetwork", "Internet"):
        in_vnet = _in_prefixes(
            addr, context.get("virtual_network_prefixes") or [])
        if name == "VirtualNetwork":
            return in_vnet
        return not in_vnet and str(addr) != AZURE_LOAD_BALANCER_IP
    if name == "AzureCloud" and any(
            addr.version == net.version and addr in net
            for net in _NON_PUBLIC):
        return False  # datacenter public IPs only
    modelled = context.get("service_tag_prefixes") or {}
    complete, partial = _modelled_keys(name, region, modelled)
    if complete is not None and _in_prefixes(addr, complete):
        return True
    if _in_prefixes(addr, partial):
        return True
    if complete is not None:
        return False
    return None  # unmodelled: indeterminate, never invented


def indeterminate_note(tags):
    """Explicit limitation text for unmodelled service tags."""
    names = ", ".join(sorted(set(tags)))
    return (f"service tag(s) {names} have no modelled prefixes in this "
            "topology (real prefixes are Microsoft-managed and are never "
            "invented here), so whether the packet matches is "
            "INDETERMINATE; model prefixes via topology "
            "service_tag_prefixes to decide it")
