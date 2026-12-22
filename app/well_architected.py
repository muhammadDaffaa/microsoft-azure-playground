"""Azure Well-Architected Framework (WAF) five-pillar scoring.

The five pillars and their concerns are Microsoft's (Learn, checked
2026-12-22). The checks/scores below are this Playground's deterministic
educational rubric over the modelled design only — NOT an official
Microsoft score. Anything the model cannot see (budgets, utilisation,
load-test results, SLOs...) is reported as MISSING evidence, never scored
as if known. Runtime is pure Python: 0-token, no network.
"""
from __future__ import annotations

CHECKED_AT = "2026-12-22"
SOURCE_URL = "https://learn.microsoft.com/en-us/azure/well-architected/pillars"
FOCUS_VALUES = ("balanced", "reliability", "security", "cost-optimization",
                "operational-excellence", "performance-efficiency")

PILLARS = [
    {"id": "reliability", "name": "Reliability", "icon": "🧱",
     "focus": "Resiliency, availability, recovery"},
    {"id": "security", "name": "Security", "icon": "🛡",
     "focus": "Data protection, threat detection, mitigation"},
    {"id": "cost-optimization", "name": "Cost Optimization", "icon": "💲",
     "focus": "Cost modeling, budgets, reduce waste"},
    {"id": "operational-excellence", "name": "Operational Excellence",
     "icon": "⚙", "focus": "Holistic observability, DevOps practices"},
    {"id": "performance-efficiency", "name": "Performance Efficiency",
     "icon": "🚀", "focus": "Scalability, load testing"},
]


def _check(cid, label, passed, evidence, gap):
    return {"id": cid, "label": label, "passed": bool(passed),
            "evidence": evidence if passed else None,
            "gap": None if passed else gap}


def score_design(nodes, controls, by_id, focus="balanced", setup=None):
    """Score a modelled design against the five WAF pillars.

    nodes: [{service, az, config?, name?, resource_group_id?}]
    controls: global toggles (waf = Azure Web Application Firewall product,
    private_endpoint, managed_identity, ddos, backup, ...).
    focus: one pillar id (weighted x2 in the overall) or "balanced".
    """
    if focus not in FOCUS_VALUES:
        focus = "balanced"
    controls = controls or {}
    rows = []
    for n in nodes or []:
        svc = by_id.get(n.get("service"))
        if svc:
            rows.append((svc, n, n.get("config") or {}))
    services = {svc["id"] for svc, _, _ in rows}
    roles = {}
    for svc, n, cfg in rows:
        roles.setdefault(svc["role"], []).append((svc, n, cfg))

    def cfg_any(key, values):
        return any(cfg.get(key) in values for _, _, cfg in rows)

    def tier_resilient(role):
        items = roles.get(role, [])
        if not items:
            return False
        azs = {n.get("az", 0) for _, n, _ in items if n.get("az", 0) in (1, 2, 3)}
        return len(azs) >= 2 or any(
            svc["az_model"].startswith("nonregional")
            or "zone-redundant" in svc["az_model"]
            or cfg.get("zone_redundant") == "Enabled"
            or cfg.get("ha_mode") == "Zone-redundant"
            for svc, _, cfg in items)

    # --- Reliability -------------------------------------------------------
    rel = [
        _check("workload-tiers", "Entry + compute + data tiers present",
               all(r in roles for r in ("entry", "compute", "data")),
               "Entry, compute and data tiers are all modelled.",
               "Add the missing entry/compute/data tier before judging reliability."),
        _check("az-spread", "Tiers survive one AZ failure",
               bool(rows) and all(tier_resilient(r) for r in
                                  ("entry", "compute", "data") if r in roles),
               "Each modelled tier is multi-AZ, zone-redundant or global.",
               "Spread zonal tiers across AZs or pick zone-redundant services."),
        _check("backup-recovery", "Backup / recovery modelled",
               bool(controls.get("backup")) or bool(
                   services & {"backup", "site-recovery"}),
               "Backup control or Backup/Site Recovery resource present.",
               "Enable Backup or add Backup / Site Recovery and test restore."),
        _check("data-redundancy", "Data redundancy beyond single copy",
               cfg_any("backup_redundancy", ("ZRS", "GRS"))
               or cfg_any("redundancy", ("ZRS", "GRS", "GZRS", "RA-GRS"))
               or cfg_any("zone_redundant", ("Enabled",))
               or cfg_any("ha_mode", ("Zone-redundant",))
               or any(cfg.get("multi_region_write") for _, _, cfg in rows),
               "A data resource is configured ZRS/GRS/zone-redundant/HA.",
               "Set data backup/storage redundancy to ZRS or GRS (or zone-redundant HA)."),
    ]

    # --- Security ----------------------------------------------------------
    entry_cfg = [cfg for svc, _, cfg in rows
                 if svc["id"] in ("front-door", "application-gateway-v2")]
    web_fw = bool(controls.get("waf")) or any(
        cfg.get("waf_mode") == "Prevention" for cfg in entry_cfg)
    risky = [svc["name"] for svc, _, cfg in rows
             if cfg.get("allow_blob_public_access") or cfg.get("admin_user")
             or cfg.get("https_only") is False
             or (cfg.get("public_ip") and svc["id"] in
                 ("virtual-machines", "container-instances"))]
    sec = [
        _check("web-firewall", "Azure Web Application Firewall in Prevention",
               web_fw,
               "Web Application Firewall Prevention is on at the entry tier.",
               "Turn on the Web Firewall control or set entry WAF mode to Prevention (Detection only logs)."),
        _check("private-data", "Data path is private",
               bool(controls.get("private_endpoint"))
               or ("private-link-service" in services)
               or (bool(roles.get("data")) and all(
                   cfg.get("public_network_access") == "Disabled"
                   for _, _, cfg in roles["data"])),
               "Private Endpoint / Private Link modelled or data public access Disabled.",
               "Add Private Endpoint and disable public network access on data."),
        _check("managed-identity", "Managed identity instead of secrets",
               bool(controls.get("managed_identity"))
               or cfg_any("managed_identity",
                          ("System-assigned", "User-assigned")),
               "Managed Identity control or per-resource identity is on.",
               "Enable Managed Identity so apps stop carrying secrets."),
        _check("governance-secrets", "Identity / policy / secrets guardrails",
               bool(services & {"ms-entra-id", "policy",
                                "ms-defender-for-cloud", "key-vault"}),
               "Entra ID, Policy, Defender or Key Vault is in the design.",
               "Add Entra ID / Azure Policy / Defender / Key Vault guardrails."),
        _check("ddos", "DDoS protection for public entry",
               bool(controls.get("ddos")) or "ddos-protection" in services
               or "entry" not in roles,
               "DDoS control/resource present (or no public entry modelled).",
               "Enable DDoS protection for the public entry tier."),
        _check("no-risky-config", "No explicitly risky config",
               not risky,
               "No anonymous blob, admin user, HTTPS-off or public-IP VM config.",
               f"Fix risky config on: {', '.join(sorted(set(risky)))}."),
    ]

    # --- Cost Optimization ---------------------------------------------------
    premium = [svc["name"] for svc, _, cfg in rows
               if cfg.get("plan_sku") == "P2v3"
               or cfg.get("tier") in ("Business Critical", "Dedicated",
                                      "Memory Optimized", "Premium")
               or cfg.get("sku") == "Premium"]
    elastic = any(
        cfg.get("hosting_plan") in ("Consumption", "Flex Consumption")
        or cfg.get("workload_profile") == "Consumption"
        or cfg.get("min_replicas") == 0
        or cfg.get("autoscale") is True
        or (svc["id"] == "application-gateway-v2"
            and cfg.get("min_capacity") == 0)
        for svc, _, cfg in rows)
    cost = [
        _check("elastic-scale", "Elastic / consumption scaling modelled",
               elastic,
               "Consumption plan, scale-to-zero or autoscale is configured.",
               "Use consumption/autoscale or scale-to-zero where demand varies."),
        _check("no-premium-by-default", "No premium tier without review",
               not premium,
               "No premium/business-critical tier is selected.",
               f"Justify or downsize premium tiers: {', '.join(sorted(set(premium)))}."),
        _check("governance", "Governance present for cost control",
               "policy" in services,
               "Azure Policy is modelled (budgets/tags still MISSING).",
               "Add Azure Policy; then set budgets/tags in real Azure (MISSING here)."),
        _check("right-sized-instances", "Instance counts stay lean",
               bool(rows) and all(
                   (cfg.get("instance_count") or 1) <= 4
                   and (cfg.get("node_count") or 1) <= 6
                   for _, _, cfg in rows),
               "No modelled instance/node count looks oversized for a lab design.",
               "Review large instance/node counts against real demand."),
    ]

    # --- Operational Excellence ---------------------------------------------
    named = bool(rows) and all(n.get("name") and n.get("resource_group_id")
                               for _, n, _ in rows)
    ops = [
        _check("observability", "Monitoring / observability present",
               bool(services & {"monitor-logs",
                                "monitor-application-insights",
                                "network-watcher"}),
               "Monitor Logs, Application Insights or Network Watcher present.",
               "Add Azure Monitor / Application Insights / Network Watcher."),
        _check("governance-ops", "Policy / Defender guardrails",
               bool(services & {"policy", "ms-defender-for-cloud"}),
               "Azure Policy or Defender for Cloud is modelled.",
               "Add Azure Policy and/or Defender for Cloud."),
        _check("recovery-ops", "Backup / recovery operations",
               bool(controls.get("backup")) or bool(
                   services & {"backup", "site-recovery"}),
               "Backup/recovery is modelled for operations.",
               "Model backup + restore drills, not just backup existence."),
        _check("landing-zone-structure", "Landing Zone structure in place",
               bool(setup) or named,
               "MG › Subscription › RG setup or named resources in RGs.",
               "Run ① Setup (MG › Subscription › RG › Region) and name resources."),
    ]

    # --- Performance Efficiency ----------------------------------------------
    compute = roles.get("compute", [])
    scales = (len(compute) >= 2
              or any((cfg.get("instance_count") or 1) > 1
                     or (cfg.get("node_count") or 1) > 1
                     or cfg.get("autoscale") is True
                     or (cfg.get("max_replicas") or 1) > (cfg.get("min_replicas") or 1)
                     for _, _, cfg in rows))
    perf = [
        _check("global-entry", "Global / managed entry point",
               bool(services & {"front-door", "traffic-manager"})
               or "entry" in roles,
               "Front Door, Traffic Manager or a managed entry tier is present.",
               "Add Front Door / Traffic Manager or a managed entry tier."),
        _check("horizontal-scale", "Horizontal scale headroom",
               scales,
               "Multiple compute nodes or scale-out config is modelled.",
               "Scale compute out (instances/replicas/autoscale), not only up."),
        _check("cache", "Cache layer for hot data",
               "managed-redis" in services,
               "Managed Redis cache is in the design.",
               "Consider Managed Redis for hot, repeated reads."),
        _check("az-locality", "Compute spread across AZs",
               tier_resilient("compute"),
               "Compute is multi-AZ / zone-redundant.",
               "Spread compute across AZs for capacity + failure headroom."),
    ]

    checks = {"reliability": rel, "security": sec,
              "cost-optimization": cost, "operational-excellence": ops,
              "performance-efficiency": perf}
    pillars, weighted, weights = [], 0.0, 0.0
    for meta in PILLARS:
        items = checks[meta["id"]]
        passed = sum(1 for c in items if c["passed"])
        score = round(100 * passed / len(items)) if items else None
        weight = 2 if focus == meta["id"] else 1
        if score is not None:
            weighted += score * weight
            weights += weight
        pillars.append({**meta, "score": score, "passed": passed,
                        "total": len(items), "weight": weight,
                        "checks": items,
                        "gaps": [c["gap"] for c in items if not c["passed"]]})
    return {
        "framework": "Azure Well-Architected Framework",
        "focus": focus,
        "overall": round(weighted / weights) if weights else None,
        "pillars": pillars,
        "source_url": SOURCE_URL,
        "checked_at": CHECKED_AT,
        "note": ("Playground rubric over the modelled design only — not an "
                 "official Microsoft score. Budgets, utilisation, SLOs and "
                 "load-test results are MISSING evidence."),
    }
