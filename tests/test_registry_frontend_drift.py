"""Registry -> frontend generated module drift gate (27 Dec 2026).

The backend registry (app/registry.py) is the single source for frontend
copy (purpose/analogy/palette label), config schemas/defaults and the
pricing baseline mapping. frontend/src/registry.generated.ts is checked
in; this test re-renders it from the live registry and fails on any
difference, so a registry change without regenerating cannot ship.
Regenerate: python3 scripts/generate_frontend_registry.py
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "generate_frontend_registry",
    ROOT / "scripts" / "generate_frontend_registry.py")
_gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_gen)

from app.registry import build_registry  # noqa: E402
from app.resource_config import SCHEMAS  # noqa: E402

CATALOG = json.loads((ROOT / "app" / "catalog.json").read_text())
REGISTRY = build_registry(CATALOG, SCHEMAS)
TYPES = {t["type"]: t for t in REGISTRY["types"]}


def test_generated_frontend_registry_matches_backend():
    generated = ROOT / "frontend" / "src" / "registry.generated.ts"
    assert generated.exists(), "generated frontend registry module missing"
    assert generated.read_text() == _gen.render_frontend_registry(), (
        "frontend/src/registry.generated.ts drifted from app/registry.py; "
        "regenerate with: python3 scripts/generate_frontend_registry.py")


def test_registry_copy_single_source():
    playable = [s for s in CATALOG if s["depth"] == "playable"]
    assert len(playable) == 47
    for svc in playable:
        copy = TYPES[f"azure.catalog.{svc['id']}"]["copy"]
        assert copy["purpose"] == svc["purpose"]
        assert copy["analogy"] and len(copy["analogy"]) > 10, svc["id"]
        assert copy["palette_label"] == svc["name"]
    # Catalog-only analogy stays null/MISSING, never invented.
    for svc in CATALOG:
        if svc["depth"] != "playable":
            assert TYPES[f"azure.catalog.{svc['id']}"]["copy"]["analogy"] is None
    for type_id in ("azure.virtualNetwork", "azure.subnet",
                    "azure.virtualMachine", "azure.networkSecurityGroup",
                    "azure.routeTable", "azure.virtualNetworkPeering",
                    "azure.managedDisk", "azure.vpnGateway",
                    "azure.localNetworkGateway", "azure.vpnConnection",
                    "azure.virtualAppliance"):
        assert TYPES[type_id]["copy"]["analogy"], type_id
    assert TYPES["azure.virtualMachine"]["copy"]["palette_label"] == \
        "Virtual Machine (NIC)"


def test_registry_pricing_mapping_honest_status():
    from app.pricing import BASELINES, USAGE_ONLY
    for sid, baseline in BASELINES.items():
        pricing = TYPES[f"azure.catalog.{sid}"]["pricing"]
        assert pricing["status"] == "baseline"
        assert pricing["sku"] == baseline[3]
        assert pricing["assumption"] == baseline[5]
    for sid, reason in USAGE_ONLY.items():
        pricing = TYPES[f"azure.catalog.{sid}"]["pricing"]
        assert pricing == {"status": "usage-only", "catalog_service": sid,
                           "reason": reason}
    # Everything else MISSING except the VPN gateway, which prices via
    # the catalog vpn-gateway baseline; arm_type only where verified
    # against Microsoft Learn Bicep/ARM references (managedDisk +
    # VPN/LNG/connection 27 Dec 2026; remaining MVP Azure types
    # 28 Dec 2026 Phase 1; catalog services 101/125 verified
    # 28 Dec 2026 Phase 2, rest null/MISSING). Core/hybrid/NVA MISSING.
    for t in REGISTRY["types"]:
        if t["catalog_id"] in BASELINES or t["catalog_id"] in USAGE_ONLY:
            continue
        if t["type"] == "azure.vpnGateway":
            assert t["pricing"]["status"] == "baseline"
            assert t["pricing"]["catalog_service"] == "vpn-gateway"
            continue
        assert t["pricing"]["status"] == "MISSING", t["type"]
    mvp_arm = {"azure.applicationGateway", "azure.applicationSecurityGroup",
               "azure.azureFirewall", "azure.loadBalancer",
               "azure.localNetworkGateway", "azure.managedDisk",
               "azure.networkInterface", "azure.networkSecurityGroup",
               "azure.privateDnsZone", "azure.privateEndpoint",
               "azure.publicIpAddress", "azure.routeTable", "azure.subnet",
               "azure.virtualMachine", "azure.virtualNetwork",
               "azure.virtualNetworkPeering", "azure.vpnConnection",
               "azure.vpnGateway"}
    catalog_arm = {t["type"] for t in REGISTRY["types"]
                   if t["catalog_id"] and t["arm_type"]}
    assert len(catalog_arm) == 101  # verified 28 Dec 2026, 24 MISSING
    assert {t["type"] for t in REGISTRY["types"] if t["arm_type"]} == \
        mvp_arm | catalog_arm


def test_registry_mvp_config_fields_defaults():
    def field(type_id, key):
        return next(f for f in TYPES[type_id]["config_schema"]
                    if f["key"] == key)
    assert field("azure.virtualMachine", "os")["default"] == "Linux"
    assert field("azure.virtualMachine", "size")["default"] == \
        "Standard_D2s_v5"
    assert field("azure.virtualMachine", "power_state")["options"] == \
        ["running", "stopped"]
    assert field("azure.networkInterface",
                 "private_ip_allocation")["default"] == "Static"
    assert field("azure.routeTable",
                 "propagate_gateway_routes")["default"] is True
    assert field("azure.virtualNetworkPeering",
                 "allow_virtual_network_access")["default"] is True
    assert field("azure.virtualNetworkPeering",
                 "allow_forwarded_traffic")["default"] is False
    # Key-only fields stay key-only (no invented label/type/default).
    assert field("azure.virtualMachine", "nic_id") == {"key": "nic_id"}
