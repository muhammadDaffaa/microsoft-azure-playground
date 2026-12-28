"""Phase 2 Foundation: registry v2, governance scopes, schema v4,
decision vocabulary. Acceptance: allow/deny/priority/subnet+NIC NSG/
missing-route/unsupported mapping + lossless v3->v4."""
import copy
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
from fastapi.testclient import TestClient

from app.governance import (build_governance, effective_assignments,
                            scope_chain, upgrade_v3_to_v4)
from app.main import CATALOG, CONFIG_SCHEMAS, DEFAULT_HIERARCHY, app
from app.registry import build_registry
from app.simcore.traffic import NETWORK_DECISIONS

client = TestClient(app)
V3 = {"name": "v4 candidate", "schema_version": 3,
      "topology": {"resources": [
          {"id": "vnet", "type": "azure.virtualNetwork",
           "config": {"address_spaces": ["10.0.0.0/16"]}},
          {"id": "sn", "type": "azure.subnet", "parent_id": "vnet",
           "config": {"prefix": "10.0.1.0/24"}}],
          "connections": [{"id": "c1", "type": "association",
                           "from": "sn", "to": "vnet", "config": {}}]},
      "layout": {"vnet": {"x": 1, "y": 2}}}


def test_registry_v2_single_source_fields():
    reg = build_registry(CATALOG, CONFIG_SCHEMAS)
    assert reg["registry_version"] == 2 and reg["count"] == 148  # 125 catalog + 23 MVP types (incl. managedDisk)
    for t in reg["types"]:
        for key in ("arm_type", "parent_scope", "relationships",
                    "validation_rules", "simulation", "pricing",
                    "deployment", "copy", "config_schema"):
            assert key in t, (t["type"], key)
        # Pricing at honest status (27 Dec 2026: baseline/usage-only from
        # app/pricing.py, else MISSING) — never invented.
        assert t["pricing"]["status"] in ("baseline", "usage-only", "MISSING")
        if "SIMULATABLE" in t["capabilities"]:
            assert t["simulation"]["module"] == "app.simcore"
    nsg = next(t for t in reg["types"]
               if t["type"] == "azure.networkSecurityGroup")
    assert nsg["arm_type"] == "Microsoft.Network/networkSecurityGroups"
    catalog = [t for t in reg["types"] if t["type"].startswith("azure.catalog.")]
    # arm_type verified per catalog row 28 Dec 2026 (101/125); registry
    # mirrors catalog.json exactly, null stays honest MISSING
    assert [t["arm_type"] for t in catalog] == [c["arm_type"] for c in CATALOG]
    assert sum(1 for t in catalog if t["arm_type"]) == 101


def test_governance_tenant_root_and_separate_chains():
    gov = build_governance(DEFAULT_HIERARCHY, {
        "rbac_assignments": [{"id": "r1", "scope_id": "mg-root",
                              "role": "Reader", "principal": "ops"}],
        "policy_assignments": [{"id": "p1", "scope_id": "mg-landing-zones",
                                "policy": "allowed-locations"}]})
    assert gov["tenant"]["deployable"] is False
    assert gov["scopes"][0]["kind"] == "tenantRoot"
    chain = [s["id"] for s in scope_chain(gov, "rg-app-prod")]
    assert chain == ["mg-root", "mg-landing-zones", "sub-production",
                     "rg-app-prod"]
    rbac = effective_assignments(gov, "rg-app-prod", "rbac_assignments")
    policy = effective_assignments(gov, "rg-app-prod", "policy_assignments")
    assert [a["id"] for a in rbac] == ["r1"] and rbac[0]["inherited"]
    assert [a["id"] for a in policy] == ["p1"]
    # Sibling branch: policy does not leak sideways.
    assert effective_assignments(gov, "rg-hub-network",
                                 "policy_assignments") == []


def test_schema_v4_save_reload_and_v3_lossless_upgrade():
    made = client.post("/api/projects", json=V3)
    assert made.status_code == 201, made.text
    upgraded = upgrade_v3_to_v4(made.json())
    assert upgraded["schema_version"] == 4
    assert upgraded["topology"] == made.json()["topology"]
    assert upgraded["layout"] == V3["layout"]
    kinds = {(r["kind"], r["from"], r["to"]) for r in upgraded["relationships"]}
    assert ("containment", "vnet", "sn") in kinds
    assert ("association", "sn", "vnet") in kinds
    payload = {**copy.deepcopy(V3), "schema_version": 4,
               "governance": {"rbac_assignments": [
                   {"id": "r1", "scope_id": "mg-root", "role": "Reader"}]}}
    r = client.post("/api/projects", json=payload)
    assert r.status_code == 201, r.text
    got = client.get(f"/api/projects/{r.json()['id']}").json()
    assert got["schema_version"] == 4
    assert got["governance"]["rbac_assignments"][0]["role"] == "Reader"
    dup = client.post(f"/api/projects/{got['id']}/duplicate").json()
    assert dup["schema_version"] == 4 and "governance" in dup
    bad = copy.deepcopy(payload)
    bad["governance"] = {"policy_assignments": [
        {"id": "p1", "scope_id": "ghost", "policy": "x"}]}
    assert client.post("/api/projects", json=bad).status_code == 422
    assert client.post("/api/projects", json={
        **V3, "schema_version": 5}).status_code == 422


def test_decision_vocabulary_mapping():
    assert NETWORK_DECISIONS["delivered"] == "NETWORK_ALLOWED"
    assert NETWORK_DECISIONS["denied"] == "NETWORK_DENIED"
    assert NETWORK_DECISIONS["no-route"] == "NETWORK_DENIED"
    assert NETWORK_DECISIONS["invalid-configuration"] == "INDETERMINATE"
