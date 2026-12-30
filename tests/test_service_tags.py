"""M3 service-tag registry: common tags beyond VirtualNetwork /
Internet / AzureLoadBalancer, regional Tag.Region parsing, modelled
matching via topology service_tag_prefixes, and explicit INDETERMINATE
results when a tag has no modelled prefixes (never silent allow/deny
on invented ranges).

Basis: Microsoft Learn "Azure service tags overview" (checked
27 Dec 2026) — tag = Microsoft-managed IP prefix group; Storage.WestUS
regional form; AzureCloud = all datacenter public IPs;
AzureLoadBalancer = 168.63.129.16; the Entra ID tag is named
AzureActiveDirectory. Regional scope per that table: AzureCloud,
Storage, Sql, AzureKeyVault, ApiManagement yes; AzureMonitor,
AzureTrafficManager, AzureResourceManager, AzureActiveDirectory no.
"""
import pytest

from app.connected import import_azure_snapshot
from app.simcore import (SERVICE_TAG_REGISTRY, SERVICE_TAGS,
                         evaluate_firewall_rules, simulate_request,
                         tag_match_state, validate_firewall_rules)
from app.simcore.diagnostics import nsg_trace
from app.simcore.nsg import evaluate_flow, evaluate_nsg, validate_rules
from app.simcore.routing import effective_routes, select_route
from app.simcore.topology import validate_topology

CTX = {"virtual_network_prefixes": ["10.0.0.0/16"]}
NEW_TAGS = ("AzureCloud", "Storage", "Sql", "AzureKeyVault",
            "AzureMonitor", "AzureTrafficManager", "ApiManagement",
            "AzureResourceManager", "AzureActiveDirectory")
REGIONAL = ("AzureCloud", "Storage", "Sql", "AzureKeyVault",
            "ApiManagement")
NON_REGIONAL = ("VirtualNetwork", "Internet", "AzureLoadBalancer",
                "AzureMonitor", "AzureTrafficManager",
                "AzureResourceManager", "AzureActiveDirectory")


def rule(**over):
    base = {"name": "TagRule", "priority": 100, "direction": "outbound",
            "access": "Deny", "protocol": "tcp", "source": "VirtualNetwork",
            "destination": "Storage", "source_port": "*",
            "destination_port": "443"}
    base.update(over)
    return base


def packet(src="10.0.1.4", dst="203.0.113.10", dport=443):
    return {"protocol": "tcp", "src_ip": src, "dst_ip": dst,
            "src_port": 50000, "dst_port": dport}


# ------------------------------------------------------------ registry

def test_registry_has_common_tags_with_learn_regional_scope():
    assert SERVICE_TAGS[:3] == ("VirtualNetwork", "Internet",
                                "AzureLoadBalancer")
    for tag in NEW_TAGS:
        assert tag in SERVICE_TAG_REGISTRY, tag
    for tag in REGIONAL:
        assert SERVICE_TAG_REGISTRY[tag]["regional"] is True, tag
    for tag in NON_REGIONAL:
        assert SERVICE_TAG_REGISTRY[tag]["regional"] is False, tag
    # Entra ID keeps its AzureActiveDirectory tag name; no Entra tag.
    assert "Entra" not in SERVICE_TAG_REGISTRY
    assert "Entra" in SERVICE_TAG_REGISTRY["AzureActiveDirectory"]["purpose"]


@pytest.mark.parametrize("tag", SERVICE_TAGS)
def test_validation_accepts_every_registry_tag(tag):
    assert validate_rules([rule(destination=tag)]) == []
    assert validate_rules([rule(source=tag, destination="*")]) == []


@pytest.mark.parametrize("tag", REGIONAL)
def test_validation_accepts_regional_form(tag):
    assert validate_rules([rule(destination=f"{tag}.WestUS")]) == []
    assert validate_rules([rule(destination=f"{tag}.SoutheastAsia")]) == []


@pytest.mark.parametrize("tag", NON_REGIONAL)
def test_validation_rejects_regional_suffix_without_regional_scope(tag):
    findings = validate_rules([rule(destination=f"{tag}.WestUS")])
    assert len(findings) == 1
    assert "does not support regional scope" in findings[0]


@pytest.mark.parametrize("bad", ["EntraID", "KeyVault", "AzureSQL",
                                 "storage", "FooBar", "Storage."])
def test_validation_rejects_unknown_tag_naming_known_registry(bad):
    findings = validate_rules([rule(destination=bad)])
    assert len(findings) == 1, findings
    assert "not a known service tag" in findings[0]
    assert "AzureActiveDirectory" in findings[0]  # known names listed
    if bad == "storage":
        assert "did you mean 'Storage'" in findings[0]


def test_validation_one_tag_per_field_still_applies():
    findings = validate_rules([rule(destination="Storage,Sql")])
    assert "multiple service tags" in findings[0]
    findings = validate_rules([rule(destination="Storage,203.0.113.0/24")])
    assert "only entry" in findings[0]


# ------------------------------------------------------- exact old tags

def test_exact_tags_unchanged():
    assert tag_match_state("VirtualNetwork", "10.0.2.4", CTX) is True
    assert tag_match_state("VirtualNetwork", "203.0.113.10", CTX) is False
    assert tag_match_state("Internet", "203.0.113.10", CTX) is True
    assert tag_match_state("Internet", "10.0.2.4", CTX) is False
    assert tag_match_state("Internet", "168.63.129.16", CTX) is False
    assert tag_match_state("AzureLoadBalancer", "168.63.129.16", CTX) is True
    assert tag_match_state("AzureLoadBalancer", "10.0.2.4", CTX) is False


# --------------------------------------------------- modelled matching

def test_unmodelled_tag_is_indeterminate_not_a_guess():
    for tag in NEW_TAGS:
        assert tag_match_state(tag, "203.0.113.10", CTX) is None, tag
    assert tag_match_state("Storage.WestUS", "203.0.113.10", CTX) is None


def test_modelled_base_prefixes_match_and_exclude():
    ctx = {**CTX, "service_tag_prefixes": {"Storage": ["203.0.113.0/24"]}}
    assert tag_match_state("Storage", "203.0.113.10", ctx) is True
    assert tag_match_state("Storage", "198.51.100.10", ctx) is False
    # A modelled base set does not resolve the regional subset.
    assert tag_match_state("Storage.WestUS", "203.0.113.10", ctx) is None


def test_modelled_regional_prefixes_are_partial_for_base_tag():
    ctx = {**CTX, "service_tag_prefixes":
           {"Storage.WestUS": ["203.0.113.0/24"]}}
    assert tag_match_state("Storage.WestUS", "203.0.113.10", ctx) is True
    assert tag_match_state("Storage.WestUS", "198.51.100.10", ctx) is False
    assert tag_match_state("Storage", "203.0.113.10", ctx) is True
    # Outside the modelled region the base tag stays indeterminate.
    assert tag_match_state("Storage", "198.51.100.10", ctx) is None
    assert tag_match_state("Storage.EastUS", "203.0.113.10", ctx) is None


def test_azurecloud_matches_modelled_service_prefixes_partially():
    ctx = {**CTX, "service_tag_prefixes": {"Storage": ["203.0.113.0/24"]}}
    assert tag_match_state("AzureCloud", "203.0.113.10", ctx) is True
    assert tag_match_state("AzureCloud", "198.51.100.10", ctx) is None
    modelled = {**CTX, "service_tag_prefixes":
                {"AzureCloud": ["203.0.113.0/24"]}}
    assert tag_match_state("AzureCloud", "198.51.100.10", modelled) is False
    # Datacenter public IPs only: private space never matches.
    assert tag_match_state("AzureCloud", "10.0.2.4", CTX) is False
    assert tag_match_state("AzureCloud", "192.168.1.4", modelled) is False


# ------------------------------------------------------ NSG evaluation

def test_unmodelled_deny_rule_is_indeterminate_vs_default_allow():
    res = evaluate_nsg([rule()], "outbound", packet(), CTX)
    assert res["decision"] == "indeterminate"
    assert res["rule"] is None
    assert res["indeterminate_rules"][0]["name"] == "TagRule"
    assert res["indeterminate_rules"][0]["service_tags"] == ["Storage"]
    assert "INDETERMINATE" in res["explanation"]
    assert "service_tag_prefixes" in res["explanation"]


def test_modelled_deny_rule_denies_and_non_member_allows():
    ctx = {**CTX, "service_tag_prefixes": {"Storage": ["203.0.113.0/24"]}}
    res = evaluate_nsg([rule()], "outbound", packet(), ctx)
    assert res["decision"] == "deny" and res["rule"]["name"] == "TagRule"
    res = evaluate_nsg([rule()], "outbound",
                       packet(dst="198.51.100.10"), ctx)
    assert res["decision"] == "allow"
    assert res["rule"]["name"] == "AllowInternetOutBound"
    assert res["indeterminate_rules"] == []


def test_same_access_indeterminate_rule_keeps_decision_with_note():
    res = evaluate_nsg([rule(access="Allow")], "outbound", packet(), CTX)
    assert res["decision"] == "allow"
    assert res["rule"]["name"] == "AllowInternetOutBound"
    assert len(res["indeterminate_rules"]) == 1
    assert "same Allow access" in res["explanation"]


def test_earlier_definitive_match_wins_over_later_indeterminate():
    rules = [rule(name="DenyFirst", priority=100, destination="*"),
             rule(name="AllowStorage", priority=200, access="Allow")]
    res = evaluate_nsg(rules, "outbound", packet(), CTX)
    assert res["decision"] == "deny"
    assert res["rule"]["name"] == "DenyFirst"
    assert res["indeterminate_rules"] == []


def test_indeterminate_tag_with_failing_port_is_plain_non_match():
    res = evaluate_nsg([rule(destination_port="22")], "outbound",
                       packet(dport=443), CTX)
    assert res["decision"] == "allow"
    assert res["indeterminate_rules"] == []


def test_regional_tag_rule_modelled_exactly():
    ctx = {**CTX, "service_tag_prefixes":
           {"Sql.SoutheastAsia": ["203.0.113.0/24"]}}
    res = evaluate_nsg([rule(destination="Sql.SoutheastAsia")],
                       "outbound", packet(), ctx)
    assert res["decision"] == "deny" and res["rule"]["name"] == "TagRule"
    res = evaluate_nsg([rule(destination="Sql.WestUS")],
                       "outbound", packet(), ctx)
    assert res["decision"] == "indeterminate"


def test_flow_deny_at_one_scope_decides_despite_indeterminate_other():
    subnet = [rule()]  # outbound: NIC evaluated first, then subnet
    nic = [rule(name="DenyAll", destination="*")]
    res = evaluate_flow(subnet, nic, "outbound", packet(), CTX)
    assert res["decision"] == "deny"
    res = evaluate_flow(subnet, None, "outbound", packet(), CTX)
    assert res["decision"] == "indeterminate"
    assert "subnet-level NSG" in res["explanation"]


# ---------------------------------------------------------- simulation

def _res(rid, rtype, parent=None, **config):
    return {"id": rid, "type": rtype, "parent_id": parent, "config": config}


def _topology(rules, modelled=None):
    topology = {"resources": [
        _res("vnet-a", "azure.virtualNetwork", address_spaces=["10.0.0.0/16"]),
        _res("sn-web", "azure.subnet", "vnet-a", prefix="10.0.1.0/24",
             nsg_id="nsg-web"),
        _res("nsg-web", "azure.networkSecurityGroup", rules=rules),
        _res("nic-a", "azure.networkInterface", "sn-web",
             private_ip="10.0.1.4"),
        _res("vm-a", "azure.virtualMachine", "sn-web", nic_id="nic-a"),
    ], "connections": []}
    if modelled is not None:
        topology["service_tag_prefixes"] = modelled
    return topology


def test_simulation_unmodelled_tag_outcome_is_indeterminate():
    result = simulate_request(_topology([rule()]), {
        "kind": "tcp", "source": "vm-a", "destination": "203.0.113.10",
        "destination_port": 443})
    assert result["outcome"] == "indeterminate", result["explanation"]
    assert result["network_decision"] == "INDETERMINATE"
    assert "Storage" in result["explanation"]
    summary = result["summary"]
    assert summary["indeterminate_rules"][0]["service_tags"] == ["Storage"]
    assert any("Storage" in note for note in summary["limitations"])


def test_simulation_modelled_tag_prefixes_decide():
    topology = _topology([rule()], {"Storage": ["203.0.113.0/24"]})
    result = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a", "destination": "203.0.113.10",
        "destination_port": 443})
    assert result["outcome"] == "denied", result["explanation"]
    assert "TagRule" in result["explanation"]


def test_simulation_unknown_tag_is_invalid_configuration():
    result = simulate_request(_topology([rule(destination="EntraID")]), {
        "kind": "tcp", "source": "vm-a", "destination": "203.0.113.10",
        "destination_port": 443})
    assert result["outcome"] == "invalid-configuration"
    assert "not a known service tag" in result["explanation"]


def test_nsg_trace_reports_indeterminate():
    result = nsg_trace(_topology([rule()]), "sn-web", "outbound", packet())
    assert result["decision"] == "indeterminate"
    subnet = next(e for e in result["trace"] if e["scope"] == "subnet")
    assert subnet["indeterminate_rules"][0]["service_tags"] == ["Storage"]


# ------------------------------------------------------------ firewall

FW_PACKET = {"protocol": "tcp", "src_ip": "10.0.1.4",
             "dst_ip": "203.0.113.10", "src_port": 50000, "dst_port": 443}
FW_RULE = {"name": "AllowAzureCloud", "priority": 100, "action": "Allow",
           "protocol": "tcp", "source_addresses": ["*"],
           "destination_addresses": ["AzureCloud"],
           "destination_ports": ["443"]}


def test_firewall_unmodelled_tag_is_indeterminate_not_default_deny():
    res = evaluate_firewall_rules([FW_RULE], FW_PACKET, {})
    assert res["decision"] == "indeterminate"
    assert "INDETERMINATE" in res["explanation"]
    modelled = evaluate_firewall_rules([FW_RULE], FW_PACKET, {
        "service_tag_prefixes": {"AzureCloud": ["203.0.113.0/24"]}})
    assert modelled["decision"] == "allow"


def test_firewall_validation_uses_registry():
    assert validate_firewall_rules([FW_RULE]) == []
    bad = {**FW_RULE, "destination_addresses": ["EntraID"]}
    findings = validate_firewall_rules([bad])
    assert len(findings) == 1 and "not a known service tag" in findings[0]
    regional = {**FW_RULE, "destination_addresses": ["Storage.WestUS"]}
    assert validate_firewall_rules([regional]) == []


# ----------------------------------------------------------------- UDR

def _udr_topology(route, modelled=None):
    topology = _topology([])
    topology["resources"] += [
        _res("sn-fw", "azure.subnet", "vnet-a", prefix="10.0.3.0/24"),
        _res("nva-1", "azure.virtualAppliance", "sn-fw",
             private_ip="10.0.3.4", forwarding=True),
        _res("rt-web", "azure.routeTable", routes=[route],
             service_tag_prefixes=modelled or {}),
    ]
    next(r for r in topology["resources"]
         if r["id"] == "sn-web")["config"]["route_table_id"] = "rt-web"
    return topology


def test_udr_unknown_tag_is_a_finding():
    topology = _udr_topology(
        {"name": "bad", "prefix": "EntraID", "next_hop_type": "None"})
    codes = {f["code"] for f in validate_topology(topology)}
    assert "service-tag-unknown" in codes


def test_udr_base_tag_expands_modelled_regional_prefixes():
    topology = _udr_topology(
        {"name": "storage-via-nva", "prefix": "Storage",
         "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.3.4"},
        {"Storage.WestUS": ["203.0.113.0/24"]})
    routes = effective_routes(topology, "sn-web")
    selection = select_route(routes, "203.0.113.10")
    assert selection["route"]["next_hop_type"] == "VirtualAppliance"
    assert selection["route"]["service_tag"] == "Storage"


# ------------------------------------------------------- connected import

def test_connected_import_preserves_service_tag_names():
    snapshot = {"resources": [{
        "type": "Microsoft.Network/networkSecurityGroups",
        "name": "nsg-1",
        "properties": {"securityRules": [{
            "name": "AllowStorageWestUS",
            "properties": {
                "priority": 100, "direction": "Outbound",
                "access": "Allow", "protocol": "Tcp",
                "sourceAddressPrefix": "VirtualNetwork",
                "destinationAddressPrefix": "Storage.WestUS",
                "sourcePortRange": "*", "destinationPortRange": "443",
            }}]}}]}
    imported = import_azure_snapshot(snapshot)
    nsg = next(r for r in imported["resources"] if r["kind"] == "nsg")
    assert nsg["rules"][0]["destination"] == "Storage.WestUS"
    assert nsg["rules"][0]["source"] == "VirtualNetwork"
