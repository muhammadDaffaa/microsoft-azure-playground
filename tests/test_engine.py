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
