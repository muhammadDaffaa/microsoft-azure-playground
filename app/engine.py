"""Deterministic dynamic simulation engine for Azure Architecture Playground.

Model first: plain serialisable state in, event log out. No I/O, no clock,
no randomness beyond the recorded seed. Animation and text twin are views
over the same log, so they cannot drift.

Educational model only: behaviour is derived from docs-validated catalog
metadata (role + AZ model) and declared controls. Anything not documented
stays MISSING / catalog-only and never enters the canvas.
"""
from __future__ import annotations

import copy

from app.resource_config import clean_config, effective as effective_config

TIER_ORDER = ["entry", "security", "network", "compute", "messaging", "data", "ops"]
REQUIRED_TIERS = ("entry", "compute", "data")

CONTROLS = {
    "waf": "Azure Web Application Firewall on entry (Prevention mode assumed)",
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
        "blocked": "Azure Web Application Firewall in Prevention mode blocks the injection payload at entry.",
        "impact": "Payload reaches app/data — injection risk (Web Application Firewall is one layer; also parameterize queries).",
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
    if node["az"] == 0 or node["az"] not in down_zones:
        return "up"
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
                      "name": svc["name"] if svc else f"Unknown ({n['service']})",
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


def simulate_flow(state, catalog):
    """Tier-order request flow. Returns (log, outcome)."""
    nodes = enrich(state, catalog)
    live = _live_by_tier(nodes)
    log, broken, degraded = [], [], []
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
        if candidates:
            # Prefer a fully-up node, then lowest AZ: deterministic.
            node = sorted(candidates, key=lambda x: (x["status"] != "up", x["az"], x["id"]))[0]
            step += 1
            if node["status"] == "degraded":
                degraded.append(tier)
            log.append(_entry(step, "hop",
                              f"{node['name']} ({tier}, "
                              f"{'global' if node['az'] == 0 else 'AZ ' + str(node['az'])}) "
                              f"{'DEGRADED — zone-redundant, surviving zone loss' if node['status'] == 'degraded' else 'OK'}",
                              node, node["status"], "tier-flow"))
        elif tier in REQUIRED_TIERS:
            step += 1
            broken.append(tier)
            why = " (zone down)" if state["down_zones"] else ""
            log.append(_entry(step, "broken", f"No live {tier} tier{why} — flow breaks here.",
                              None, "broken", "required-tier"))
    outcome = {"kind": "flow", "broken_tiers": broken, "degraded_tiers": degraded,
               "survives": not broken}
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
