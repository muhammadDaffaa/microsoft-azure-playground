"""Governance scope model (Phase 2 Foundation, 24 Dec 2026).

Tenant root is a non-deployable governance root, never a canvas resource.
RBAC assignments and Azure Policy assignments are separate scope chains:
both inherit downward (management group -> subscription -> resource
group -> resource), neither is resource containment or network dependency.
Semantics verified 24 Dec 2026 on Microsoft Learn:
https://learn.microsoft.com/en-us/training/modules/manage-security-controls-identity-access/29-azure-management-groups
(root management group = Tenant root group, id = tenant id, cannot be
moved/deleted; access/policy assignments on it apply directory-wide;
role assignments inherit down the hierarchy).
Policy *evaluation* is out of scope (Phase 8 gate); assignments here are
modelled scope objects only. Pure module: no FastAPI/SQLite/network.
"""
from __future__ import annotations

import copy

DOCS = [{"title": "Azure management groups",
         "url": "https://learn.microsoft.com/en-us/training/modules/"
                "manage-security-controls-identity-access/29-azure-management-groups",
         "checked_at": "2026-12-24"}]
RELATIONSHIP_KINDS = ("containment", "association", "connectivity",
                      "dependency", "visual")
SCOPE_KINDS = ("tenantRoot", "managementGroup", "subscription",
               "resourceGroup", "resource")
MAX_ASSIGNMENTS = 100
MAX_RELATIONSHIPS = 800


def finding(code, severity, message, resource_id=None, fix=None):
    """Validation findings contract: code/severity/resource/fix everywhere."""
    return {"code": code, "severity": severity, "msg": message,
            "resource_id": resource_id, "fix": fix}


def _clean_assignments(rows, kind, scope_ids):
    if rows is None:
        return []
    if not isinstance(rows, list) or len(rows) > MAX_ASSIGNMENTS:
        raise ValueError(f"{kind} must be a list (max {MAX_ASSIGNMENTS})")
    out, ids = [], set()
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError(f"{kind} entries must be objects")
        rid = str(r.get("id") or "").strip()
        scope = str(r.get("scope_id") or "").strip()
        label = str(r.get("role") or r.get("policy") or "").strip()
        if not rid or len(rid) > 64 or rid in ids:
            raise ValueError(f"{kind} needs unique id (<=64)")
        if scope not in scope_ids:
            raise ValueError(f"{kind} {rid} scope {scope!r} MISSING in governance")
        if not label or len(label) > 90:
            raise ValueError(f"{kind} {rid} needs role/policy label (<=90)")
        ids.add(rid)
        entry = {"id": rid, "scope_id": scope}
        entry["role" if kind == "rbac_assignments" else "policy"] = label
        if kind == "rbac_assignments":
            entry["principal"] = str(r.get("principal") or "").strip()[:90]
        out.append(entry)
    return out


def build_governance(hierarchy, governance=None):
    """Scope objects derived from hierarchy + optional assignments.

    Raises ValueError on invalid input (API layer maps to 422)."""
    governance = governance or {}
    if not isinstance(governance, dict):
        raise ValueError("governance must be an object")
    mgs = hierarchy["management_groups"]
    root = next((m for m in mgs if m["parent_id"] is None), mgs[0])
    scopes = [{"id": root["id"], "kind": "tenantRoot", "name": root["name"],
               "parent_id": None, "deployable": False}]
    scopes += [{"id": m["id"], "kind": "managementGroup", "name": m["name"],
                "parent_id": m["parent_id"] or root["id"], "deployable": False}
               for m in mgs if m["id"] != root["id"]]
    scopes += [{"id": s["id"], "kind": "subscription", "name": s["name"],
                "parent_id": s["management_group_id"], "deployable": False}
               for s in hierarchy["subscriptions"]]
    scopes += [{"id": r["id"], "kind": "resourceGroup", "name": r["name"],
                "parent_id": r["subscription_id"], "deployable": False}
               for r in hierarchy["resource_groups"]]
    scope_ids = {s["id"] for s in scopes}
    return {
        "tenant": {"root_scope_id": root["id"], "deployable": False,
                   "note": "Tenant root group: governance root, not a resource"},
        "scopes": scopes,
        "rbac_assignments": _clean_assignments(
            governance.get("rbac_assignments"), "rbac_assignments", scope_ids),
        "policy_assignments": _clean_assignments(
            governance.get("policy_assignments"), "policy_assignments", scope_ids),
        "docs": DOCS,
    }


def scope_chain(governance, scope_id):
    """Root -> ... -> scope_id (inheritance path). Unknown scope = []."""
    by_id = {s["id"]: s for s in governance["scopes"]}
    chain, cur, seen = [], scope_id, set()
    while cur in by_id and cur not in seen:
        seen.add(cur)
        chain.append(by_id[cur])
        cur = by_id[cur]["parent_id"]
    return list(reversed(chain)) if chain and chain[-1]["parent_id"] is None else []


def effective_assignments(governance, scope_id, kind):
    """Assignments applying at scope_id: own + inherited from ancestors.

    kind is 'rbac_assignments' or 'policy_assignments' — chains stay
    separate; an RBAC grant never appears in the policy chain or vice versa."""
    if kind not in ("rbac_assignments", "policy_assignments"):
        raise ValueError(f"unknown assignment kind {kind!r}")
    chain_ids = [s["id"] for s in scope_chain(governance, scope_id)]
    return [{**a, "inherited": a["scope_id"] != scope_id}
            for a in governance[kind] if a["scope_id"] in chain_ids]


def relationships_from_topology(topology):
    """Typed relationships derived losslessly from v3 topology.

    parent_id -> containment; association/peering connections keep their
    kind; anything else is visual (never affects simulation)."""
    rels = []
    for r in topology.get("resources", []):
        if r.get("parent_id"):
            rels.append({"id": f"contains-{r['parent_id']}-{r['id']}",
                         "kind": "containment", "from": r["parent_id"],
                         "to": r["id"]})
    for c in topology.get("connections", []):
        kind = c.get("kind") or (
            "association" if c.get("type") == "association" else
            "connectivity" if "Peering" in str(c.get("type")) else "visual")
        if kind not in RELATIONSHIP_KINDS:
            kind = "visual"
        rels.append({"id": c["id"], "kind": kind,
                     "from": c["from"], "to": c["to"]})
    return rels


def clean_relationships(rows, resource_ids):
    if rows is None:
        return None
    if not isinstance(rows, list) or len(rows) > MAX_RELATIONSHIPS:
        raise ValueError(f"relationships must be a list (max {MAX_RELATIONSHIPS})")
    out, ids = [], set()
    for r in rows:
        if not isinstance(r, dict) or r.get("kind") not in RELATIONSHIP_KINDS:
            raise ValueError(f"relationship kind must be {'|'.join(RELATIONSHIP_KINDS)}")
        rid = str(r.get("id") or "").strip()
        if not rid or len(rid) > 128 or rid in ids:
            raise ValueError("relationship needs unique id (<=128)")
        for end in ("from", "to"):
            if str(r.get(end) or "") not in resource_ids:
                raise ValueError(f"relationship {rid} {end} resource MISSING")
        if r["from"] == r["to"]:
            raise ValueError(f"relationship {rid} connects a resource to itself")
        ids.add(rid)
        out.append({"id": rid, "kind": r["kind"],
                    "from": r["from"], "to": r["to"]})
    return out


def upgrade_v3_to_v4(project):
    """Lossless v3 -> v4: adds governance + typed relationships only."""
    if project.get("schema_version") != 3:
        raise ValueError("only schema_version 3 projects upgrade to v4")
    upgraded = copy.deepcopy(project)
    upgraded["schema_version"] = 4
    upgraded["governance"] = build_governance(project["hierarchy"],
                                              project.get("governance"))
    upgraded["relationships"] = relationships_from_topology(project["topology"])
    return upgraded
