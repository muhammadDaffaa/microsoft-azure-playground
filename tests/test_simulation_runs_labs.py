"""M1.4 simulation-run persistence + Milestone 3 MVP labs API.

Covers: every diagnostics kind persists session-scoped with run_id,
list/detail/replay contract, latest-100 cap, other-session 404, and all
seven labs in initial + solved states (solved variants built here by
editing the lab's initial topology, as a learner would).
"""
import copy
import os
import sys
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_simcore import topo

LAB_IDS = ["basic-vnet", "nsg-blocking", "nsg-troubleshooting",
           "route-table-udr", "cidr-overlap", "hub-spoke", "hybrid-vpn",
           "application-security-groups",
           "azure-firewall-default-deny",
           "nic-nsg-troubleshooting", "stopped-vm-failure"]


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    # Persistence/cap tests make >120 simulate calls in a minute.
    monkeypatch.setenv("RATE_LIMIT_SIMULATE_PER_MIN", "100000")
    monkeypatch.setenv("RATE_LIMIT_WRITE_PER_MIN", "100000")


def client():
    return TestClient(app)


def lab_detail(c, lab_id):
    r = c.get(f"/api/mvp-labs/{lab_id}")
    assert r.status_code == 200, r.text
    return r.json()


def validate(c, lab_id, topology, answers=None):
    body = {"topology": topology}
    if answers is not None:
        body["answers"] = answers
    r = c.post(f"/api/mvp-labs/{lab_id}/validate", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def by_id(topology, rid):
    return next(r for r in topology["resources"] if r["id"] == rid)


def renamed_topology(topology):
    """Same topology with every resource id AND name changed, as a canvas
    rename/recreate produces; references and connections follow."""
    renamed = copy.deepcopy(topology)
    mapping = {r["id"]: f"res-{i}"
               for i, r in enumerate(renamed["resources"])}
    for i, resource in enumerate(renamed["resources"]):
        resource["id"] = mapping[resource["id"]]
        resource["name"] = f"renamed-{i}"
        if resource.get("parent_id") in mapping:
            resource["parent_id"] = mapping[resource["parent_id"]]
        for key, value in list(resource["config"].items()):
            if isinstance(value, str) and value in mapping:
                resource["config"][key] = mapping[value]
            elif isinstance(value, list):
                resource["config"][key] = [
                    mapping.get(entry, entry) if isinstance(entry, str)
                    else entry for entry in value]
    for conn in renamed.get("connections") or []:
        conn["from"] = mapping.get(conn["from"], conn["from"])
        conn["to"] = mapping.get(conn["to"], conn["to"])
        conn["id"] = f"conn-{conn['id']}"
    return renamed


def checks_by_id(result):
    return {c["id"]: c for c in result["checks"]}


# --- Labs API contract ------------------------------------------------------

def test_mvp_labs_list_and_detail_contract():
    c = client()
    r = c.get("/api/mvp-labs")
    assert r.status_code == 200
    labs = r.json()["labs"]
    assert [lab["id"] for lab in labs] == LAB_IDS
    assert r.json()["count"] == 11  # + nic-nsg + stopped-vm (Phase 7)
    for summary in labs:
        assert summary["title"] and summary["objective"]
        assert summary["max_score"] == 100
        assert "initial_topology" not in summary  # summary stays light
        detail = lab_detail(c, summary["id"])
        for key in ("objective", "tasks", "hints", "initial_topology",
                    "request", "checks", "max_score"):
            assert detail[key], (summary["id"], key)
        assert sum(ch["points"] for ch in detail["checks"]) == 100
        assert all(ch["label"] and ch["points"] > 0
                   for ch in detail["checks"])
        # No fix/answer leak in the learner-facing detail.
        for leaked in ("intentional_mistake", "solution", "expected",
                       "expected_answers"):
            assert leaked not in detail
    blocking = lab_detail(c, "nsg-blocking")
    assert [f["id"] for f in blocking["answer_fields"]] == [
        "rule_name", "priority", "scope"]
    assert c.get("/api/mvp-labs/nope").status_code == 404
    assert c.post("/api/mvp-labs/nope/validate",
                  json={"topology": topo()}).status_code == 404


# --- Seven labs: initial + solved -------------------------------------------

def test_lab1_basic_vnet_initial_passes():
    c = client()
    detail = lab_detail(c, "basic-vnet")
    result = validate(c, "basic-vnet", detail["initial_topology"])
    assert result["passed"] is True and result["score"] == 100
    assert result["simulation"]["outcome"] == "delivered"
    assert result["run_id"] >= 1 and result["snapshot_hash"]
    assert result["engine_version"]
    assert result["completion_report"]["passed"] is True


def test_lab2_nsg_blocking_needs_identification():
    c = client()
    detail = lab_detail(c, "nsg-blocking")
    # Initial: denied, identification checks fail without answers.
    result = validate(c, "nsg-blocking", detail["initial_topology"])
    assert result["simulation"]["outcome"] == "denied"
    assert result["passed"] is False and result["score"] == 40
    assert checks_by_id(result)["traffic-denied"]["passed"] is True
    # Wrong answers fail and the check detail must not reveal the answer.
    wrong = validate(c, "nsg-blocking", detail["initial_topology"],
                     {"rule_name": "Nope", "priority": 999, "scope": "nic"})
    assert wrong["passed"] is False
    for check_id in ("rule-name", "rule-priority", "rule-scope"):
        assert checks_by_id(wrong)[check_id]["passed"] is False
        assert "DenyPingFromWeb" not in checks_by_id(wrong)[check_id]["detail"]
        assert "200" not in checks_by_id(wrong)[check_id]["detail"]
    # Correct identification (name/priority/scope) passes.
    solved = validate(c, "nsg-blocking", detail["initial_topology"],
                      {"rule_name": "DenyPingFromWeb", "priority": 200,
                       "scope": "subnet"})
    assert solved["passed"] is True and solved["score"] == 100


def test_lab3_nsg_troubleshooting_fix_delivers():
    c = client()
    detail = lab_detail(c, "nsg-troubleshooting")
    initial = validate(c, "nsg-troubleshooting", detail["initial_topology"])
    assert initial["simulation"]["outcome"] == "denied"
    assert initial["passed"] is False
    # Solved variant: outrank the deny with an allow rule.
    fixed = copy.deepcopy(detail["initial_topology"])
    rules = by_id(fixed, "nsg-app")["config"]["rules"]
    rules.insert(0, {"name": "AllowPingFromWeb", "priority": 100,
                     "direction": "inbound", "protocol": "icmp",
                     "source": "10.0.1.0/24", "destination": "*",
                     "source_port": "*", "destination_port": "*",
                     "access": "Allow"})
    solved = validate(c, "nsg-troubleshooting", fixed)
    assert solved["simulation"]["outcome"] == "delivered"
    assert solved["passed"] is True and solved["score"] == 100


def test_lab4_route_table_udr_via_appliance():
    c = client()
    detail = lab_detail(c, "route-table-udr")
    initial = validate(c, "route-table-udr", detail["initial_topology"])
    # Delivered directly at first, but not via the appliance / UDR.
    assert initial["simulation"]["outcome"] == "delivered"
    assert initial["passed"] is False
    assert checks_by_id(initial)["via-appliance"]["passed"] is False
    assert checks_by_id(initial)["effective-route-udr"]["passed"] is False
    # Solved variant: UDR via appliance + associate table with sn-web.
    fixed = copy.deepcopy(detail["initial_topology"])
    by_id(fixed, "rt-1")["config"]["routes"] = [
        {"name": "ViaNva", "prefix": "10.0.2.0/24",
         "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.3.4"}]
    by_id(fixed, "sn-web")["config"]["route_table_id"] = "rt-1"
    solved = validate(c, "route-table-udr", fixed)
    assert solved["simulation"]["outcome"] == "delivered"
    assert solved["passed"] is True and solved["score"] == 100
    assert "udr" in checks_by_id(solved)["effective-route-udr"]["detail"]


def test_lab5_cidr_overlap_invalid_then_renumbered():
    c = client()
    detail = lab_detail(c, "cidr-overlap")
    # Initial overlap grades as a validation result, not a crash/422.
    initial = validate(c, "cidr-overlap", detail["initial_topology"])
    assert initial["passed"] is False
    assert initial["simulation"]["outcome"] == "invalid-configuration"
    findings = initial["simulation"]["findings"]
    assert any(f["code"] == "connection-overlap" for f in findings)
    assert checks_by_id(initial)["no-overlap"]["passed"] is False
    assert "overlap" in checks_by_id(initial)["no-overlap"]["detail"]
    # Solved variant: renumber vnet-b + subnet + NIC together.
    fixed = copy.deepcopy(detail["initial_topology"])
    by_id(fixed, "vnet-b")["config"]["address_spaces"] = ["10.1.0.0/16"]
    by_id(fixed, "sn-b")["config"]["prefix"] = "10.1.1.0/24"
    by_id(fixed, "nic-b")["config"]["private_ip"] = "10.1.1.4"
    solved = validate(c, "cidr-overlap", fixed)
    assert solved["simulation"]["outcome"] == "delivered"
    assert solved["passed"] is True and solved["score"] == 100


def test_lab6_hub_spoke_non_transitive_then_udrs():
    c = client()
    detail = lab_detail(c, "hub-spoke")
    initial = validate(c, "hub-spoke", detail["initial_topology"])
    assert initial["simulation"]["outcome"] == "no-route"
    assert "non-transitive" in initial["simulation"]["explanation"]
    assert initial["passed"] is False
    # Solved variant: UDR via hub appliance in both spokes.
    fixed = copy.deepcopy(detail["initial_topology"])
    for rt, subnet, prefix in (("rt-a", "sn-a", "10.2.0.0/16"),
                               ("rt-b", "sn-b", "10.1.0.0/16")):
        fixed["resources"].append(
            {"id": rt, "type": "azure.routeTable", "parent_id": None,
             "config": {"routes": [
                 {"name": "ViaHub", "prefix": prefix,
                  "next_hop_type": "VirtualAppliance",
                  "next_hop_ip": "10.0.1.10"}]}})
        by_id(fixed, subnet)["config"]["route_table_id"] = rt
    solved = validate(c, "hub-spoke", fixed)
    assert solved["simulation"]["outcome"] == "delivered", \
        solved["simulation"]["explanation"]
    assert solved["passed"] is True and solved["score"] == 100


def test_lab7_hybrid_vpn_prefix_restored():
    c = client()
    detail = lab_detail(c, "hybrid-vpn")
    initial = validate(c, "hybrid-vpn", detail["initial_topology"])
    assert initial["simulation"]["outcome"] == "no-route"
    assert initial["passed"] is False
    assert checks_by_id(initial)["gateway-route"]["passed"] is False
    # Solved variant: LNG advertises the on-premises prefix again.
    fixed = copy.deepcopy(detail["initial_topology"])
    by_id(fixed, "lng-1")["config"]["address_prefixes"] = ["192.168.10.0/24"]
    solved = validate(c, "hybrid-vpn", fixed)
    assert solved["simulation"]["outcome"] == "delivered", \
        solved["simulation"]["explanation"]
    assert any(e["kind"] == "tunnel" for e in solved["simulation"]["events"])
    assert solved["passed"] is True and solved["score"] == 100


def test_lab_validate_invalid_topology_grades_not_crashes():
    c = client()
    detail = lab_detail(c, "basic-vnet")
    broken = copy.deepcopy(detail["initial_topology"])
    by_id(broken, "sn-web")["config"]["prefix"] = "10.9.1.0/24"  # outside
    result = validate(c, "basic-vnet", broken)
    assert result["passed"] is False
    assert result["simulation"]["outcome"] == "invalid-configuration"
    assert result["simulation"]["findings"]
    # Structurally malformed submissions also grade, with a persisted run.
    for junk in ({"resources": "nope"}, {"resources": [42]}, None, []):
        result = validate(c, "basic-vnet", junk)
        assert result["passed"] is False
        assert result["simulation"]["outcome"] == "invalid-configuration"
        assert result["run_id"] >= 1
        assert all(not ch["passed"] for ch in result["checks"])


def test_lab_renamed_ids_and_names_basic_vnet():
    c = client()
    detail = lab_detail(c, "basic-vnet")
    result = validate(c, "basic-vnet",
                      renamed_topology(detail["initial_topology"]))
    assert result["passed"] is True and result["score"] == 100
    assert result["simulation"]["outcome"] == "delivered"
    # Request was remapped onto the renamed endpoints, not vm-a/vm-b.
    request = result["simulation"]["request"]
    assert request["source"] != "vm-a"
    assert request["destination"] != "vm-b"


def test_lab_renamed_ids_and_names_route_table_and_hub_spoke():
    c = client()
    # Route-table UDR solved, then every id/name changed: the appliance
    # hop and effective-route checks resolve structurally.
    detail = lab_detail(c, "route-table-udr")
    fixed = copy.deepcopy(detail["initial_topology"])
    by_id(fixed, "rt-1")["config"]["routes"] = [
        {"name": "ViaNva", "prefix": "10.0.2.0/24",
         "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.3.4"}]
    by_id(fixed, "sn-web")["config"]["route_table_id"] = "rt-1"
    result = validate(c, "route-table-udr", renamed_topology(fixed))
    assert result["passed"] is True and result["score"] == 100
    assert checks_by_id(result)["via-appliance"]["passed"] is True
    assert checks_by_id(result)["effective-route-udr"]["passed"] is True
    # Hub-spoke: intentional mistake still fails renamed, solved passes.
    detail = lab_detail(c, "hub-spoke")
    initial = validate(c, "hub-spoke",
                       renamed_topology(detail["initial_topology"]))
    assert initial["simulation"]["outcome"] == "no-route"
    assert initial["passed"] is False
    fixed = copy.deepcopy(detail["initial_topology"])
    for rt, subnet, prefix in (("rt-a", "sn-a", "10.2.0.0/16"),
                               ("rt-b", "sn-b", "10.1.0.0/16")):
        fixed["resources"].append(
            {"id": rt, "type": "azure.routeTable", "parent_id": None,
             "config": {"routes": [
                 {"name": "ViaHub", "prefix": prefix,
                  "next_hop_type": "VirtualAppliance",
                  "next_hop_ip": "10.0.1.10"}]}})
        by_id(fixed, subnet)["config"]["route_table_id"] = rt
    result = validate(c, "hub-spoke", renamed_topology(fixed))
    assert result["passed"] is True and result["score"] == 100
    assert checks_by_id(result)["via-hub-appliance"]["passed"] is True


def test_lab_renamed_ids_and_names_hybrid_vpn_and_cidr_overlap():
    c = client()
    # Hybrid VPN: renamed initial still no-route; solved (LNG prefix
    # restored) passes with tunnel + gateway-route checks resolved.
    detail = lab_detail(c, "hybrid-vpn")
    initial = validate(c, "hybrid-vpn",
                       renamed_topology(detail["initial_topology"]))
    assert initial["simulation"]["outcome"] == "no-route"
    assert initial["passed"] is False
    fixed = copy.deepcopy(detail["initial_topology"])
    by_id(fixed, "lng-1")["config"]["address_prefixes"] = ["192.168.10.0/24"]
    result = validate(c, "hybrid-vpn", renamed_topology(fixed))
    assert result["passed"] is True and result["score"] == 100
    assert checks_by_id(result)["tunnel-event"]["passed"] is True
    assert checks_by_id(result)["gateway-route"]["passed"] is True
    # CIDR overlap solved by renumbering vnet-b, then renamed: the
    # renumbered side resolves via its peering/parent structure even
    # though its CIDRs and NIC address all changed.
    detail = lab_detail(c, "cidr-overlap")
    fixed = copy.deepcopy(detail["initial_topology"])
    by_id(fixed, "vnet-b")["config"]["address_spaces"] = ["10.1.0.0/16"]
    by_id(fixed, "sn-b")["config"]["prefix"] = "10.1.1.0/24"
    by_id(fixed, "nic-b")["config"]["private_ip"] = "10.1.1.4"
    result = validate(c, "cidr-overlap", renamed_topology(fixed))
    assert result["passed"] is True and result["score"] == 100
    assert checks_by_id(result)["peering-present"]["passed"] is True


def test_lab_renamed_nsg_blocking_still_identifies_rule():
    c = client()
    detail = lab_detail(c, "nsg-blocking")
    result = validate(c, "nsg-blocking",
                      renamed_topology(detail["initial_topology"]),
                      {"rule_name": "DenyPingFromWeb", "priority": 200,
                       "scope": "subnet"})
    assert result["simulation"]["outcome"] == "denied"
    assert result["passed"] is True and result["score"] == 100


def test_lab_missing_or_ambiguous_endpoint_fails_honestly():
    c = client()
    detail = lab_detail(c, "basic-vnet")
    renamed = renamed_topology(detail["initial_topology"])
    destination = next(r for r in renamed["resources"]
                       if r["type"] == "azure.virtualMachine"
                       and r["config"].get("nic_id")
                       and by_id(renamed, r["config"]["nic_id"])
                       ["config"]["private_ip"] == "10.0.2.4")
    destination_nic = by_id(renamed, destination["config"]["nic_id"])
    # Missing endpoint: destination VM+NIC deleted. Grades as failed
    # checks with the topology's own partial credit, not a crash.
    missing = copy.deepcopy(renamed)
    missing["resources"] = [
        r for r in missing["resources"]
        if r["id"] not in (destination["id"], destination_nic["id"])]
    result = validate(c, "basic-vnet", missing)
    assert result["passed"] is False and result["score"] == 25
    assert result["simulation"]["outcome"] == "invalid-configuration"
    assert "could not uniquely identify" in \
        result["simulation"]["explanation"]
    assert checks_by_id(result)["ping-delivered"]["passed"] is False
    assert checks_by_id(result)["topology-valid"]["passed"] is True
    # Ambiguous endpoint: two indistinguishable destination VMs in the
    # app subnet (same name/parent, neither at the initial address).
    ambiguous = copy.deepcopy(renamed)
    by_id(ambiguous, destination_nic["id"])["config"]["private_ip"] = \
        "10.0.2.5"
    ambiguous["resources"] += [
        {"id": "nic-clone", "type": "azure.networkInterface",
         "parent_id": destination["parent_id"], "name": "clone-nic",
         "config": {"private_ip": "10.0.2.6"}},
        {"id": "vm-clone", "type": "azure.virtualMachine",
         "parent_id": destination["parent_id"],
         "name": destination["name"], "config": {"nic_id": "nic-clone"}}]
    result = validate(c, "basic-vnet", ambiguous)
    assert result["passed"] is False and result["score"] == 25
    assert result["simulation"]["outcome"] == "invalid-configuration"
    assert "could not uniquely identify" in \
        result["simulation"]["explanation"]
    assert checks_by_id(result)["ping-delivered"]["passed"] is False
    # A replacement VM in the wrong (source) subnet is not the lab
    # destination, however deliverable a ping to it would be.
    wrong_subnet = copy.deepcopy(missing)
    source_subnet = next(r["parent_id"] for r in renamed["resources"]
                         if r["type"] == "azure.virtualMachine"
                         and r["id"] != destination["id"])
    wrong_subnet["resources"] += [
        {"id": "nic-other", "type": "azure.networkInterface",
         "parent_id": source_subnet, "name": "other-nic",
         "config": {"private_ip": "10.0.1.5"}},
        {"id": "vm-other", "type": "azure.virtualMachine",
         "parent_id": source_subnet, "name": "other-vm",
         "config": {"nic_id": "nic-other"}}]
    result = validate(c, "basic-vnet", wrong_subnet)
    assert result["passed"] is False
    assert checks_by_id(result)["ping-delivered"]["passed"] is False


# --- Diagnostics persistence (M1.4) -----------------------------------------

DIAGNOSTICS = [
    ("ping", {"source": "nic-a", "destination": "nic-b"}, "delivered"),
    ("traceroute", {"source": "nic-a", "destination": "nic-b"}, "delivered"),
    ("tcp", {"source": "nic-a", "destination": "nic-b",
             "destination_port": 443}, "delivered"),
    ("http", {"source": "nic-a", "destination_host": "app.contoso.local"},
     "delivered"),
    ("dns", {"source": "vnet-a", "destination_host": "nope.local"},
     "dns-failure"),
    ("effective-routes", {"subnet_id": "sn-web",
                          "destination_ip": "10.0.2.4"}, "ok"),
    ("nsg-trace", {"endpoint_id": "nic-b", "direction": "inbound",
                   "packet": {"protocol": "icmp", "src_ip": "10.0.1.4",
                              "dst_ip": "10.0.2.4", "src_port": None,
                              "dst_port": None}}, "allow"),
]


def test_every_diagnostic_persists_with_run_id():
    c = client()
    for kind, fields, outcome in DIAGNOSTICS:
        topology = topo()
        if kind == "http":  # hostname needs a linked private DNS zone
            topology["resources"].append(
                {"id": "zone-1", "type": "azure.privateDnsZone",
                 "config": {"linked_vnet_ids": ["vnet-a"],
                            "records": {"app.contoso.local": "10.0.2.4"}}})
            by_id(topology, "nic-b")["config"]["listening_ports"] = [80]
        r = c.post(f"/api/diagnostics/{kind}",
                   json={"topology": topology, **fields})
        assert r.status_code == 200, (kind, r.text)
        body = r.json()
        assert body["run_id"] >= 1 and body["snapshot_hash"]
        assert body["engine_version"]
        detail = c.get(f"/api/simulation-runs/{body['run_id']}")
        assert detail.status_code == 200
        run = detail.json()
        assert run["kind"] == kind and run["outcome"] == outcome
        assert run["lab_id"] is None and run["replay_of"] is None
        assert run["topology"] == topology
        for key, value in fields.items():
            assert run["request"][key] == value
        assert run["snapshot_hash"] == body["snapshot_hash"]
        assert run["engine_version"] == body["engine_version"]
        assert run["created_at"] > 0
        stored = dict(body)
        stored.pop("run_id")
        assert run["result"] == stored  # full result, minus run_id


def test_failed_diagnostic_persists_nothing():
    c = client()
    before = {r["id"] for r in
              c.get("/api/simulation-runs", params={"limit": 100}).json()["runs"]}
    bad = topo()
    bad["resources"][1]["config"]["prefix"] = "10.9.1.0/24"
    r = c.post("/api/diagnostics/ping",
               json={"topology": bad, "source": "nic-a",
                     "destination": "nic-b"})
    assert r.status_code == 422
    after = {r["id"] for r in
             c.get("/api/simulation-runs", params={"limit": 100}).json()["runs"]}
    assert after == before


def test_simulation_runs_list_summaries_and_limit():
    c = client()
    ids = []
    for _ in range(3):
        r = c.post("/api/diagnostics/ping",
                   json={"topology": topo(), "source": "nic-a",
                         "destination": "nic-b"})
        ids.append(r.json()["run_id"])
    runs = c.get("/api/simulation-runs", params={"limit": 2}).json()["runs"]
    assert len(runs) == 2
    assert [r["id"] for r in runs] == ids[-2:][::-1]  # newest first
    summary = runs[0]
    assert summary["kind"] == "ping" and summary["outcome"] == "delivered"
    assert "topology" not in summary and "result" not in summary
    assert c.get("/api/simulation-runs/999999999").status_code == 404


def test_replay_diagnostic_and_lab_validation():
    c = client()
    r = c.post("/api/diagnostics/ping",
               json={"topology": topo(), "source": "nic-a",
                     "destination": "nic-b"})
    original_id = r.json()["run_id"]
    replay = c.post(f"/api/simulation-runs/{original_id}/replay")
    assert replay.status_code == 200, replay.text
    body = replay.json()
    assert body["matches_original"] is True
    assert body["replay_of"] == original_id
    assert body["run_id"] != original_id
    assert body["outcome"] == "delivered"
    assert body["replay_comparison"] == {
        "snapshot_hash": True, "outcome": True, "result": True,
        "events": True}
    # Replay persisted as its own run pointing back at the original.
    stored = c.get(f"/api/simulation-runs/{body['run_id']}").json()
    assert stored["replay_of"] == original_id and stored["kind"] == "ping"
    # Lab validation replay: checks/score compared too.
    detail = lab_detail(c, "nsg-blocking")
    validation = validate(c, "nsg-blocking", detail["initial_topology"],
                          {"rule_name": "DenyPingFromWeb", "priority": 200,
                           "scope": "subnet"})
    run = c.get(f"/api/simulation-runs/{validation['run_id']}").json()
    assert run["kind"] == "lab-validation"
    assert run["lab_id"] == "nsg-blocking" and run["outcome"] == "passed"
    assert run["request"]["answers"]["rule_name"] == "DenyPingFromWeb"
    replay = c.post(f"/api/simulation-runs/{validation['run_id']}/replay")
    body = replay.json()
    assert body["matches_original"] is True and body["passed"] is True
    assert body["replay_comparison"]["checks"] is True
    assert body["replay_comparison"]["score"] is True
    assert c.post("/api/simulation-runs/999999999/replay").status_code == 404


def test_simulation_runs_session_isolation(monkeypatch):
    monkeypatch.setenv("PUBLIC_SESSIONS", "1")
    a, b = client(), client()
    r = a.post("/api/diagnostics/ping",
               json={"topology": topo(), "source": "nic-a",
                     "destination": "nic-b"})
    run_id = r.json()["run_id"]
    assert run_id in [x["id"] for x in
                      a.get("/api/simulation-runs").json()["runs"]]
    # Other browser session: not listed, detail/replay 404.
    assert run_id not in [x["id"] for x in
                          b.get("/api/simulation-runs").json()["runs"]]
    assert b.get(f"/api/simulation-runs/{run_id}").status_code == 404
    assert b.post(f"/api/simulation-runs/{run_id}/replay").status_code == 404
    # Lab validations are scoped the same way.
    detail = lab_detail(a, "basic-vnet")
    validation = validate(a, "basic-vnet", detail["initial_topology"])
    assert b.get(f"/api/simulation-runs/{validation['run_id']}"
                 ).status_code == 404


def test_simulation_runs_cap_latest_100_per_session(monkeypatch):
    monkeypatch.setenv("PUBLIC_SESSIONS", "1")
    c = client()
    ids = []
    for _ in range(105):
        r = c.post("/api/diagnostics/ping",
                   json={"topology": topo(), "source": "nic-a",
                         "destination": "nic-b"})
        assert r.status_code == 200, r.text
        ids.append(r.json()["run_id"])
    runs = c.get("/api/simulation-runs", params={"limit": 100}).json()["runs"]
    assert len(runs) == 100
    assert runs[0]["id"] == ids[-1] and runs[-1]["id"] == ids[5]
    # Oldest five evicted; newest still readable.
    for evicted in ids[:5]:
        assert c.get(f"/api/simulation-runs/{evicted}").status_code == 404
    assert c.get(f"/api/simulation-runs/{ids[-1]}").status_code == 200
