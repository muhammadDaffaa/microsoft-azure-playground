"""Deterministic dynamic simulation engine for Microsoft Azure Playground.

Model first: plain serialisable state in, event log out. No I/O, no clock,
no randomness beyond the recorded seed. Animation and text twin are views
over the same log, so they cannot drift.

Educational model only: behaviour is derived from docs-validated catalog
metadata (role + AZ model) and declared controls. Anything not documented
stays MISSING / catalog-only and never enters the canvas.
"""
from __future__ import annotations

import copy
import html as _html
import math
import re

from app.resource_config import clean_config, effective as effective_config

TIER_ORDER = ["entry", "security", "network", "compute", "messaging", "data", "ops"]
REQUIRED_TIERS = ("entry", "compute", "data")

CONTROLS = {
    "waf": "Azure WAF (AWAF) on entry (Prevention mode assumed)",
    "private_endpoint": "Private Endpoint for data",
    "private_dns_linked": "Private DNS zone linked to VNet",
    "managed_identity": "Managed Identity (no secrets in config)",
    "ddos": "DDoS Protection plan",
    "backup": "Backup / soft-delete on data",
}

# Attack classes are data: path tiers, blocking control, block tier index.
ATTACKS = {
    "ddos": {
        "label": "DDoS flood → entry", "path": ["entry"], "control": "ddos", "block_at": 0,
        "blocked": "DDoS Protection mitigates the flood at the entry tier (educational model).",
        "impact": "Entry saturated — no DDoS plan; latency/availability impacted.",
    },
    "sqli": {
        "label": "SQL injection / XSS → app → data", "path": ["entry", "compute", "data"],
        "control": "waf", "block_at": 0,
        "blocked": "Azure WAF (AWAF) in Prevention mode blocks the injection payload at entry.",
        "impact": "Payload reaches app/data — injection risk (AWAF is a layer, also parameterize queries).",
    },
    "credential": {
        "label": "Stolen secret / credential abuse", "path": ["compute", "data"],
        "control": "managed_identity", "block_at": 0,
        "blocked": "Managed Identity: no static secret to steal; token is scoped and short-lived.",
        "impact": "Static secret in config stolen → attacker reuses it against the data tier.",
    },
    "exfil": {
        "label": "Data exfiltration from data tier", "path": ["data", "entry"],
        "control": "private_endpoint", "block_at": 0,
        "blocked": "Private Endpoint removes the public data path in this model; exfil route blocked.",
        "impact": "Public data endpoint reachable → exfiltration path open in this model.",
    },
    "ransomware": {
        "label": "Ransomware / destructive delete", "path": ["compute", "data"],
        "control": "backup", "block_at": 1,
        "blocked": "Backup / soft-delete: a restore point survives; blast radius contained.",
        "impact": "Data deleted/encrypted with no restore point — recovery MISSING.",
    },
}


def _zone_of(node):
    """Accept scenario zone ('az2'/'global') or canvas az (0..3)."""
    z = node.get("zone", node.get("az", 0))
    if isinstance(z, str):
        if z in ("global", "nonregional", "az0"):
            return 0
        return int(z.replace("az", ""))
    return int(z or 0)


def normalize_state(nodes, controls=None, down_zones=(), seed=42):
    """Canvas/scenario nodes -> canonical serialisable state."""
    out = []
    for i, n in enumerate(nodes or []):
        out.append({
            "id": str(n.get("id") or n.get("uid") or f"n{i+1}"),
            "service": n.get("service"),
            "az": _zone_of(n),
            "tier": n.get("tier"),
            "name": str(n.get("name") or "")[:80],
            "down": bool(n.get("down")),
            "config": clean_config(n.get("service"), n.get("config") or {}),
        })
    ctl = {k: bool((controls or {}).get(k, False)) for k in CONTROLS}
    if not controls or "private_dns_linked" not in controls:
        ctl["private_dns_linked"] = True  # legacy designs predate this toggle
    return {"nodes": out, "controls": ctl,
            "down_zones": sorted({int(z) for z in down_zones}), "seed": seed}


def node_status(node, svc, down_zones):
    """up | degraded (zone-redundant survives) | down | unknown."""
    if not svc:
        return "unknown"
    if node.get("down"):
        return "down"  # explicit per-resource downtime simulation
    if node["az"] == 0 or node["az"] not in down_zones:
        return "up"
    cfg = node.get("config") or {}
    if cfg.get("multi_az_nodes") or cfg.get("zone_balance"):
        return "degraded"  # AKS nodes / VMSS instances spread across AZs
    zr = (node.get("config") or {}).get("zone_redundant")
    if zr == "Enabled":
        return "degraded"
    if zr == "Disabled":
        return "down"
    model = svc.get("az_model", "")
    if model == "zone-redundant":
        return "degraded"  # replicated across zones; survives one zone loss
    return "down"  # zonal instance pinned to the failed zone


def enrich(state, catalog):
    nodes = []
    for n in state["nodes"]:
        svc = catalog.get(n["service"])
        nodes.append({**n,
                      "name": n.get("name") or (svc["name"] if svc else f"Unknown ({n['service']})"),
                      "tier": n.get("tier") or (svc["role"] if svc else "unknown"),
                      "az_model": svc["az_model"] if svc else "MISSING",
                      "config": n.get("config") or {},
                      "effective_config": effective_config(n["service"], n.get("config")),
                      "status": node_status(n, svc, state["down_zones"])})
    return nodes


def _live_by_tier(nodes):
    live = {}
    for n in nodes:
        if n["status"] in ("up", "degraded"):
            live.setdefault(n["tier"], []).append(n)
    return live


def _entry(step, kind, message, node=None, status=None, rule=None):
    e = {"step": step, "kind": kind, "message": message}
    if node:
        e.update({"node_id": node["id"], "service": node["service"],
                  "name": node["name"], "tier": node["tier"], "az": node["az"]})
    if status:
        e["status"] = status
    if rule:
        e["rule"] = rule
    return e


# --- Inner workload model (VM / App Service / AKS ...) -----------------------
# Educational model: units = instances/pods/VMs inside the resource. Capacity
# after AZ loss is a labelled model estimate, not an Azure SLA figure.
def inner_units(node):
    """{unit,total,healthy,detail} for a compute node, else None."""
    cfg = node.get("effective_config") or {}
    svc = node["service"]
    if svc == "app-service":
        total, unit = int(cfg.get("instance_count") or 1), "instances"
        detail = f"plan {cfg.get('plan_sku')} · {cfg.get('runtime')}"
        if cfg.get("deployment_slot"):
            detail += f" · staging slot ({cfg.get('slot_traffic_pct', 0)}% traffic)"
    elif svc == "kubernetes-service-aks":
        total, unit = int(cfg.get("replicas") or 3), "pods"
        detail = (f"{cfg.get('node_count')} nodes · {cfg.get('ingress')} · "
                  f"Service {cfg.get('service_type')}")
    elif svc == "virtual-machines":
        total, unit = 1, "VM"
        detail = f"{cfg.get('os')} · {cfg.get('web_server')} :{cfg.get('app_port')}"
    elif svc == "virtual-machine-scale-sets":
        total, unit = int(cfg.get("instance_count") or 2), "VM instances"
        detail = f"{cfg.get('web_server')} :{cfg.get('app_port')}"
    elif svc == "container-apps":
        total, unit = int(cfg.get("min_replicas") or 1), "replicas"
        detail = f"ingress {cfg.get('ingress')} · port {cfg.get('target_port')}"
    elif svc == "functions":
        total, unit = 1, "function app"
        detail = f"{cfg.get('hosting_plan')} · {cfg.get('runtime')}"
    else:
        return None
    if node["status"] == "down":
        healthy = 0
    elif node["status"] == "degraded" and total > 1:
        healthy = max(1, total - math.ceil(total / 3))
    else:
        healthy = total
    return {"unit": unit, "total": total, "healthy": healthy, "detail": detail}


def serving_blocker(node):
    """Why a live compute node still cannot serve HTTP, or None."""
    cfg = node.get("effective_config") or {}
    if cfg.get("web_server") == "None — no web server":
        return "no web server inside — health probe fails"
    if node["service"] == "kubernetes-service-aks" and cfg.get("ingress") == "None" \
            and cfg.get("service_type") == "ClusterIP":
        return "no ingress + ClusterIP service — pods unreachable from entry"
    return None


def _slug(text):
    return re.sub(r"[^a-z0-9-]+", "-", str(text).lower()).strip("-") or "app"


def build_preview(nodes, log, broken, serving, rerouted_from):
    """Browser-style HTML preview of what a visitor gets (model page)."""
    route = [e["name"] for e in log if e["kind"] in ("hop", "reroute") and e.get("name")]
    blocker = serving_blocker(serving) if serving else None
    if serving and not broken:
        status, label = 200, "200 OK"
    elif blocker:
        status, label = 502, "502 Bad Gateway"
    else:
        status, label = 503, "503 Service Unavailable"
    cfg = (serving or {}).get("effective_config") or {}
    name = (serving or {}).get("name") or "No live compute"
    title = cfg.get("site_title") or (f"{name} is running" if status == 200
                                      else "Service unavailable")
    message = cfg.get("site_message") or (
        "Hello from Microsoft Azure Playground — this page is served by the "
        "compute resource in your design." if status == 200 else
        "The entry health probe found no healthy backend. "
        "Add a second compute resource or fix the inner config, then re-run Flow.")
    host = {"app-service": f"{_slug(name)}.azurewebsites.net",
            "functions": f"{_slug(name)}.azurewebsites.net",
            "kubernetes-service-aks": f"{_slug(name)}.aks.example",
            }.get((serving or {}).get("service"), f"{_slug(name)}.example")
    inner = inner_units(serving) if serving else None
    cap = (f"{inner['healthy']}/{inner['total']} {inner['unit']} healthy · {inner['detail']}"
           if inner else "no serving compute")
    slot = ""
    if serving and serving["service"] == "app-service" and cfg.get("slot_traffic_pct"):
        slot = (f"Traffic split: {100 - cfg['slot_traffic_pct']}% production / "
                f"{cfg['slot_traffic_pct']}% staging slot")
    reroute = (f"Downtime routing: {', '.join(rerouted_from)} unhealthy → "
               f"traffic rerouted to {name}" if rerouted_from else "")
    esc = _html.escape
    rows = "".join(f"<li>{esc(x)}</li>" for x in
                   [f"Served by: {name}", f"Capacity: {cap}", slot, reroute] if x)
    page = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{esc(title)}</title><style>"
        "body{font-family:system-ui,sans-serif;margin:0;background:#f4f8fd;color:#12233d}"
        "main{max-width:560px;margin:8vh auto;background:#fff;border-radius:16px;"
        "padding:28px;box-shadow:0 8px 30px rgba(14,34,56,.12)}"
        ".st{display:inline-block;padding:3px 10px;border-radius:99px;font-weight:800;"
        f"background:{'#e9f7f0' if status == 200 else '#fdecea'};"
        f"color:{'#0a7d4f' if status == 200 else '#c0392b'}}}"
        "h1{margin:14px 0 8px;font-size:26px}p{color:#5a6b80;line-height:1.5}"
        "ul{color:#33475e;line-height:1.7;padding-left:18px}"
        ".route{margin-top:16px;font-size:13px;color:#5a6b80}</style></head><body><main>"
        f"<span class='st'>{label}</span><h1>{esc(title)}</h1><p>{esc(message)}</p>"
        f"<ul>{rows}</ul>"
        f"<div class='route'>Route: {' → '.join(esc(r) for r in route) or '—'}"
        "<br>Model page — not a real Azure endpoint.</div>"
        "</main></body></html>")
    return {"status_code": status, "url": f"https://{host}/", "title": title,
            "served_by": name if serving else None, "capacity": cap,
            "route": route, "rerouted_from": rerouted_from, "html": page}


def simulate_flow(state, catalog):
    """Tier-order request flow. Returns (log, outcome)."""
    nodes = enrich(state, catalog)
    live = _live_by_tier(nodes)
    log, broken, degraded = [], [], []
    serving, rerouted_from = None, []
    step = 0
    for tier in TIER_ORDER:
        candidates = live.get(tier, [])
        if tier == "data" and candidates and state["controls"].get("private_endpoint") \
                and not state["controls"].get("private_dns_linked", True):
            step += 1
            broken.append(tier)
            log.append(_entry(step, "broken",
                              "Data FQDN resolves to the public endpoint — private DNS zone "
                              "is not linked to the querying VNet, so the private path is missed.",
                              candidates[0], "broken", "private-dns-link"))
            continue
        if tier == "compute" and candidates and all(
                (c.get("config") or {}).get("public_network_access") == "Disabled"
                and not (c.get("config") or {}).get("vnet_integration")
                and c["service"] in ("app-service", "functions")
                for c in candidates):
            step += 1
            broken.append(tier)
            log.append(_entry(step, "broken",
                              "Compute public network access is Disabled with no VNet "
                              "integration / private path configured — app unreachable "
                              "in this model.", candidates[0], "broken",
                              "public-access-disabled"))
            continue
        if tier == "compute" and candidates:
            ok = [c for c in candidates if not serving_blocker(c)]
            if not ok:
                step += 1
                broken.append(tier)
                serving = sorted(candidates, key=lambda x: x["id"])[0]
                log.append(_entry(step, "broken",
                                  f"{serving['name']} is up but cannot serve: "
                                  f"{serving_blocker(serving)} — visitor gets 502.",
                                  serving, "broken", "inner-serving"))
                continue
            candidates = ok
        if candidates:
            # Prefer a fully-up node, then lowest AZ: deterministic.
            node = sorted(candidates, key=lambda x: (x["status"] != "up", x["az"], x["id"]))[0]
            if tier == "compute":
                serving = node
                down_compute = [n for n in nodes if n["tier"] == "compute"
                                and n["status"] == "down"]
                if down_compute:
                    rerouted_from = [n["name"] for n in down_compute]
                    entry = (live.get("entry") or [None])[0]
                    step += 1
                    log.append(_entry(
                        step, "reroute",
                        f"Health probe marks {', '.join(rerouted_from)} unhealthy → "
                        f"{entry['name'] if entry else 'entry'} routes traffic to "
                        f"{node['name']} instead.",
                        node, "rerouted", "downtime-reroute"))
            step += 1
            if node["status"] == "degraded":
                degraded.append(tier)
            inner = inner_units(node) if tier == "compute" else None
            cap = (f" — serving via {inner['healthy']}/{inner['total']} "
                   f"{inner['unit']} ({inner['detail']})" if inner else "")
            log.append(_entry(step, "hop",
                              f"{node['name']} ({tier}, "
                              f"{'global' if node['az'] == 0 else 'AZ ' + str(node['az'])}) "
                              f"{'DEGRADED — zone-redundant, surviving zone loss' if node['status'] == 'degraded' else 'OK'}{cap}",
                              node, node["status"], "tier-flow"))
        elif tier in REQUIRED_TIERS:
            step += 1
            broken.append(tier)
            why = " (zone down)" if state["down_zones"] else ""
            log.append(_entry(step, "broken", f"No live {tier} tier{why} — flow breaks here.",
                              None, "broken", "required-tier"))
    if serving is None:
        serving = next((n for n in nodes if n["tier"] == "compute"), None)
    outcome = {"kind": "flow", "broken_tiers": broken, "degraded_tiers": degraded,
               "survives": not broken, "rerouted_from": rerouted_from,
               "served_by": serving["name"] if serving and not broken else None,
               "preview": build_preview(nodes, log, broken, serving, rerouted_from)}
    step += 1
    log.append(_entry(step, "outcome",
                      "Flow survives" + (" degraded." if degraded else ".") if not broken
                      else f"Flow broken at: {', '.join(broken)}.",
                      None, "survives" if not broken else "broken", "flow-outcome"))
    return log, outcome


def _attack_blocked(state, nodes, path, attack_id):
    """Per-resource config wins over the global control chip when set.

    Raw config only (non-default values), so unconfigured designs keep the
    exact global-control behaviour scenarios were graded with.
    """
    ctl = state["controls"]
    def cfg(node):
        return node.get("config") or {}
    if attack_id == "sqli":
        mode = cfg(path[0]).get("waf_mode")
        if mode == "Prevention":
            return True
        if mode in ("Off", "Detection"):
            return False
        return bool(ctl.get("waf"))
    if attack_id == "ddos":
        if any(n["service"] == "ddos-protection" for n in nodes):
            return True
        if any(cfg(n).get("ddos_protection_plan") for n in nodes):
            return True
        return bool(ctl.get("ddos"))
    if attack_id == "credential":
        ident = cfg(path[0]).get("managed_identity")
        if ident in ("System-assigned", "User-assigned"):
            return True
        if ident == "Off":
            return False
        return bool(ctl.get("managed_identity"))
    if attack_id == "exfil":
        access = cfg(path[0]).get("public_network_access")
        if access == "Disabled":
            return True
        if access == "Enabled":
            return False
        return bool(ctl.get("private_endpoint"))
    if attack_id == "ransomware":
        if cfg(path[-1]).get("soft_delete"):
            return True
        if any(n["service"] == "backup" and
               (cfg(n).get("soft_delete") or cfg(n).get("immutability"))
               for n in nodes):
            return True
        return bool(ctl.get("backup"))
    return bool(ctl.get(ATTACKS[attack_id]["control"]))


def simulate_attack(state, catalog, attack_id):
    """Educational attack path vs controls. Returns (log, outcome)."""
    atk = ATTACKS.get(attack_id)
    if not atk:
        raise ValueError(f"unknown attack: {attack_id}")
    nodes = enrich(state, catalog)
    live = _live_by_tier(nodes)
    path = []
    for tier in atk["path"]:
        if live.get(tier):
            path.append(sorted(live[tier], key=lambda x: (x["az"], x["id"]))[0])
    log, step = [], 0
    if not path:
        log.append(_entry(1, "outcome", "No live target tier in design — add entry/compute/data nodes first.",
                          None, "no-target", "attack-outcome"))
        return log, {"kind": "attack", "attack": attack_id, "blocked": False,
                     "impact": False, "blast_radius_tiers": 0}
    block_at = atk["block_at"] if _attack_blocked(state, nodes, path, attack_id) else -1
    blocked = False
    for i, node in enumerate(path):
        step += 1
        if i == block_at:
            blocked = True
            log.append(_entry(step, "blocked", f"BLOCKED at {node['name']}: {atk['blocked']}",
                              node, "blocked", f"control:{atk['control']}"))
            break
        log.append(_entry(step, "hit", f"Attack reaches {node['name']} ({node['tier']}).",
                          node, "hit", "attack-path"))
    step += 1
    if blocked:
        log.append(_entry(step, "outcome", "Attack blocked by control. Controls reduce risk, never guarantee.",
                          None, "blocked", "attack-outcome"))
    else:
        log.append(_entry(step, "outcome",
                          f"IMPACT: {atk['impact']} Blast radius: {len(path)} tier(s) reached.",
                          None, "impact", "attack-outcome"))
    return log, {"kind": "attack", "attack": attack_id, "blocked": blocked,
                 "impact": not blocked, "blast_radius_tiers": len(path) if not blocked else block_at}


def apply_injects(state, injects):
    """Return (new_state, inject_log, attack_ids). Pure."""
    state = copy.deepcopy(state)
    log, attacks = [], []
    for inj in injects or []:
        kind = inj.get("kind")
        if kind == "zone-down":
            zone = _zone_of({"zone": inj.get("zone")})
            if zone not in state["down_zones"]:
                state["down_zones"] = sorted(state["down_zones"] + [zone])
            log.append({"kind": "inject", "message": f"INJECT: Availability Zone {zone} goes down.",
                        "status": "inject", "rule": "zone-down"})
        elif kind == "control":
            ctl = inj.get("control")
            if ctl in CONTROLS:
                state["controls"][ctl] = bool(inj.get("value", True))
                log.append({"kind": "inject",
                            "message": f"INJECT: control {ctl} = {state['controls'][ctl]}.",
                            "status": "inject", "rule": "control"})
        elif kind == "attack":
            attacks.append(inj.get("attack"))
            label = ATTACKS.get(inj.get("attack"), {}).get("label", inj.get("attack"))
            log.append({"kind": "inject", "message": f"INJECT: attack starts — {label}.",
                        "status": "inject", "rule": "attack"})
    return state, log, attacks


def _node_hardened(node):
    c = node.get("config") or {}
    return bool(
        c.get("waf_mode") == "Prevention"
        or c.get("public_network_access") == "Disabled"
        or c.get("managed_identity") in ("System-assigned", "User-assigned")
        or c.get("private_cluster") or c.get("purge_protection")
        or c.get("threat_intel_mode") == "Deny")


def scores(state, catalog):
    nodes = enrich(state, catalog)
    live = _live_by_tier(nodes)
    resilience = 0
    for tier in REQUIRED_TIERS:
        items = live.get(tier, [])
        azs = {n["az"] for n in items if n["az"]}
        redundant = any(n["az_model"] == "zone-redundant" or n["az"] == 0 for n in items)
        resilience += 34 if (len(azs) >= 2 or redundant) else 15 if items else 0
    hardened = sum(1 for n in nodes if _node_hardened(n))
    security = round(100 * min(1.0, (sum(state["controls"].values())
                                      + min(hardened, 2)) / (len(CONTROLS) + 2)))
    return {"resilience": min(100, resilience), "security": security, "nodes": len(nodes)}


def run_scenario(scenario, catalog, prediction=None, controls_override=None):
    """Baseline flow -> injects -> reveal flow/attack -> graded debrief data."""
    initial = scenario["initialState"]
    controls = dict(initial.get("controls", {}))
    if controls_override:
        controls.update({k: bool(v) for k, v in controls_override.items() if k in CONTROLS})
    # Private DNS defaults linked unless a scenario/control says otherwise,
    # so existing designs without the new toggle keep working.
    controls.setdefault("private_dns_linked", True)
    state = normalize_state(initial.get("nodes", []), controls,
                            initial.get("downZones", []), scenario.get("seed", 42))
    base_log, base_outcome = simulate_flow(state, catalog)
    state2, inject_log, attacks = apply_injects(state, scenario.get("injects", []))
    log = [{"step": 0, "kind": "baseline",
            "message": f"Baseline before inject: flow {'survives' if base_outcome['survives'] else 'already broken at ' + ', '.join(base_outcome['broken_tiers'])}.",
            "status": "baseline", "rule": "baseline"}]
    log += inject_log
    if attacks:
        for atk in attacks:
            atk_log, outcome = simulate_attack(state2, catalog, atk)
            log += atk_log
        outcome_key = "blocked" if outcome["blocked"] else "impact"
    else:
        flow_log, outcome = simulate_flow(state2, catalog)
        log += flow_log
        outcome_key = "survives" if outcome["survives"] else "breaks"
    for i, e in enumerate(log, 1):
        e["step"] = i
    decision = (scenario.get("decisions") or [{}])[0]
    expected = (decision.get("outcomeOptions") or {}).get(outcome_key, decision.get("correct"))
    grading = None
    if prediction is not None:
        grading = {"prediction": prediction, "expected": expected,
                   "correct": prediction == expected,
                   "explanation": decision.get("explanation"),
                   "source_url": decision.get("sourceUrl"),
                   "weak_area": None if prediction == expected else scenario.get("weakArea")}
    return {
        "scenario_id": scenario["id"], "seed": state["seed"],
        "state": state2, "nodes": enrich(state2, catalog),
        "log": log, "text_twin": text_twin(log), "outcome": outcome,
        "outcome_key": outcome_key, "scores": scores(state2, catalog),
        "grading": grading, "debrief": scenario.get("debrief", {}),
        "facts": scenario.get("facts", []),
    }


def simulate(state, catalog, mode="flow", attack=None):
    state = normalize_state(state.get("nodes", []), state.get("controls", {}),
                            state.get("down_zones", state.get("downZones", [])),
                            state.get("seed", 42))
    if "private_dns_linked" not in (state["controls"] or {}):
        state["controls"]["private_dns_linked"] = True
    if mode == "attack":
        log, outcome = simulate_attack(state, catalog, attack or "sqli")
    else:
        log, outcome = simulate_flow(state, catalog)
    return {"state": state, "nodes": enrich(state, catalog), "log": log,
            "text_twin": text_twin(log), "outcome": outcome,
            "scores": scores(state, catalog)}


def text_twin(log):
    return "\n".join(f"{e['step']}. {e['message']}" for e in log)


def validate_scenario(scenario, catalog):
    """Catalog-aware validation beyond the generic schema checker."""
    errors = []
    for n in scenario.get("initialState", {}).get("nodes", []):
        svc = catalog.get(n.get("service"))
        if not svc:
            errors.append(f"node {n.get('id')}: service {n.get('service')} MISSING in catalog")
        elif svc["depth"] != "playable":
            errors.append(f"node {n.get('id')}: {n.get('service')} is catalog-only, cannot simulate")
    for inj in scenario.get("injects", []):
        if inj.get("kind") == "attack" and inj.get("attack") not in ATTACKS:
            errors.append(f"unknown attack inject: {inj.get('attack')}")
    return errors
