"""Per-resource config: schema coverage, validation, simulation effect."""
import json
from pathlib import Path

import pytest

from app.engine import simulate
from app.resource_config import SCHEMAS, clean_config, config_findings, defaults

CATALOG = json.loads((Path(__file__).parent.parent / "app" / "catalog.json").read_text())
BY_ID = {s["id"]: s for s in CATALOG}
WEB = [
    {"id": "gw", "service": "application-gateway-v2", "az": 1},
    {"id": "app", "service": "app-service", "az": 1},
    {"id": "db", "service": "sql-database", "az": 2},
]


def test_every_playable_service_has_config_schema():
    playable = {s["id"] for s in CATALOG if s["depth"] == "playable"}
    assert set(SCHEMAS) == playable
    for sid, fields in SCHEMAS.items():
        assert fields, sid
        for f in fields:
            assert f["key"] and f["label"] and f["type"] in (
                "select", "bool", "number", "text")
            if f["type"] == "select":
                assert f["default"] in f["options"]


def test_clean_config_keeps_only_non_defaults():
    assert clean_config("app-service", {"plan_sku": "B1", "https_only": True}) == {}
    assert clean_config("app-service", {"plan_sku": "P1v3", "instance_count": 3}) == {
        "plan_sku": "P1v3", "instance_count": 3}
    assert defaults("virtual-network")["dns_servers"] == "Azure-provided"


@pytest.mark.parametrize("service,config", [
    ("app-service", {"nope": 1}),
    ("app-service", {"plan_sku": "X9"}),
    ("app-service", {"instance_count": 999}),
    ("app-service", {"https_only": "yes"}),
    ("virtual-network", {"address_space": "not-a-cidr"}),
    ("virtual-network", {"address_space": "10.0.0.0/16",
                          "subnet_prefix": "10.1.0.0/24"}),
    ("application-gateway-v2", {"min_capacity": 5, "max_capacity": 2}),
])
def test_clean_config_rejects_bad_input(service, config):
    with pytest.raises(ValueError):
        clean_config(service, config)


def test_waf_mode_config_overrides_global_chip():
    # Global WAF off, resource Prevention -> blocked.
    nodes = [dict(n) for n in WEB]
    nodes[0]["config"] = {"sku": "WAF_v2", "waf_mode": "Prevention"}
    r = simulate({"nodes": nodes, "controls": {"waf": False}}, BY_ID, "attack", "sqli")
    assert r["outcome"]["blocked"] is True
    # Global WAF on, resource Detection -> impact (logs only).
    nodes[0]["config"] = {"sku": "WAF_v2", "waf_mode": "Detection"}
    r = simulate({"nodes": nodes, "controls": {"waf": True}}, BY_ID, "attack", "sqli")
    assert r["outcome"]["impact"] is True
    # Unconfigured keeps legacy global behaviour.
    r = simulate({"nodes": WEB, "controls": {"waf": True}}, BY_ID, "attack", "sqli")
    assert r["outcome"]["blocked"] is True


def test_identity_and_public_access_config_block_attacks():
    nodes = [dict(n) for n in WEB]
    nodes[1]["config"] = {"managed_identity": "System-assigned"}
    r = simulate({"nodes": nodes, "controls": {}}, BY_ID, "attack", "credential")
    assert r["outcome"]["blocked"] is True
    nodes[2]["config"] = {"public_network_access": "Disabled"}
    r = simulate({"nodes": nodes, "controls": {}}, BY_ID, "attack", "exfil")
    assert r["outcome"]["blocked"] is True


def test_zone_redundant_config_changes_az_down_outcome():
    nodes = [dict(n) for n in WEB]
    nodes[1]["az"] = 2
    nodes[1]["config"] = {"zone_redundant": "Disabled"}
    r = simulate({"nodes": nodes, "controls": {}, "down_zones": [2]}, BY_ID, "flow")
    assert "compute" in r["outcome"]["broken_tiers"]


def test_app_service_private_without_vnet_breaks_flow():
    nodes = [dict(n) for n in WEB]
    nodes[1]["config"] = {"public_network_access": "Disabled"}
    r = simulate({"nodes": nodes, "controls": {}}, BY_ID, "flow")
    assert "compute" in r["outcome"]["broken_tiers"]
    nodes[1]["config"]["vnet_integration"] = True
    r = simulate({"nodes": nodes, "controls": {}}, BY_ID, "flow")
    assert r["outcome"]["survives"] is True


def test_config_findings():
    nodes = [
        {"service": "virtual-network", "az": 1,
         "config": {"address_space": "10.0.0.0/16"}},
        {"service": "virtual-network", "az": 2,
         "config": {"address_space": "10.0.128.0/17"}},
        {"service": "application-gateway-v2", "az": 1,
         "config": {"waf_mode": "Prevention"}},  # Standard_v2 default: no WAF
        {"service": "blob-storage", "az": 3,
         "config": {"allow_blob_public_access": True}},
    ]
    msgs = " | ".join(f["msg"] for f in config_findings(nodes, BY_ID))
    assert "overlap" in msgs and "WAF_v2" in msgs and "anonymous" in msgs
