import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.engine import run_scenario, simulate, validate_scenario

BASE = os.path.join(os.path.dirname(__file__), "..", "app")
CAT = {s["id"]: s for s in json.load(open(os.path.join(BASE, "catalog.json")))}
SCN = {s["id"]: s for s in
       (json.load(open(os.path.join(BASE, "scenarios", f)))
        for f in os.listdir(os.path.join(BASE, "scenarios")) if f.endswith(".json"))}

def test_scenarios_valid_and_deterministic():
    assert len(SCN) == 5
    for s in SCN.values():
        assert validate_scenario(s, CAT) == []
        a = run_scenario(s, CAT, prediction=s["decisions"][0]["correct"])
        b = run_scenario(s, CAT, prediction=s["decisions"][0]["correct"])
        assert a["log"] == b["log"] and a["grading"]["correct"] is True
        assert a["text_twin"].splitlines()[0].startswith("1. ")

def test_az2_down_survives_degraded():
    r = run_scenario(SCN["az2-down-web"], CAT)
    assert r["outcome_key"] == "survives"
    assert r["outcome"]["degraded_tiers"] == ["data"]

def test_control_toggle_flips_outcome():
    s = SCN["sqli-waf"]
    assert run_scenario(s, CAT)["outcome_key"] == "impact"
    assert run_scenario(s, CAT, controls_override={"waf": True})["outcome_key"] == "blocked"
    d = SCN["private-endpoint-dns"]
    assert run_scenario(d, CAT)["outcome_key"] == "breaks"
    assert run_scenario(d, CAT, controls_override={"private_dns_linked": True})["outcome_key"] == "survives"

def test_wrong_prediction_tags_weak_area():
    s = SCN["az2-down-web"]
    r = run_scenario(s, CAT, prediction=s["decisions"][0]["options"][0])
    assert r["grading"]["correct"] is False and r["grading"]["weak_area"]

def test_canvas_simulate_zonal_single_az_breaks():
    state = {"nodes": [{"id": "e", "service": "application-gateway-v2", "az": 1},
                       {"id": "c", "service": "virtual-machines", "az": 2},
                       {"id": "d", "service": "sql-database", "az": 3}],
             "controls": {}, "down_zones": [2]}
    r = simulate(state, CAT, "flow")
    assert r["outcome"]["broken_tiers"] == ["compute"]
    atk = simulate(state, CAT, "attack", "ddos")
    assert atk["outcome"]["impact"] is True


def test_landing_zone_guardrails_need_private_only_config():
    s = SCN["azure-landing-zone"]
    assert run_scenario(s, CAT)["outcome_key"] == "impact"
    assert run_scenario(s, CAT, controls_override={"private_endpoint": True})["outcome_key"] == "blocked"
    services = {n["service"] for n in s["initialState"]["nodes"]}
    assert {"policy", "firewall", "vpn-gateway", "bastion", "app-service", "sql-database"} <= services


def _web(extra_compute=None, cfg=None):
    nodes = [{"id": "e", "service": "front-door", "az": 0},
             {"id": "a", "service": "app-service", "az": 1, "name": "web-app",
              "config": cfg or {"instance_count": 3, "site_title": "Toko Alex"}},
             {"id": "d", "service": "sql-database", "az": 1}]
    if extra_compute:
        nodes.insert(2, extra_compute)
    return nodes


def test_inner_preview_served_by_app_service():
    r = simulate({"nodes": _web(), "controls": {}}, CAT, "flow")
    pv = r["outcome"]["preview"]
    assert pv["status_code"] == 200 and pv["served_by"] == "web-app"
    assert "Toko Alex" in pv["html"] and "3/3 instances" in pv["html"]
    assert pv["url"].endswith(".azurewebsites.net/")


def test_downtime_reroutes_to_second_compute():
    nodes = _web({"id": "b", "service": "app-service", "az": 3,
                  "name": "web-app-2", "config": {"instance_count": 2}})
    nodes[1]["down"] = True
    r = simulate({"nodes": nodes, "controls": {}}, CAT, "flow")
    assert r["outcome"]["survives"] and r["outcome"]["rerouted_from"] == ["web-app"]
    assert r["outcome"]["served_by"] == "web-app-2"
    assert any(e["kind"] == "reroute" for e in r["log"])
    assert r["outcome"]["preview"]["status_code"] == 200


def test_all_compute_down_preview_503_and_vm_no_webserver_502():
    nodes = _web(); nodes[1]["down"] = True
    r = simulate({"nodes": nodes, "controls": {}}, CAT, "flow")
    assert r["outcome"]["broken_tiers"] == ["compute"]
    assert r["outcome"]["preview"]["status_code"] == 503
    vm = [{"id": "e", "service": "front-door", "az": 0},
          {"id": "v", "service": "virtual-machines", "az": 1,
           "config": {"web_server": "None — no web server"}},
          {"id": "d", "service": "sql-database", "az": 1}]
    r = simulate({"nodes": vm, "controls": {}}, CAT, "flow")
    assert r["outcome"]["preview"]["status_code"] == 502


def test_aks_ingress_and_multi_az_capacity():
    aks = [{"id": "e", "service": "application-gateway-v2", "az": 1},
           {"id": "k", "service": "kubernetes-service-aks", "az": 2,
            "name": "aks-prod",
            "config": {"replicas": 6, "multi_az_nodes": True}},
           {"id": "d", "service": "sql-database", "az": 1}]
    r = simulate({"nodes": aks, "controls": {}, "down_zones": [2]}, CAT, "flow")
    assert r["outcome"]["survives"] and "4/6 pods" in r["outcome"]["preview"]["html"]
    aks[1]["config"] = {"ingress": "None", "service_type": "ClusterIP"}
    r = simulate({"nodes": aks, "controls": {}}, CAT, "flow")
    assert r["outcome"]["preview"]["status_code"] == 502
