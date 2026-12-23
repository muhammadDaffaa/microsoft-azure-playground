"""Application security groups (after-MVP tranche, 23 Dec 2026).

Behaviour basis: Microsoft Learn "Implement application security groups"
(checked 23 Dec 2026) — ASGs group VM NICs by workload; NSG rules name
an ASG as source/destination instead of addresses; all NICs in one ASG
must be in the same VNet.
"""
import copy

from app.labs import get_lab, list_labs, public_lab, validate_lab
from app.simcore import simulate_request, validate_topology
from app.simcore.nsg import evaluate_nsg, validate_rules


def _topology():
    lab = get_lab("application-security-groups")
    return copy.deepcopy(lab["initial_topology"])


def _nic(topology, nic_id):
    return next(r for r in topology["resources"] if r["id"] == nic_id)


def test_asg_lab_initial_denied_then_membership_delivers():
    lab = get_lab("application-security-groups")
    initial = validate_lab(lab["id"], _topology())
    assert initial["simulation"]["outcome"] == "denied"
    assert not initial["passed"]

    fixed = _topology()
    _nic(fixed, "nic-b")["config"]["asg_ids"] = ["asg-app"]
    result = validate_lab(lab["id"], fixed)
    assert result["passed"], result["checks"]
    assert result["score"] == result["max_score"] == 100
    assert result["simulation"]["outcome"] == "delivered"


def test_asg_rule_matches_members_only_not_subnet_neighbours():
    # Same subnet, same NSG: member allowed, non-member falls to deny.
    rules = [
        {"name": "AllowAsg", "priority": 100, "direction": "inbound",
         "protocol": "tcp", "source": "*", "destination": "*",
         "destination_asg_ids": ["asg-app"], "source_port": "*",
         "destination_port": "443", "access": "Allow"},
        {"name": "DenyRest", "priority": 200, "direction": "inbound",
         "protocol": "tcp", "source": "*", "destination": "*",
         "source_port": "*", "destination_port": "443",
         "access": "Deny"},
    ]
    base = {"protocol": "tcp", "src_ip": "10.0.1.4", "dst_ip": "10.0.2.4",
            "src_port": 50000, "dst_port": 443}
    member = evaluate_nsg(rules, "inbound",
                          {**base, "dst_asg_ids": ["asg-app"]})
    assert member["decision"] == "allow"
    assert member["rule"]["name"] == "AllowAsg"
    assert "ASG membership" in member["explanation"]
    neighbour = evaluate_nsg(rules, "inbound",
                             {**base, "dst_asg_ids": []})
    assert neighbour["decision"] == "deny"
    assert neighbour["rule"]["name"] == "DenyRest"


def test_asg_source_membership_and_rule_validation():
    assert validate_rules([
        {"name": "Ok", "priority": 100, "direction": "outbound",
         "protocol": "tcp", "source": "*", "destination": "*",
         "source_asg_ids": ["asg-web"], "source_port": "*",
         "destination_port": "443", "access": "Allow"}]) == []
    findings = validate_rules([
        {"name": "Bad", "priority": 100, "direction": "outbound",
         "protocol": "tcp", "source": "*", "destination": "*",
         "source_asg_ids": "asg-web", "source_port": "*",
         "destination_port": "443", "access": "Allow"}])
    assert any("source_asg_ids" in f for f in findings)


def test_asg_members_must_share_one_vnet():
    topology = _topology()
    topology["resources"] += [
        {"id": "vnet-b", "type": "azure.virtualNetwork", "parent_id": None,
         "config": {"address_spaces": ["10.1.0.0/16"]}},
        {"id": "sn-b", "type": "azure.subnet", "parent_id": "vnet-b",
         "config": {"prefix": "10.1.1.0/24"}},
        {"id": "nic-c", "type": "azure.networkInterface",
         "parent_id": "sn-b",
         "config": {"private_ip": "10.1.1.4", "asg_ids": ["asg-web"]}},
    ]
    codes = {f["code"] for f in validate_topology(topology)}
    assert "asg-multiple-vnets" in codes


def test_asg_missing_reference_is_finding_not_crash():
    topology = _topology()
    _nic(topology, "nic-b")["config"]["asg_ids"] = ["asg-ghost"]
    codes = {f["code"] for f in validate_topology(topology)}
    assert "association-missing" in codes
    result = simulate_request(
        topology, {"kind": "tcp", "source": "vm-a",
                   "destination": "vm-b", "destination_port": 443})
    assert result["outcome"] == "invalid-configuration"


def test_asg_lab_listed_and_public_detail_hides_mistake():
    assert "application-security-groups" in {l["id"] for l in list_labs()}
    detail = public_lab(get_lab("application-security-groups"))
    assert "intentional_mistake" not in detail
    assert detail["max_score"] == 100
