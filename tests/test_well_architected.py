"""Well-Architected Framework (WAF) five-pillar scoring.

WAF = Azure Well-Architected Framework, not the Web Application Firewall.
The firewall product stays the `waf` control / per-resource `waf_mode`.
"""
import json
from pathlib import Path

from app.well_architected import FOCUS_VALUES, PILLARS, score_design

CATALOG = json.loads((Path(__file__).parent.parent / "app/catalog.json").read_text())
BY_ID = {s["id"]: s for s in CATALOG}

WEB = [
    {"service": "front-door", "az": 0, "name": "fd-prod",
     "resource_group_id": "rg-hub", "config": {"waf_mode": "Prevention"}},
    {"service": "application-gateway-v2", "az": 1, "name": "appgw-prod",
     "resource_group_id": "rg-hub",
     "config": {"sku": "WAF_v2", "waf_mode": "Prevention"}},
    {"service": "app-service", "az": 1, "name": "app-1",
     "resource_group_id": "rg-app", "config": {"instance_count": 2}},
    {"service": "app-service", "az": 2, "name": "app-2",
     "resource_group_id": "rg-app", "config": {"instance_count": 2}},
    {"service": "sql-database", "az": 2, "name": "sql-prod",
     "resource_group_id": "rg-data",
     "config": {"public_network_access": "Disabled",
                "backup_redundancy": "ZRS"}},
    {"service": "key-vault", "az": 3, "name": "kv-prod",
     "resource_group_id": "rg-data", "config": {}},
    {"service": "monitor-logs", "az": 1, "name": "law-prod",
     "resource_group_id": "rg-hub", "config": {}},
    {"service": "policy", "az": 0, "name": "policy-prod",
     "resource_group_id": "rg-hub", "config": {}},
    {"service": "managed-redis", "az": 3, "name": "redis-prod",
     "resource_group_id": "rg-app", "config": {}},
]
CONTROLS = {"waf": True, "private_endpoint": True, "private_dns_linked": True,
            "managed_identity": True, "ddos": True, "backup": True}
SETUP = {"management_group_id": "mg-landing-zones",
         "subscription_id": "sub-production",
         "resource_group_id": "rg-app", "waf_focus": "balanced"}


def test_five_pillars_in_microsoft_order():
    assert [p["name"] for p in PILLARS] == [
        "Reliability", "Security", "Cost Optimization",
        "Operational Excellence", "Performance Efficiency"]
    assert FOCUS_VALUES[0] == "balanced" and len(FOCUS_VALUES) == 6


def test_strong_design_scores_high_with_evidence():
    r = score_design(WEB, CONTROLS, BY_ID, setup=SETUP)
    assert r["framework"] == "Azure Well-Architected Framework"
    assert r["source_url"].endswith("/azure/well-architected/pillars")
    assert "not an official Microsoft score" in r["note"]
    assert len(r["pillars"]) == 5
    for pillar in r["pillars"]:
        assert 0 <= pillar["score"] <= 100
        assert pillar["passed"] + len(pillar["gaps"]) == pillar["total"]
    by_id = {p["id"]: p for p in r["pillars"]}
    assert by_id["security"]["score"] == 100
    assert by_id["reliability"]["score"] >= 75
    assert r["overall"] >= 75


def test_weak_design_scores_low_with_gaps():
    weak = [{"service": "virtual-machines", "az": 1,
             "config": {"public_ip": True}}]
    r = score_design(weak, {}, BY_ID)
    assert r["overall"] < 50
    assert all(p["gaps"] for p in r["pillars"])


def test_focus_pillar_counts_double():
    balanced = score_design(WEB, CONTROLS, BY_ID, setup=SETUP)
    focused = score_design(WEB, CONTROLS, BY_ID, focus="security", setup=SETUP)
    sec = next(p for p in focused["pillars"] if p["id"] == "security")
    assert sec["weight"] == 2
    assert all(p["weight"] == 1 for p in focused["pillars"]
               if p["id"] != "security")
    # Security is the strongest pillar here, so focusing it lifts overall.
    assert focused["overall"] >= balanced["overall"]
    # Unknown focus falls back to balanced, never crashes.
    assert score_design(WEB, CONTROLS, BY_ID, focus="nope")["focus"] == "balanced"


def test_web_firewall_is_security_evidence_not_the_framework():
    # Detection logs only: without the control, Security loses that check.
    nodes = [dict(n, config=dict(n["config"])) for n in WEB]
    nodes[0]["config"]["waf_mode"] = "Detection"
    nodes[1]["config"]["waf_mode"] = "Detection"
    r = score_design(nodes, {**CONTROLS, "waf": False}, BY_ID, setup=SETUP)
    sec = next(p for p in r["pillars"] if p["id"] == "security")
    check = next(c for c in sec["checks"] if c["id"] == "web-firewall")
    assert check["passed"] is False and "Prevention" in check["gap"]
