"""Phase 2 catalog expansion (28 Dec 2026): 32 docs-validated catalog-only
services diffed against the official Azure product directory. Name,
category and Microsoft Learn docs link verified 28 Dec 2026; AZ model and
simulation behaviour stay MISSING — nothing here may become playable
without tested simcore behaviour. Diff/remaining-gap record:
docs/architecture/CATALOG_EXPANSION_20261228.md."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.registry import build_registry
from app.resource_config import SCHEMAS

ROOT = Path(__file__).resolve().parent.parent
CATALOG = json.loads((ROOT / "app" / "catalog.json").read_text())
NEW_IDS = {
    "machine-learning", "data-lake-storage", "synapse-analytics",
    "ms-purview", "arc", "local", "iot-edge", "kubernetes-fleet-manager",
    "container-storage", "database-migration-service",
    "managed-instance-for-apache-cassandra", "devtest-labs", "ms-dev-box",
    "deployment-environments", "ms-entra-verified-id",
    "ms-entra-external-id", "health-data-services",
    "communication-services", "digital-twins", "iot-central", "maps",
    "monitor", "ms-cost-management", "managed-applications", "data-box",
    "storage-mover", "web-application-firewall", "cloud-hsm",
    "ms-attestation", "managed-lustre", "lab-services", "fluid-relay",
}
GENERIC_ICON_IDS = {
    "ms-entra-id", "ms-fabric", "data-lake-storage", "ms-purview",
    "health-data-services", "cloud-hsm", "managed-lustre", "fluid-relay",
}


def test_catalog_counts_after_expansion():
    assert len(CATALOG) == 125
    assert sum(1 for s in CATALOG if s["depth"] == "playable") == 47
    assert sum(1 for s in CATALOG if s["depth"] == "catalog-only") == 78
    ids = [s["id"] for s in CATALOG]
    assert len(ids) == len(set(ids))
    names = [s["name"].lower() for s in CATALOG]
    assert len(names) == len(set(names))


def test_new_batch_is_catalog_only_with_verified_docs():
    by_id = {s["id"]: s for s in CATALOG}
    assert NEW_IDS <= set(by_id)
    for sid in NEW_IDS:
        s = by_id[sid]
        assert s["depth"] == "catalog-only", sid
        assert s["category"] != "Catalog", sid  # official directory category
        assert s["docs_url"].startswith("https://learn.microsoft.com/"), sid
        assert s["source_url"] == s["docs_url"], sid
        assert s["checked_at"] == "2026-12-28", sid
        # AZ model / simulation not validated: honest MISSING, never guessed
        assert s["az_model"] == "see-source", sid
        assert s["scope"] == "missing", sid
        assert s["claim_status"] == "UNVERIFIED", sid
        assert s["purpose"] and "MISSING" not in s["purpose"], sid


def test_new_batch_registry_visual_only():
    by_id_arm = {s["id"]: s["arm_type"] for s in CATALOG}
    reg = build_registry(CATALOG, SCHEMAS)
    assert reg["count"] == 125 + 23
    by_catalog = {t["catalog_id"]: t for t in reg["types"] if t["catalog_id"]}
    for sid in NEW_IDS:
        t = by_catalog[sid]
        assert t["capabilities"] == ["VISUAL"], sid
        assert t["behaviour"] == "MISSING", sid
        # arm_type verified 28 Dec 2026 for 18 of this batch; the rest
        # stay null/MISSING (pinned in test_catalog_recategorise_arm.py)
        assert t["arm_type"] == by_id_arm[sid], sid
        assert t["pricing"]["status"] == "MISSING", sid
        assert t["docs"][0]["checked_at"] == "2026-12-28", sid


def test_catalog_api_search_and_category_for_new_batch():
    c = TestClient(app)
    h = c.get("/health").json()
    assert h["catalog"] == 125 and h["playable"] == 47
    r = c.get("/api/catalog", params={"q": "synapse"}).json()
    assert [s["id"] for s in r["services"]] == ["synapse-analytics"]
    r = c.get("/api/catalog", params={"category": "Analytics"}).json()
    # Analytics = 3 from this batch + 7 recategorised 28 Dec 2026
    assert {s["id"] for s in r["services"]} == {
        "data-lake-storage", "synapse-analytics", "ms-purview",
        "data-explorer", "data-factory", "databricks", "hdinsight",
        "stream-analytics", "ms-fabric", "power-bi-embedded"}
    one = c.get("/api/catalog/arc").json()
    assert one["name"] == "Azure Arc" and one["depth"] == "catalog-only"
    # catalog-only still cannot become a simulation project
    r = c.post("/api/projects", json={
        "name": "catalog-only probe",
        "nodes": [{"id": "x", "service": "arc", "az": 1}], "edges": [],
        "controls": {}, "region_a": "southeastasia",
        "region_b": "indonesiacentral"})
    assert r.status_code == 422


def test_icons_official_pack_or_generic_fallback():
    manifest = json.loads(
        (ROOT / "app" / "static" / "icons" / "manifest.json").read_text())
    assert manifest["pack"] == "Azure_Public_Service_Icons_V25.zip"
    assert set(manifest["missing_fallback_generic"]) == GENERIC_ICON_IDS
    assert len(manifest["icons"]) == 117
    for sid in NEW_IDS - GENERIC_ICON_IDS:
        assert sid in manifest["icons"], sid
        assert (ROOT / "app" / "static" / "icons" / f"{sid}.svg").exists(), sid
    for sid in GENERIC_ICON_IDS:
        assert sid not in manifest["icons"], sid
