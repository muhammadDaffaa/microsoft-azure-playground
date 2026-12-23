"""Per-resource configuration schemas for the Playground (educational model).

Each playable service exposes a small set of real-world settings (SKU/tier,
network exposure, identity, redundancy...). Defaults are simulation-neutral:
security-relevant fields default to "inherit" so existing designs/scenarios
keep their outcome until the user explicitly configures a resource.
Values are validated server-side; unknown keys/values are rejected, never
silently stored. Facts/options follow Microsoft Learn service docs
(checked 2026-12-22); anything not modelled stays MISSING.
"""
from __future__ import annotations

import ipaddress

CHECKED_AT = "2026-12-22"
INHERIT = "inherit"


def _sel(key, label, options, default=None):
    return {"key": key, "label": label, "type": "select",
            "options": options, "default": default if default is not None else options[0]}


def _bool(key, label, default=False):
    return {"key": key, "label": label, "type": "bool", "default": default}


def _num(key, label, default, lo, hi):
    return {"key": key, "label": label, "type": "number",
            "default": default, "min": lo, "max": hi}


def _text(key, label, default="", placeholder="", max_length=64):
    return {"key": key, "label": label, "type": "text",
            "default": default, "placeholder": placeholder, "max_length": max_length}


# Reusable field groups -------------------------------------------------------
def _public(default=INHERIT):
    return _sel("public_network_access", "Public network access",
                [INHERIT, "Enabled", "Disabled"], default)


def _identity():
    return _sel("managed_identity", "Managed identity",
                [INHERIT, "Off", "System-assigned", "User-assigned"])


def _zone_redundant():
    return _sel("zone_redundant", "Zone redundancy",
                [INHERIT, "Enabled", "Disabled"])


def _https_only(default=True):
    return _bool("https_only", "HTTPS only", default)


def _site():
    """Inner workload identity: what the HTML preview renders."""
    return [
        _text("site_title", "Site title (HTML preview)", "", "My Azure app"),
        _text("site_message", "Site message (HTML preview)", "",
              "Hello from Azure", max_length=120),
    ]


def _web_server():
    return _sel("web_server", "Web server inside",
                ["nginx", "IIS", "Apache", "None — no web server"])


def _waf_mode():
    return _sel("waf_mode", "WAF mode",
                [INHERIT, "Off", "Detection", "Prevention"])


SCHEMAS: dict[str, list[dict]] = {
    # --- Networking / entry -------------------------------------------------
    "front-door": [
        _sel("sku", "SKU", ["Standard", "Premium"]),
        _waf_mode(),
        _sel("health_probe_protocol", "Health probe", ["HTTPS", "HTTP"]),
        _bool("private_link_origin", "Private Link origin", False),
    ],
    "traffic-manager": [
        _sel("routing_method", "Routing method",
             ["Priority", "Weighted", "Performance", "Geographic"]),
        _num("ttl_seconds", "DNS TTL (s)", 60, 0, 86400),
        _sel("probe_protocol", "Probe protocol", ["HTTPS", "HTTP", "TCP"]),
    ],
    "application-gateway-v2": [
        _sel("sku", "SKU", ["Standard_v2", "WAF_v2"]),
        _waf_mode(),
        _sel("backend_protocol", "Backend protocol", ["HTTPS", "HTTP"]),
        _num("min_capacity", "Min capacity units", 0, 0, 100),
        _num("max_capacity", "Max capacity units", 10, 1, 125),
        _bool("private_frontend", "Private frontend IP", False),
    ],
    "load-balancer": [
        _sel("sku", "SKU", ["Standard", "Basic"]),
        _sel("frontend", "Frontend", ["Public", "Internal"]),
        _sel("health_probe_protocol", "Health probe", ["TCP", "HTTP", "HTTPS"]),
        _num("idle_timeout_min", "Idle timeout (min)", 4, 4, 30),
    ],
    "firewall": [
        _sel("sku", "SKU", ["Standard", "Premium", "Basic"]),
        _sel("threat_intel_mode", "Threat intel", ["Alert", "Deny", "Off"]),
        _bool("dns_proxy", "DNS proxy", False),
        _bool("forced_tunneling", "Forced tunneling", False),
    ],
    "bastion": [
        _sel("sku", "SKU", ["Basic", "Standard", "Premium", "Developer"]),
        _bool("copy_paste", "Copy / paste", True),
        _bool("file_copy", "File copy (Standard+)", False),
        _bool("shareable_link", "Shareable link (Standard+)", False),
    ],
    "vpn-gateway": [
        _sel("sku", "SKU", ["VpnGw1AZ", "VpnGw2AZ", "VpnGw1", "VpnGw2"]),
        _bool("active_active", "Active-active", False),
        _bool("bgp", "BGP", False),
        _sel("generation", "Generation", ["Generation2", "Generation1"]),
    ],
    "expressroute-gateway": [
        _sel("sku", "SKU", ["ErGw1AZ", "ErGw2AZ", "ErGw3AZ"]),
        _bool("fastpath", "ExpressRoute FastPath", False),
    ],
    "virtual-wan": [
        _sel("hub_type", "Hub type", ["Standard", "Basic"]),
        _bool("routing_intent", "Routing intent (secure hub)", False),
        _num("hub_capacity_units", "Hub capacity units", 2, 2, 50),
    ],
    "virtual-network": [
        _text("address_space", "Address space (CIDR)", "", "10.0.0.0/16"),
        _text("subnet_prefix", "Subnet prefix (CIDR)", "", "10.0.1.0/24"),
        _sel("dns_servers", "DNS servers", ["Azure-provided", "Custom"]),
        _bool("ddos_protection_plan", "DDoS Protection plan", False),
        _bool("encryption", "VNet encryption", False),
    ],
    "nat-gateway": [
        _num("idle_timeout_min", "Idle timeout (min)", 4, 4, 120),
        _num("public_ip_count", "Public IPs", 1, 1, 16),
    ],
    "private-link-service": [
        _text("subresource", "Target subresource", "", "sqlServer / blob / vault"),
        _bool("auto_approval", "Auto-approve connections", False),
    ],
    "dns-private-resolver": [
        _bool("inbound_endpoint", "Inbound endpoint", True),
        _bool("outbound_endpoint", "Outbound endpoint", False),
    ],
    "dns-private-zones": [
        _bool("auto_registration", "Auto-registration", False),
        _num("ttl_seconds", "Record TTL (s)", 3600, 0, 86400),
    ],
    "dns-public-zones": [
        _num("ttl_seconds", "Record TTL (s)", 3600, 0, 86400),
        _bool("dnssec", "DNSSEC", False),
    ],
    "network-watcher": [
        _bool("flow_logs", "NSG flow logs", False),
        _bool("traffic_analytics", "Traffic Analytics", False),
        _num("retention_days", "Flow-log retention (days)", 30, 1, 365),
    ],
    "ddos-protection": [
        _sel("tier", "Tier", ["IP Protection", "Network Protection"]),
    ],
    "route-server": [
        _bool("branch_to_branch", "Branch-to-branch traffic", False),
    ],
    "public-ip-address": [
        _sel("sku", "SKU", ["Standard", "Basic"]),
        _sel("allocation", "Allocation", ["Static", "Dynamic"]),
        _sel("tier", "Tier", ["Regional", "Global"]),
        _sel("ip_version", "IP version", ["IPv4", "IPv6"]),
    ],
    "virtual-network-manager": [
        _sel("connectivity_topology", "Topology", ["Hub and spoke", "Mesh"]),
        _bool("security_admin_rules", "Security admin rules", False),
    ],
    # --- Compute / apps -------------------------------------------------------
    "api-management": [
        _sel("tier", "Tier", ["Developer", "Basic v2", "Standard v2", "Premium"]),
        _sel("vnet_mode", "VNet mode", ["None", "External", "Internal"]),
        _public(), _identity(),
    ],
    "app-service": [
        _sel("plan_sku", "App Service plan", ["B1", "S1", "P1v3", "P2v3"]),
        _sel("runtime", "Runtime stack",
             [".NET", "Node.js", "Python", "Java", "PHP"]),
        _num("instance_count", "Instances", 1, 1, 30),
        _https_only(), _public(),
        _bool("vnet_integration", "VNet integration", False),
        _identity(), _zone_redundant(),
        _bool("always_on", "Always On", False),
        _bool("deployment_slot", "Deployment slot (staging)", False),
        _num("slot_traffic_pct", "Traffic to slot (%)", 0, 0, 100),
        _text("health_check_path", "Health check path", "/health", "/health"),
        *_site(),
    ],
    "functions": [
        _sel("hosting_plan", "Hosting plan",
             ["Consumption", "Flex Consumption", "Premium", "Dedicated"]),
        _sel("runtime", "Runtime stack",
             [".NET", "Node.js", "Python", "Java", "PowerShell"]),
        _https_only(), _public(),
        _bool("vnet_integration", "VNet integration", False),
        _identity(), *_site(),
    ],
    "kubernetes-service-aks": [
        _num("node_count", "Node count", 3, 1, 100),
        _sel("node_vm_size", "Node VM size",
             ["Standard_D2s_v5", "Standard_D4s_v5", "Standard_E4s_v5"]),
        _sel("network_plugin", "Network plugin",
             ["Azure CNI", "Azure CNI Overlay", "kubenet"]),
        _sel("network_policy", "Network policy", ["None", "Azure", "Calico"]),
        _bool("private_cluster", "Private cluster", False),
        _bool("multi_az_nodes", "Nodes across AZs", False),
        _sel("ingress", "Ingress inside cluster",
             ["NGINX ingress", "Application Gateway Ingress",
              "Azure Load Balancer", "None"]),
        _sel("service_type", "Service type",
             ["ClusterIP", "LoadBalancer", "NodePort"]),
        _num("replicas", "Pod replicas", 3, 1, 50),
        _bool("readiness_probe", "Readiness probe", True),
        _bool("hpa", "Horizontal Pod Autoscaler", False),
        _identity(), *_site(),
    ],
    "virtual-machines": [
        _sel("size", "VM size",
             ["Standard_D2s_v5", "Standard_D4s_v5", "Standard_B2s",
              "Standard_E4s_v5"]),
        _sel("os", "OS", ["Linux", "Windows"]),
        _bool("public_ip", "Public IP attached", False),
        _bool("accelerated_networking", "Accelerated networking", False),
        _sel("disk_type", "OS disk", ["Premium SSD", "Standard SSD", "Standard HDD"]),
        _web_server(),
        _num("app_port", "App port inside VM", 80, 1, 65535),
        _text("health_probe_path", "Health probe path", "/health", "/health"),
        _identity(), *_site(),
    ],
    "virtual-machine-scale-sets": [
        _sel("size", "VM size",
             ["Standard_D2s_v5", "Standard_D4s_v5", "Standard_B2s"]),
        _num("instance_count", "Instances", 2, 1, 100),
        _sel("orchestration", "Orchestration", ["Uniform", "Flexible"]),
        _bool("zone_balance", "Zone balance", False),
        _bool("autoscale", "Autoscale", False),
        _web_server(),
        _num("app_port", "App port inside VM", 80, 1, 65535),
        _identity(), *_site(),
    ],
    "container-apps": [
        _sel("workload_profile", "Workload profile", ["Consumption", "Dedicated"]),
        _sel("ingress", "Ingress", ["External", "Internal", "Disabled"]),
        _num("min_replicas", "Min replicas", 1, 0, 30),
        _num("max_replicas", "Max replicas", 10, 1, 30),
        _bool("vnet_integration", "VNet integration", False),
        _num("target_port", "Target port", 80, 1, 65535),
        _identity(), *_site(),
    ],
    "container-instances": [
        _sel("os", "OS", ["Linux", "Windows"]),
        _sel("restart_policy", "Restart policy", ["Always", "OnFailure", "Never"]),
        _bool("public_ip", "Public IP", False),
        _num("cpu", "vCPU", 1, 1, 16),
        _num("memory_gb", "Memory (GB)", 2, 1, 64),
    ],
    # --- Data -----------------------------------------------------------------
    "sql-database": [
        _sel("tier", "Tier", ["S0", "General Purpose", "Business Critical"]),
        _public(), _zone_redundant(),
        _sel("backup_redundancy", "Backup redundancy", ["LRS", "ZRS", "GRS"]),
        _sel("min_tls", "Min TLS", ["1.2", "1.0"]),
        _bool("entra_auth_only", "Entra-only auth", False),
    ],
    "cosmos-db": [
        _sel("api", "API", ["NoSQL", "MongoDB", "Cassandra", "Gremlin", "Table"]),
        _sel("consistency", "Consistency",
             ["Session", "Strong", "Bounded staleness", "Eventual"]),
        _bool("multi_region_write", "Multi-region writes", False),
        _public(),
        _sel("backup_mode", "Backup mode", ["Periodic", "Continuous"]),
    ],
    "database-for-postgresql": [
        _sel("tier", "Tier", ["Burstable B1MS", "General Purpose", "Memory Optimized"]),
        _sel("ha_mode", "High availability",
             ["Disabled", "Same-zone", "Zone-redundant"]),
        _public(),
        _sel("backup_redundancy", "Backup redundancy", ["LRS", "GRS"]),
    ],
    "database-for-mysql": [
        _sel("tier", "Tier", ["Burstable B1MS", "General Purpose", "Business Critical"]),
        _sel("ha_mode", "High availability",
             ["Disabled", "Same-zone", "Zone-redundant"]),
        _public(),
        _sel("backup_redundancy", "Backup redundancy", ["LRS", "GRS"]),
    ],
    "blob-storage": [
        _sel("redundancy", "Redundancy", ["LRS", "ZRS", "GRS", "GZRS", "RA-GRS"]),
        _public(), _https_only(),
        _bool("soft_delete", "Blob soft delete", False),
        _sel("min_tls", "Min TLS", ["1.2", "1.0"]),
        _bool("allow_blob_public_access", "Allow anonymous blob access", False),
    ],
    "files": [
        _sel("redundancy", "Redundancy", ["LRS", "ZRS", "GRS", "GZRS"]),
        _public(), _https_only(),
        _bool("soft_delete", "Share soft delete", False),
        _sel("protocol", "Protocol", ["SMB", "NFS"]),
    ],
    "managed-redis": [
        _sel("tier", "Tier", ["Balanced B0", "Balanced B3", "Memory Optimized"]),
        _public(),
        _bool("clustering", "Clustering", False),
        _bool("entra_auth", "Entra auth", False),
    ],
    "key-vault": [
        _sel("sku", "SKU", ["Standard", "Premium"]),
        _public(),
        _sel("permission_model", "Permission model", ["RBAC", "Access policy"]),
        _bool("soft_delete", "Soft delete", True),
        _bool("purge_protection", "Purge protection", False),
    ],
    # --- Messaging --------------------------------------------------------------
    "service-bus": [
        _sel("tier", "Tier", ["Basic", "Standard", "Premium"]),
        _zone_redundant(), _public(), _identity(),
    ],
    "event-hubs": [
        _sel("tier", "Tier", ["Basic", "Standard", "Premium", "Dedicated"]),
        _num("throughput_units", "Throughput units", 1, 1, 40),
        _public(), _identity(),
    ],
    "event-grid": [
        _public(), _identity(),
        _bool("local_auth_disabled", "Disable local auth", False),
    ],
    # --- Ops / security / governance -------------------------------------------
    "monitor-logs": [
        _num("retention_days", "Retention (days)", 30, 30, 730),
        _sel("ingestion_mode", "Ingestion", ["Analytics", "Basic", "Auxiliary"]),
    ],
    "monitor-application-insights": [
        _sel("sampling", "Sampling", ["Adaptive", "Fixed", "Off"]),
        _num("retention_days", "Retention (days)", 90, 30, 730),
    ],
    "backup": [
        _sel("redundancy", "Storage redundancy", ["GRS", "LRS", "ZRS"]),
        _bool("soft_delete", "Soft delete", True),
        _bool("immutability", "Immutable vault", False),
        _bool("cross_region_restore", "Cross-region restore", False),
    ],
    "site-recovery": [
        _text("target_region", "Target region", "", "southeastasia"),
        _bool("test_failover_network", "Test failover network", False),
    ],
    "ms-entra-id": [
        _sel("license_tier", "License tier", ["Free", "P1", "P2"]),
        _bool("conditional_access", "Conditional Access", False),
        _bool("mfa_enforced", "MFA enforced", False),
    ],
    "ms-defender-for-cloud": [
        _sel("plan", "Plan", ["Free", "Defender CSPM", "Servers P1", "Servers P2"]),
        _bool("auto_provisioning", "Auto-provisioning", False),
    ],
    "policy": [
        _sel("effect", "Policy effect",
             ["Audit", "Deny", "DeployIfNotExists", "Disabled"]),
        _sel("scope", "Assignment scope",
             ["Management group", "Subscription", "Resource group"]),
    ],
    "container-registry": [
        _sel("sku", "SKU", ["Basic", "Standard", "Premium"]),
        _public(), _zone_redundant(),
        _bool("admin_user", "Admin user enabled", False),
        _bool("geo_replication", "Geo-replication (Premium)", False),
    ],
}


def schema_for(service_id: str) -> list[dict]:
    return SCHEMAS.get(service_id, [])


def defaults(service_id: str) -> dict:
    return {f["key"]: f["default"] for f in schema_for(service_id)}


def clean_config(service_id: str, config) -> dict:
    """Validate + normalise one node's config. Raises ValueError on bad input.

    Only non-default values are kept, so saved projects stay compact and a
    future default change does not silently rewrite old designs.
    """
    if config is None:
        return {}
    if not isinstance(config, dict):
        raise ValueError("config must be an object")
    fields = {f["key"]: f for f in schema_for(service_id)}
    out = {}
    for key, value in config.items():
        f = fields.get(key)
        if f is None:
            raise ValueError(f"unknown config key '{key}' for {service_id}")
        if f["type"] == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true/false")
            v = value
        elif f["type"] == "select":
            if value not in f["options"]:
                raise ValueError(f"{key} must be one of {f['options']}")
            v = value
        elif f["type"] == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} must be a number")
            v = int(value) if float(value).is_integer() else float(value)
            if not (f["min"] <= v <= f["max"]):
                raise ValueError(f"{key} must be {f['min']}–{f['max']}")
        else:  # text
            if not isinstance(value, str):
                raise ValueError(f"{key} must be text")
            v = value.strip()[: f.get("max_length", 64)]
            if key in ("address_space", "subnet_prefix") and v:
                try:
                    ipaddress.ip_network(v, strict=False)
                except ValueError:
                    raise ValueError(f"{key} must be a CIDR like 10.0.0.0/16")
        if v != f["default"]:
            out[key] = v
    # Cross-field sanity that is cheap and unambiguous.
    if service_id == "application-gateway-v2":
        merged = {**defaults(service_id), **out}
        if merged["min_capacity"] > merged["max_capacity"]:
            raise ValueError("min_capacity cannot exceed max_capacity")
    if service_id == "container-apps":
        merged = {**defaults(service_id), **out}
        if merged["min_replicas"] > merged["max_replicas"]:
            raise ValueError("min_replicas cannot exceed max_replicas")
    if service_id == "virtual-network":
        merged = {**defaults(service_id), **out}
        if merged["address_space"] and merged["subnet_prefix"]:
            net = ipaddress.ip_network(merged["address_space"], strict=False)
            sub = ipaddress.ip_network(merged["subnet_prefix"], strict=False)
            if not sub.subnet_of(net):
                raise ValueError("subnet_prefix must be inside address_space")
    return out


def effective(service_id: str, config) -> dict:
    """Defaults merged with the node's stored (non-default) config."""
    return {**defaults(service_id), **(config or {})}


def schemas_payload(catalog) -> dict:
    """API payload: schema per playable service + provenance."""
    return {
        "checked_at": CHECKED_AT,
        "note": "Educational model of real Azure settings; defaults are "
                "simulation-neutral (inherit = global control). "
                "Not a deployment template.",
        "schemas": {s["id"]: schema_for(s["id"]) for s in catalog
                    if s["depth"] == "playable"},
    }


def config_findings(nodes, by_id) -> list[dict]:
    """Validate-design findings derived from per-resource config only."""
    findings, vnets = [], []
    for n in nodes or []:
        svc = by_id.get(n.get("service"))
        if not svc:
            continue
        raw = n.get("config") or {}
        try:
            raw = clean_config(svc["id"], raw)
        except ValueError as e:
            findings.append({"severity": "high",
                             "msg": f"{svc['name']} config invalid: {e}"})
            continue
        cfg = effective(svc["id"], raw)
        name = svc["name"]
        if raw.get("public_network_access") == "Enabled" and svc["role"] in ("data", "compute"):
            findings.append({"severity": "warn",
                             "msg": f"{name}: public network access Enabled — prefer Disabled + Private Endpoint"})
        if raw.get("https_only") is False:
            findings.append({"severity": "warn", "msg": f"{name}: HTTPS only is off"})
        if raw.get("waf_mode") in ("Off", "Detection"):
            findings.append({"severity": "warn",
                             "msg": f"{name}: WAF {raw['waf_mode']} — Detection logs, only Prevention blocks"})
        if cfg.get("sku") == "Standard_v2" and svc["id"] == "application-gateway-v2" \
                and raw.get("waf_mode") == "Prevention":
            findings.append({"severity": "high",
                             "msg": "App Gateway Standard_v2 has no WAF — use WAF_v2 for Prevention mode"})
        if raw.get("managed_identity") == "Off" and svc["role"] == "compute":
            findings.append({"severity": "warn",
                             "msg": f"{name}: managed identity Off — secrets likely in config"})
        if raw.get("public_ip") and svc["id"] in ("virtual-machines", "container-instances"):
            findings.append({"severity": "warn",
                             "msg": f"{name}: public IP attached — prefer private + Bastion/NAT"})
        if raw.get("zone_redundant") == "Disabled":
            findings.append({"severity": "warn",
                             "msg": f"{name}: zone redundancy Disabled — single-AZ failure risk"})
        if svc["id"] == "virtual-network" and cfg.get("address_space"):
            vnets.append((name, cfg["address_space"]))
        if svc["id"] == "app-service" and raw.get("public_network_access") == "Disabled" \
                and not raw.get("vnet_integration"):
            findings.append({"severity": "high",
                             "msg": "App Service public access Disabled without VNet integration — check private path"})
        if svc["id"] == "key-vault" and raw.get("purge_protection") is False:
            findings.append({"severity": "info",
                             "msg": "Key Vault purge protection off — deleted vault can be purged"})
        if svc["id"] == "container-registry" and raw.get("admin_user"):
            findings.append({"severity": "warn",
                             "msg": "Container Registry admin user enabled — prefer Entra/RBAC pull"})
        if cfg.get("web_server") == "None — no web server":
            findings.append({"severity": "high",
                             "msg": f"{name}: no web server inside — entry health probe fails (502 in model)"})
        if svc["id"] == "kubernetes-service-aks" and cfg.get("ingress") == "None" \
                and cfg.get("service_type") == "ClusterIP":
            findings.append({"severity": "high",
                             "msg": "AKS: no ingress + ClusterIP service — pods unreachable from entry (502 in model)"})
        if svc["id"] == "kubernetes-service-aks" and cfg.get("replicas") == 1:
            findings.append({"severity": "warn",
                             "msg": "AKS: 1 pod replica — pod/node loss = downtime until reschedule"})
        if svc["id"] == "app-service" and cfg.get("slot_traffic_pct"):
            findings.append({"severity": "info",
                             "msg": f"App Service: {cfg['slot_traffic_pct']}% of traffic routed to deployment slot"})
        if svc["id"] == "app-service" and not str(cfg.get("health_check_path", "")).startswith("/"):
            findings.append({"severity": "warn",
                             "msg": "App Service health check path should start with /"})
        if svc["id"] == "blob-storage" and raw.get("allow_blob_public_access"):
            findings.append({"severity": "high",
                             "msg": "Blob anonymous public access allowed — containers can be exposed"})
    for i, (n1, a) in enumerate(vnets):
        for n2, b in vnets[i + 1:]:
            try:
                if ipaddress.ip_network(a, strict=False).overlaps(
                        ipaddress.ip_network(b, strict=False)):
                    findings.append({"severity": "high",
                                     "msg": f"VNet address spaces overlap: {a} vs {b} — peering will fail"})
            except ValueError:
                pass
    return findings
