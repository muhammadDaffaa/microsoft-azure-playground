"""Phase 2 recategorise + arm_type (28 Dec 2026): the original 46
catalog-only rows leave generic category "Catalog" for their official
Azure product-directory category, and every catalog row carries
arm_type — the Microsoft.* ARM resource type only where verified
against Microsoft Learn primary references, else None/MISSING.
Record: docs/architecture/CATALOG_RECATEGORISE_ARM_20261228.md.
Nothing becomes playable: depth/behaviour are untouched."""
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.registry import build_registry
from app.resource_config import SCHEMAS

ROOT = Path(__file__).resolve().parent.parent
CATALOG = json.loads((ROOT / "app" / "catalog.json").read_text())
BY_ID = {s["id"]: s for s in CATALOG}

# The 46 recategorised rows: id -> official directory category
# (canonical listing where the directory multi-lists; 6 not listed use
# Microsoft Learn placement — see the architecture doc).
RECATEGORISED = {
    "ai-bot-service": "AI + machine learning",
    "api-center": "Integration",
    "app-configuration": "Developer tools",
    "automation": "Management and Governance",
    "batch": "Compute",
    "chaos-studio": "Management and Governance",
    "compute-gallery": "Compute",
    "data-explorer": "Analytics",
    "data-factory": "Analytics",
    "databricks": "Analytics",
    "dedicated-host": "Compute",
    "disk-storage": "Storage",
    "documentdb": "Databases",
    "elastic-san": "Storage",
    "firewall-manager": "Networking",
    "hdinsight": "Analytics",
    "iot-hub": "Internet of Things",
    "logic-apps": "Integration",
    "managed-grafana": "Management and Governance",
    "netapp-files": "Storage",
    "notification-hubs": "Mobile",
    "queue-storage": "Storage",
    "red-hat-openshift": "Containers",
    "resource-manager": "Management and Governance",
    "service-fabric": "Compute",
    "signalr-service": "Web",
    "sql-managed-instance": "Databases",
    "stream-analytics": "Analytics",
    "table-storage": "Databases",
    "ultra-disk-storage": "Storage",
    "vmware-solution": "Compute",
    "web-pubsub": "Web",
    "ms-entra-domain-services": "Identity",
    "ms-fabric": "Analytics",
    "power-bi-embedded": "Analytics",
    "sql-server-on-virtual-machines": "Databases",
    "advisor": "Management and Governance",
    "cloud-shell": "Management and Governance",
    "content-delivery-network": "Networking",
    "devops": "DevOps",
    "lighthouse": "Management and Governance",
    "migrate": "Migration",
    "resource-graph": "Management and Governance",
    "static-web-apps": "Web",
    "virtual-desktop": "Virtual desktop infrastructure",
    "ms-sentinel": "Security",
}

# No single verified ARM type: stays None/MISSING, never guessed.
ARM_MISSING = {
    "ms-entra-id", "ms-defender-for-cloud", "policy",
    "firewall-manager", "resource-manager", "ms-fabric", "advisor",
    "cloud-shell", "devops", "ms-sentinel", "arc", "iot-edge",
    "container-storage", "ms-dev-box", "deployment-environments",
    "ms-entra-verified-id", "ms-entra-external-id",
    "health-data-services", "monitor", "ms-cost-management",
    "storage-mover", "web-application-firewall", "cloud-hsm",
    "lab-services",
}

ARM_RE = re.compile(r"^Microsoft\.[A-Za-z]+(/[A-Za-z]+)+$")


def test_no_generic_catalog_category_remains():
    assert len(RECATEGORISED) == 46
    assert all(s["category"] != "Catalog" for s in CATALOG)
    for sid, category in RECATEGORISED.items():
        assert BY_ID[sid]["category"] == category, sid
        assert BY_ID[sid]["depth"] == "catalog-only", sid  # not playable


def test_arm_type_filled_101_missing_24():
    assert all("arm_type" in s for s in CATALOG)
    filled = {s["id"]: s["arm_type"] for s in CATALOG if s["arm_type"]}
    missing = {s["id"] for s in CATALOG if not s["arm_type"]}
    assert len(filled) == 101 and missing == ARM_MISSING
    for sid, arm in filled.items():
        assert ARM_RE.match(arm), (sid, arm)


def test_arm_type_shared_and_child_types_recorded_honestly():
    # Shared resource types (one ARM type serves several catalog rows)
    for sid in ("blob-storage", "files", "queue-storage",
                "table-storage", "data-lake-storage"):
        assert BY_ID[sid]["arm_type"] == "Microsoft.Storage/storageAccounts"
    assert BY_ID["app-service"]["arm_type"] == \
        BY_ID["functions"]["arm_type"] == "Microsoft.Web/sites"
    assert BY_ID["vpn-gateway"]["arm_type"] == \
        BY_ID["expressroute-gateway"]["arm_type"] == \
        "Microsoft.Network/virtualNetworkGateways"
    assert BY_ID["front-door"]["arm_type"] == \
        BY_ID["content-delivery-network"]["arm_type"] == \
        "Microsoft.Cdn/profiles"  # Front Door Std/Premium, not classic
    # Child resource types where the service resource is a child
    assert BY_ID["sql-database"]["arm_type"] == \
        "Microsoft.Sql/servers/databases"
    assert BY_ID["dedicated-host"]["arm_type"] == \
        "Microsoft.Compute/hostGroups/hosts"
    # Spot-pin a few verified mappings across the three batches
    assert BY_ID["documentdb"]["arm_type"] == \
        "Microsoft.DocumentDB/mongoClusters"
    assert BY_ID["managed-redis"]["arm_type"] == \
        "Microsoft.Cache/redisEnterprise"
    assert BY_ID["route-server"]["arm_type"] == \
        "Microsoft.Network/virtualRouters"
    assert BY_ID["kubernetes-fleet-manager"]["arm_type"] == \
        "Microsoft.ContainerService/fleets"


def test_registry_mirrors_catalog_arm_type_without_export_claim():
    reg = build_registry(CATALOG, SCHEMAS)
    by_catalog = {t["catalog_id"]: t for t in reg["types"] if t["catalog_id"]}
    for s in CATALOG:
        t = by_catalog[s["id"]]
        assert t["arm_type"] == s["arm_type"], s["id"]
        assert t["category"] == s["category"], s["id"]
        # arm_type is reference metadata; no catalog IaC export exists
        assert t["deployment"]["status"] == "MISSING", s["id"]
        assert t["deployment"]["bicep_type"] == s["arm_type"], s["id"]


def test_catalog_api_category_and_arm_type():
    c = TestClient(app)
    h = c.get("/health").json()
    assert h["catalog"] == 125 and h["playable"] == 47
    r = c.get("/api/catalog", params={"category": "Analytics"}).json()
    assert {s["id"] for s in r["services"]} == {
        "data-lake-storage", "synapse-analytics", "ms-purview",
        "data-explorer", "data-factory", "databricks", "hdinsight",
        "stream-analytics", "ms-fabric", "power-bi-embedded"}
    one = c.get("/api/catalog/iot-hub").json()
    assert one["category"] == "Internet of Things"
    assert one["arm_type"] == "Microsoft.Devices/IotHubs"
    assert c.get("/api/catalog/ms-entra-id").json()["arm_type"] is None
