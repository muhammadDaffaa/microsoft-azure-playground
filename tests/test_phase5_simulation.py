"""Phase 5 Network Simulation MVP acceptance set (24 Dec 2026).

Locked scenarios from the master prompt: allow, deny, rule priority,
subnet-level NSG, NIC-level NSG, missing route, unsupported scenario.
Changing a decisive NSG rule must flip the result. Every result carries
the structured summary (source/destination/protocol/port/routes/rules/
decision/limitations); NETWORK_ALLOWED never claims app connectivity.
"""
import copy

from app.simcore import simulate_request, tcp_test
from tests.test_simcore import rule, topo
from tests.test_traffic import hub_spoke, with_nsg


def _nic_nsg(t, rules, nic="nic-b"):
    t["resources"].append({"id": "nsg-nic", "type": "azure.networkSecurityGroup",
                           "config": {"rules": rules}})
    for r in t["resources"]:
        if r["id"] == nic:
            r["config"]["nsg_id"] = "nsg-nic"
    return t


def test_allow_tcp443_summary_fields():
    r = tcp_test(topo(), "nic-a", "nic-b", 443)
    assert r["outcome"] == "delivered"
    assert r["network_decision"] == "NETWORK_ALLOWED"
    s = r["summary"]
    assert s["source"] == "nic-a" and s["destination"] == "nic-b"
    assert s["protocol"] == "tcp" and s["destination_port"] == 443
    assert s["evaluated_routes"] and s["evaluated_rules"]
    assert s["deciding_rule"] is None
    assert s["decision"] == "NETWORK_ALLOWED" and s["limitations"]
    assert any(e["kind"] == "stateful-return" for e in r["events"])


def test_deny_subnet_nsg_decisive_rule_flips():
    t = with_nsg(topo(), [rule("DenyHttps", 100, source="10.0.1.0/24",
                               destination_port="443")])
    r = tcp_test(t, "nic-a", "nic-b", 443)
    assert r["outcome"] == "denied"
    assert r["network_decision"] == "NETWORK_DENIED"
    assert r["application_outcome"] is None
    deciding = r["summary"]["deciding_rule"]
    assert deciding["scope"] == "subnet"
    assert deciding["rule"]["name"] == "DenyHttps"
    assert deciding["rule"]["priority"] == 100
    # Same topology, decisive rule removed -> delivered. Nothing else changed.
    t2 = copy.deepcopy(t)
    t2["resources"][-1]["config"]["rules"] = []
    assert tcp_test(t2, "nic-a", "nic-b", 443)["outcome"] == "delivered"
    # Port specificity: deny is 443-only, TCP 80 still passes.
    assert tcp_test(t, "nic-a", "nic-b", 80)["outcome"] == "delivered"


def test_rule_priority_lower_number_wins():
    t = with_nsg(topo(), [
        rule("DenyHttps", 200, source="10.0.1.0/24", destination_port="443"),
        rule("AllowHttps", 100, access="Allow", source="10.0.1.0/24",
             destination_port="443")])
    assert tcp_test(t, "nic-a", "nic-b", 443)["outcome"] == "delivered"
    # Swap priorities: deny now evaluated first and wins.
    t["resources"][-1]["config"]["rules"][0]["priority"] = 100
    t["resources"][-1]["config"]["rules"][1]["priority"] = 200
    r = tcp_test(t, "nic-a", "nic-b", 443)
    assert r["outcome"] == "denied"
    assert r["summary"]["deciding_rule"]["rule"]["name"] == "DenyHttps"


def test_nic_level_nsg_denies_after_subnet_allows():
    t = _nic_nsg(topo(), [rule("DenyNic", 100, source="10.0.1.0/24",
                               destination_port="443")])
    r = tcp_test(t, "nic-a", "nic-b", 443)
    assert r["outcome"] == "denied"
    assert r["summary"]["deciding_rule"]["scope"] == "nic"
    scopes = [(x["direction"], x["scope"]) for x in r["summary"]["evaluated_rules"]]
    assert ("inbound", "subnet") in scopes and ("inbound", "nic") in scopes


def test_missing_route_is_denied_with_reason():
    r = tcp_test(hub_spoke(), "nic-a", "nic-b", 443)
    assert r["outcome"] == "no-route"
    assert r["network_decision"] == "NETWORK_DENIED"
    assert "non-transitive" in r["explanation"]
    assert r["summary"]["evaluated_routes"]


def test_unsupported_scenario_never_invented():
    r = simulate_request(topo(), {"kind": "bgp", "source": "nic-a",
                                  "destination": "nic-b"})
    assert r["outcome"] == "unsupported-scenario"
    assert r["network_decision"] == "UNSUPPORTED_SCENARIO"
    assert r["application_outcome"] is None
    assert "not modelled" in r["explanation"]
    assert r["summary"]["decision"] == "UNSUPPORTED_SCENARIO"


def test_indeterminate_missing_destination():
    r = tcp_test(topo(), "nic-a", "nic-ghost", 443)
    assert r["outcome"] == "invalid-configuration"
    assert r["network_decision"] == "INDETERMINATE"
    assert "MISSING" in r["explanation"]
