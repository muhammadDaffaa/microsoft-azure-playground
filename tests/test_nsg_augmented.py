"""M3 augmented NSG rules: comma lists in source/destination prefixes
and source/destination ports, protocol Any -> *, single values unchanged,
priority/first-match unchanged. Basis: Microsoft Learn "Create network
security group rules" (checked 27 Dec 2026) — multiple IPs/ranges and
ports/port ranges combine in one rule; multiple service tags in one
field are not allowed."""
import pytest

from app.connected import import_azure_snapshot
from app.simcore.nsg import evaluate_nsg, normalize_protocol, validate_rules

CTX = {"virtual_network_prefixes": ["10.0.0.0/16"]}


def rule(**over):
    base = {"name": "Aug", "priority": 200, "direction": "inbound",
            "access": "Allow", "protocol": "tcp", "source": "*",
            "destination": "*", "source_port": "*",
            "destination_port": "*"}
    base.update(over)
    return base


def packet(src="10.0.1.4", dst="10.0.2.4", sport=50000, dport=443,
           proto="tcp"):
    return {"protocol": proto, "src_ip": src, "dst_ip": dst,
            "src_port": sport, "dst_port": dport}


def decision(rules, pkt=None, direction="inbound"):
    return evaluate_nsg(rules, direction, pkt or packet(), CTX)


# --- each list element matches; non-elements fall through to defaults ---

@pytest.mark.parametrize("src", ["10.0.1.4", "10.0.3.9", "192.168.1.7"])
def test_source_prefix_list_each_element(src):
    r = rule(source="10.0.1.0/24, 10.0.3.0/24,192.168.1.7")
    res = decision([r], packet(src=src))
    assert res["decision"] == "allow" and res["rule"]["name"] == "Aug"


def test_source_prefix_list_non_member_denied_by_default():
    r = rule(source="10.0.1.0/24,10.0.3.0/24")
    res = decision([r], packet(src="203.0.113.9"))
    assert res["decision"] == "deny"
    assert res["rule"]["name"] == "DenyAllInBound"


@pytest.mark.parametrize("dst", ["10.0.2.4", "10.0.4.20"])
def test_destination_prefix_list_each_element(dst):
    r = rule(destination="10.0.2.0/24,10.0.4.0/24")
    assert decision([r], packet(dst=dst))["rule"]["name"] == "Aug"
    res = decision([r], packet(dst="10.0.9.4"))
    assert res["rule"]["name"] != "Aug"


@pytest.mark.parametrize("dport", [80, 443, 8080, 8090])
def test_destination_port_list_and_range_each_element(dport):
    r = rule(destination_port="80,443,8080-8090")
    assert decision([r], packet(dport=dport))["rule"]["name"] == "Aug"


def test_destination_port_non_member_falls_through():
    r = rule(destination_port="80,443,8080-8090")
    res = decision([r], packet(dport=22))
    assert res["rule"]["name"] != "Aug"  # VNet default allows, not Aug


@pytest.mark.parametrize("sport", [1024, 2048, 40000])
def test_source_port_list_and_range_each_element(sport):
    r = rule(source_port="1024,2048,40000-40100")
    assert decision([r], packet(sport=sport))["rule"]["name"] == "Aug"
    assert decision([r], packet(sport=9999))["rule"]["name"] != "Aug"


def test_deny_rule_with_lists_denies_each_element():
    r = rule(access="Deny", source="10.0.1.0/24,10.0.3.0/24",
             destination_port="22,3389")
    for src, dport in [("10.0.1.4", 22), ("10.0.3.4", 3389)]:
        res = decision([r], packet(src=src, dport=dport))
        assert res["decision"] == "deny" and res["rule"]["name"] == "Aug"
    # Same sources on another port: deny rule does not match.
    assert decision([r], packet(dport=443))["decision"] == "allow"


def test_star_inside_list_matches_everything():
    r = rule(source="10.0.1.0/24,*", destination_port="443,*")
    res = decision([r], packet(src="203.0.113.9", dport=22))
    assert res["rule"]["name"] == "Aug"
    assert validate_rules([r]) == []


def test_list_values_accepted_as_arrays():
    r = rule(source=["10.0.1.0/24", "10.0.3.0/24"],
             destination_port=["80", "443"])
    assert validate_rules([r]) == []
    assert decision([r], packet(src="10.0.3.4", dport=80))["rule"]["name"] == "Aug"


def test_single_values_backward_compatible():
    r = rule(source="10.0.1.0/24", destination="10.0.2.4",
             source_port="50000", destination_port="443")
    assert validate_rules([r]) == []
    assert decision([r])["rule"]["name"] == "Aug"
    assert decision([rule(source="VirtualNetwork")])["rule"]["name"] == "Aug"
    assert decision([rule(destination_port=443)])["rule"]["name"] == "Aug"


# --- protocol Any normalisation ---

@pytest.mark.parametrize("proto", ["Any", "any", "ANY", "*"])
def test_protocol_any_matches_all(proto):
    assert normalize_protocol(proto) == "*"
    r = rule(protocol=proto, destination_port="*")
    assert validate_rules([r]) == []
    for pkt_proto in ("tcp", "udp", "icmp"):
        res = decision([r], packet(proto=pkt_proto, dport=None))
        assert res["rule"]["name"] == "Aug"


def test_protocol_specific_still_specific():
    r = rule(protocol="udp")
    assert decision([r], packet(proto="tcp"))["rule"]["name"] != "Aug"
    assert validate_rules([rule(protocol="sctp")])
    assert validate_rules([rule(protocol="tcp,udp")])  # no protocol lists


# --- validation: invalid entries named, valid lists clean ---

@pytest.mark.parametrize("over", [
    {"source": "10.0.1.0/24,not-an-ip"},
    {"source": "10.0.1.0/33,10.0.2.0/24"},
    {"source": "10.0.1.0/24,,10.0.2.0/24"},
    {"source": ""},
    {"destination": "10.0.2.0/24,"},
    {"source": "VirtualNetwork,Internet"},          # two service tags
    {"destination": "Internet,AzureLoadBalancer"},  # two service tags
    {"source": "VirtualNetwork,10.0.1.0/24"},       # tag mixed with IP
    {"destination_port": "80,https"},
    {"destination_port": "80,70000"},
    {"destination_port": "9000-8000"},              # reversed range
    {"source_port": "1024,,2048"},
    {"source_port": "-1"},
    {"destination_port": ""},
])
def test_invalid_list_entries_flagged(over):
    findings = validate_rules([rule(**over)])
    assert findings, over


def test_valid_augmented_rule_clean():
    r = rule(source="10.0.1.0/24, 10.0.3.4", destination="VirtualNetwork",
             source_port="1024-65535", destination_port="80,443,8080-8090",
             protocol="Any")
    assert validate_rules([r]) == []


def test_invalid_entry_never_matches_and_never_raises():
    r = rule(source="not-an-ip,10.0.3.0/24", destination_port="https,443")
    assert decision([r], packet(src="10.0.3.4"))["rule"]["name"] == "Aug"
    assert decision([r], packet(src="10.0.1.4"))["rule"]["name"] != "Aug"


# --- priority / first-match unchanged ---

def test_priority_order_unchanged_with_augmented_rules():
    allow = rule(name="AllowWeb", priority=200,
                 source="10.0.1.0/24,10.0.3.0/24",
                 destination_port="80,443")
    deny = rule(name="DenyFirst", priority=100, access="Deny",
                source="10.0.3.0/24,10.0.1.0/24",
                destination_port="443,80")
    res = decision([allow, deny])  # list order must not matter
    assert res["decision"] == "deny" and res["rule"]["name"] == "DenyFirst"
    deny["priority"] = 300
    res = decision([allow, deny])
    assert res["decision"] == "allow" and res["rule"]["name"] == "AllowWeb"


def test_duplicate_priority_still_flagged():
    assert validate_rules([rule(name="A", priority=200),
                           rule(name="B", priority=200,
                                source="10.0.1.0/24,10.0.2.0/24")])


# --- connected snapshot import: plural ARM arrays join to comma lists ---

def test_connected_import_plural_arrays_and_any():
    snapshot = [{"type": "Microsoft.Network/networkSecurityGroups",
                 "name": "nsg-a",
                 "properties": {"securityRules": [{
                     "name": "Aug", "properties": {
                         "priority": 200, "direction": "Inbound",
                         "access": "Allow", "protocol": "Any",
                         "sourceAddressPrefixes": ["10.0.1.0/24",
                                                   "10.0.3.0/24"],
                         "destinationAddressPrefix": "VirtualNetwork",
                         "sourcePortRange": "*",
                         "destinationPortRanges": ["80", "443"]}}]}}]
    out = import_azure_snapshot(snapshot)
    imported = out["resources"][0]["rules"][0]
    assert imported["source"] == "10.0.1.0/24,10.0.3.0/24"
    assert imported["destination"] == "VirtualNetwork"
    assert imported["destination_port"] == "80,443"
    assert imported["protocol"] == "*"
    assert validate_rules([imported]) == []
