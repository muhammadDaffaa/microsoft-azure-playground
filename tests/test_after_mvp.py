"""After-MVP simcore slices (simcore-0.6.0, 23 Dec 2026).

Behaviour basis (Microsoft Learn, checked 23 Dec 2026; full citations in
docs/architecture/NETWORK_BEHAVIOR.md):
- Azure Firewall: default deny, terminating network rules by priority.
- Private Endpoint: privatelink private DNS zone linked to the VNet
  resolves the service FQDN to the endpoint private IP; unlinked resolves
  to the public IP, and public_network_access=disabled then rejects.
- Application Gateway / Load Balancer: probes exclude unhealthy
  backends; AppGW with none healthy returns 502; LB (L4) sends no new
  flows. Service-tag UDRs expand to modelled prefixes only;
  VirtualNetwork/Internet tags are unsupported in UDRs. IPv6 dual-stack:
  /64 subnets, NIC keeps an IPv4 configuration.
"""
import copy

from app.simcore import (backend_health, effective_routes,
                         evaluate_firewall_rules, select_route,
                         simulate_request, validate_firewall_rules,
                         validate_topology)
from app.simcore.dns import resolve_dns


def _res(rid, rtype, parent=None, **config):
    return {"id": rid, "type": rtype, "parent_id": parent, "config": config}


def _base():
    return {"resources": [
        _res("vnet-a", "azure.virtualNetwork",
             address_spaces=["10.0.0.0/16"]),
        _res("sn-web", "azure.subnet", "vnet-a", prefix="10.0.1.0/24"),
        _res("sn-app", "azure.subnet", "vnet-a", prefix="10.0.2.0/24"),
        _res("nic-a", "azure.networkInterface", "sn-web",
             private_ip="10.0.1.4"),
        _res("nic-b", "azure.networkInterface", "sn-app",
             private_ip="10.0.2.4"),
        _res("vm-a", "azure.virtualMachine", "sn-web", nic_id="nic-a"),
        _res("vm-b", "azure.virtualMachine", "sn-app", nic_id="nic-b",
             listening_ports=[443, 80]),
    ], "connections": []}


def _get(topology, rid):
    return next(r for r in topology["resources"] if r["id"] == rid)


# ------------------------------------------------------------- firewall

def _firewall_topology(rules):
    topology = _base()
    topology["resources"] += [
        _res("sn-fw", "azure.subnet", "vnet-a", prefix="10.0.3.0/24"),
        _res("fw-1", "azure.azureFirewall", "sn-fw", private_ip="10.0.3.4",
             network_rules=rules),
        _res("rt-web", "azure.routeTable", routes=[
            {"name": "via-fw", "prefix": "10.0.2.0/24",
             "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.3.4"}]),
    ]
    _get(topology, "sn-web")["config"]["route_table_id"] = "rt-web"
    return topology


def test_firewall_allow_rule_delivers_with_trace():
    topology = _firewall_topology([
        {"name": "AllowHttps", "priority": 100, "action": "Allow",
         "protocol": "tcp", "source_addresses": ["10.0.1.0/24"],
         "destination_addresses": ["10.0.2.4"],
         "destination_ports": ["443"]}])
    result = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a", "destination": "vm-b",
        "destination_port": 443})
    assert result["outcome"] == "delivered", result["explanation"]
    fw = [e for e in result["events"] if e["kind"] == "firewall-evaluation"]
    assert fw and fw[0]["decision"] == "allow"
    assert fw[0]["evaluated"]["trace"][0]["rule"] == "AllowHttps"


def test_firewall_default_deny_when_no_rule_matches():
    topology = _firewall_topology([
        {"name": "AllowHttpOnly", "priority": 100, "action": "Allow",
         "protocol": "tcp", "source_addresses": ["*"],
         "destination_addresses": ["*"], "destination_ports": ["80"]}])
    result = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a", "destination": "vm-b",
        "destination_port": 443})
    assert result["outcome"] == "denied"
    assert "denies all traffic by default" in result["explanation"]
    fw = [e for e in result["events"] if e["kind"] == "firewall-evaluation"]
    trace = fw[0]["evaluated"]["trace"]
    assert trace[0]["matched"] is False
    assert trace[0]["failed"] == ["destination_port"]
    assert trace[-1]["default"] is True


def test_firewall_priority_terminating_deny_wins():
    packet = {"protocol": "tcp", "src_ip": "10.0.1.4", "dst_ip": "10.0.2.4",
              "src_port": 50000, "dst_port": 443}
    result = evaluate_firewall_rules([
        {"name": "AllowLater", "priority": 200, "action": "Allow",
         "protocol": "tcp", "source_addresses": ["*"],
         "destination_addresses": ["*"], "destination_ports": ["443"]},
        {"name": "DenyFirst", "priority": 100, "action": "Deny",
         "protocol": "tcp", "source_addresses": ["10.0.1.0/24"],
         "destination_addresses": ["*"], "destination_ports": ["*"]},
    ], packet)
    assert result["decision"] == "deny"
    assert result["rule"]["name"] == "DenyFirst"
    assert len(result["trace"]) == 1  # terminating: AllowLater never read


def test_firewall_service_tag_destination_uses_modelled_prefixes_only():
    packet = {"protocol": "tcp", "src_ip": "10.0.1.4",
              "dst_ip": "203.0.113.10", "src_port": 50000, "dst_port": 443}
    rules = [{"name": "AllowAzureCloud", "priority": 100, "action": "Allow",
              "protocol": "tcp", "source_addresses": ["*"],
              "destination_addresses": ["AzureCloud"],
              "destination_ports": ["443"]}]
    unmodelled = evaluate_firewall_rules(rules, packet, {})
    # No invented Azure ranges: explicit INDETERMINATE, not silent deny.
    assert unmodelled["decision"] == "indeterminate"
    modelled = evaluate_firewall_rules(rules, packet, {
        "service_tag_prefixes": {"AzureCloud": ["203.0.113.0/24"]}})
    assert modelled["decision"] == "allow"


def test_firewall_rule_validation():
    assert validate_firewall_rules([
        {"name": "Ok", "priority": 100, "action": "Allow",
         "protocol": "tcp", "source_addresses": ["*"],
         "destination_addresses": ["10.0.0.0/16"],
         "destination_ports": ["443"]}]) == []
    findings = validate_firewall_rules([
        {"name": "Bad", "priority": 99, "action": "Maybe",
         "protocol": "gre", "source_addresses": ["999.0.0.0/8"],
         "destination_addresses": ["*"], "destination_ports": ["70000"]}])
    assert len(findings) == 5


# -------------------------------------------------------- private endpoint

def _pe_topology(linked=True, public_access="enabled", record=True):
    topology = _base()
    topology["resources"] += [
        _res("sn-pe", "azure.subnet", "vnet-a", prefix="10.0.4.0/24"),
        _res("pe-blob", "azure.privateEndpoint", "sn-pe",
             private_ip="10.0.4.4", fqdn="st1.blob.core.windows.net",
             public_ip="203.0.113.20", listening_ports=[443],
             public_network_access=public_access),
        _res("zone-pl", "azure.privateDnsZone",
             zone_name="privatelink.blob.core.windows.net",
             records={"st1": "10.0.4.4"} if record else {},
             linked_vnet_ids=["vnet-a"] if linked else []),
    ]
    return topology


def test_private_endpoint_linked_zone_resolves_private_and_delivers():
    topology = _pe_topology()
    dns = resolve_dns(topology, "vnet-a", "st1.blob.core.windows.net")
    assert dns["answer"] == "10.0.4.4" and dns["via"] == "private"
    assert dns["privatelink_name"] == "st1.privatelink.blob.core.windows.net"
    result = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a",
        "destination_host": "st1.blob.core.windows.net",
        "destination_port": 443})
    assert result["outcome"] == "delivered", result["explanation"]


def test_private_endpoint_unlinked_zone_resolves_public():
    topology = _pe_topology(linked=False)
    dns = resolve_dns(topology, "vnet-a", "st1.blob.core.windows.net")
    assert dns["answer"] == "203.0.113.20" and dns["via"] == "public"
    result = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a",
        "destination_host": "st1.blob.core.windows.net",
        "destination_port": 443})
    assert result["outcome"] == "delivered"  # via Internet egress (model)
    assert "203.0.113.20" in result["explanation"]


def test_private_endpoint_public_access_disabled_rejects_public_path():
    topology = _pe_topology(linked=False, public_access="disabled")
    result = simulate_request(topology, {
        "kind": "http", "source": "vm-a",
        "destination_host": "st1.blob.core.windows.net", "scheme": "https"})
    assert result["outcome"] == "denied"
    assert result["http_status"] == 403
    assert "public network access disabled" in result["explanation"]


def test_private_endpoint_linked_zone_without_record_fails_dns():
    topology = _pe_topology(record=False)
    dns = resolve_dns(topology, "vnet-a", "st1.blob.core.windows.net")
    assert dns["outcome"] == "dns-failure"
    assert "no A record" in dns["explanation"]


def test_private_endpoint_zone_group_record_and_ip_validation():
    topology = _pe_topology(record=False)
    _get(topology, "pe-blob")["config"]["private_dns_zone_id"] = "zone-pl"
    dns = resolve_dns(topology, "vnet-a", "st1.blob.core.windows.net")
    assert dns["answer"] == "10.0.4.4" and "zone-group" in dns["explanation"]
    bad = _pe_topology()
    _get(bad, "pe-blob")["config"]["private_ip"] = "10.0.9.4"
    codes = {f["code"] for f in validate_topology(bad)}
    assert "ip-outside-subnet" in codes


# ------------------------------------------------- app gateway / load balancer

def _lb_topology(rtype="azure.applicationGateway", healthy_b=True):
    topology = _base()
    topology["resources"] += [
        _res("sn-gw", "azure.subnet", "vnet-a", prefix="10.0.5.0/24"),
        _res("nic-c", "azure.networkInterface", "sn-app",
             private_ip="10.0.2.5"),
        _res("vm-c", "azure.virtualMachine", "sn-app", nic_id="nic-c",
             listening_ports=[80],
             health="healthy" if healthy_b else "unhealthy"),
        _res("front-1", rtype, "sn-gw", frontend_ip="10.0.5.4",
             frontend_port=80, backend_port=80,
             probe={"protocol": "http", "port": 80, "path": "/health"},
             backend_pool=[{"resource_id": "vm-b"},
                           {"resource_id": "vm-c"}]),
    ]
    # vm-b listens on 80 but its app returns 500: HTTP probe unhealthy.
    _get(topology, "vm-b")["config"]["http_status"] = 500
    return topology


def test_appgw_unhealthy_backend_excluded_healthy_serves():
    topology = _lb_topology()
    health = {h["resource_id"]: h for h in backend_health(
        topology, _get(topology, "front-1"))}
    assert health["vm-b"]["healthy"] is False
    assert "500" in health["vm-b"]["reason"]
    assert health["vm-c"]["healthy"] is True
    result = simulate_request(topology, {
        "kind": "http", "source": "vm-a", "destination": "front-1"})
    assert result["outcome"] == "delivered", result["explanation"]
    assert result["backend_id"] == "vm-c"
    assert result["http_status"] == 200
    probes = [e for e in result["events"] if e["kind"] == "health-probe"]
    assert {e["decision"] for e in probes} == {"healthy", "unhealthy"}


def test_appgw_no_healthy_backend_is_502():
    topology = _lb_topology(healthy_b=False)
    result = simulate_request(topology, {
        "kind": "http", "source": "vm-a", "destination": "front-1"})
    assert result["outcome"] == "destination-unavailable"
    assert result["http_status"] == 502
    assert result["backend_id"] is None


def test_load_balancer_no_healthy_backend_no_new_flows():
    topology = _lb_topology(rtype="azure.loadBalancer", healthy_b=False)
    _get(topology, "front-1")["config"]["probe"] = {
        "protocol": "tcp", "port": 80}
    _get(topology, "vm-b")["config"]["health"] = "unhealthy"
    result = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a", "destination": "front-1",
        "destination_port": 80})
    assert result["outcome"] == "timeout"
    assert "http_status" not in result
    assert "no new flows" in result["explanation"]


def test_load_balancer_probe_blocked_by_nsg_marks_unhealthy():
    topology = _lb_topology(rtype="azure.loadBalancer")
    _get(topology, "front-1")["config"]["probe"] = {
        "protocol": "tcp", "port": 80}
    _get(topology, "vm-b")["config"].pop("http_status")
    _get(topology, "vm-c")["config"].pop("health")
    topology["resources"].append(_res(
        "nsg-app", "azure.networkSecurityGroup", rules=[
            {"name": "DenyProbe", "priority": 100, "direction": "inbound",
             "protocol": "tcp", "source": "AzureLoadBalancer",
             "destination": "*", "source_port": "*",
             "destination_port": "80", "access": "Deny"}]))
    _get(topology, "sn-app")["config"]["nsg_id"] = "nsg-app"
    health = backend_health(topology, _get(topology, "front-1"))
    assert all(not h["healthy"] for h in health)
    assert "168.63.129.16" in health[0]["reason"]


# ------------------------------------------------------------ service tags

def _tag_topology(route, tag_prefixes=None):
    topology = _base()
    topology["resources"] += [
        _res("sn-fw", "azure.subnet", "vnet-a", prefix="10.0.3.0/24"),
        _res("nva-1", "azure.virtualAppliance", "sn-fw",
             private_ip="10.0.3.4", forwarding=True),
        _res("rt-web", "azure.routeTable", routes=[route],
             service_tag_prefixes=tag_prefixes or {}),
    ]
    _get(topology, "sn-web")["config"]["route_table_id"] = "rt-web"
    return topology


def test_service_tag_udr_expands_to_modelled_prefixes():
    topology = _tag_topology(
        {"name": "azure-via-nva", "prefix": "AzureCloud",
         "next_hop_type": "VirtualAppliance", "next_hop_ip": "10.0.3.4"},
        {"AzureCloud": ["203.0.113.0/24"]})
    routes = effective_routes(topology, "sn-web")
    selection = select_route(routes, "203.0.113.10")
    assert selection["route"]["next_hop_type"] == "VirtualAppliance"
    assert selection["route"]["service_tag"] == "AzureCloud"
    assert "service tag AzureCloud" in selection["explanation"]
    # Non-Azure public IP still takes the system Internet route.
    other = select_route(routes, "198.51.100.10")
    assert other["route"]["next_hop_type"] == "Internet"
    result = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a", "destination": "203.0.113.10",
        "destination_port": 443})
    assert result["outcome"] == "delivered", result["explanation"]
    hops = [e for e in result["events"] if e["kind"] == "hop"]
    assert any("nva-1" in e["explanation"] for e in hops)


def test_service_tag_udr_without_modelled_prefixes_matches_nothing():
    topology = _tag_topology(
        {"name": "azure-via-nva", "service_tag": "AzureCloud",
         "next_hop_type": "None"})
    routes = effective_routes(topology, "sn-web")
    assert any(r.get("service_tag") == "AzureCloud"
               and r["modelled_prefixes"] == [] for r in routes)
    selection = select_route(routes, "203.0.113.10")
    assert selection["route"]["next_hop_type"] == "Internet"
    assert "no modelled prefixes" in selection["explanation"]


def test_unsupported_service_tags_in_udr_are_findings():
    for tag in ("VirtualNetwork", "Internet", "AzureLoadBalancer"):
        topology = _tag_topology(
            {"name": "bad", "prefix": tag, "next_hop_type": "None"})
        codes = {f["code"] for f in validate_topology(topology)}
        assert "service-tag-udr-unsupported" in codes, tag
        result = simulate_request(topology, {
            "kind": "ping", "source": "vm-a", "destination": "vm-b"})
        assert result["outcome"] == "invalid-configuration"


# -------------------------------------------------------------------- ipv6

def _dual_stack_topology():
    topology = _base()
    _get(topology, "vnet-a")["config"]["address_spaces"] = [
        "10.0.0.0/16", "fd00:0:1::/48"]
    _get(topology, "sn-web")["config"]["prefix_v6"] = "fd00:0:1:1::/64"
    _get(topology, "sn-app")["config"]["prefix_v6"] = "fd00:0:1:2::/64"
    _get(topology, "nic-a")["config"]["private_ip_v6"] = "fd00:0:1:1::4"
    _get(topology, "nic-b")["config"]["private_ip_v6"] = "fd00:0:1:2::4"
    return topology


def test_ipv6_dual_stack_ping_and_tcp():
    topology = _dual_stack_topology()
    assert validate_topology(topology) == []
    ping = simulate_request(topology, {
        "kind": "ping", "source": "vm-a", "destination": "vm-b",
        "ip_version": 6})
    assert ping["outcome"] == "delivered", ping["explanation"]
    assert "fd00:0:1:1::4" in ping["explanation"]
    tcp = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a", "destination": "fd00:0:1:2::4",
        "destination_port": 443})
    assert tcp["outcome"] == "delivered", tcp["explanation"]
    # IPv4 path unaffected.
    v4 = simulate_request(topology, {
        "kind": "ping", "source": "vm-a", "destination": "vm-b"})
    assert v4["outcome"] == "delivered"


def test_ipv6_nsg_rule_and_effective_routes():
    topology = _dual_stack_topology()
    topology["resources"].append(_res(
        "nsg-app", "azure.networkSecurityGroup", rules=[
            {"name": "DenyV6Https", "priority": 100, "direction": "inbound",
             "protocol": "tcp", "source": "fd00:0:1:1::/64",
             "destination": "*", "source_port": "*",
             "destination_port": "443", "access": "Deny"}]))
    _get(topology, "sn-app")["config"]["nsg_id"] = "nsg-app"
    denied = simulate_request(topology, {
        "kind": "tcp", "source": "vm-a", "destination": "vm-b",
        "destination_port": 443, "ip_version": 6})
    assert denied["outcome"] == "denied"
    assert "DenyV6Https" in denied["explanation"]
    routes = effective_routes(topology, "sn-web")
    selection = select_route(routes, "fd00:0:1:2::4")
    assert selection["route"]["prefix"] == "fd00:0:1::/48"
    assert selection["route"]["next_hop_type"] == "VirtualNetwork"
    internet = select_route(routes, "2606:4700:4700::1111")
    assert internet["route"]["prefix"] == "::/0"


def test_ipv6_validation_subnet_size_and_ipv4_required():
    topology = _dual_stack_topology()
    _get(topology, "sn-web")["config"]["prefix_v6"] = "fd00:0:1::/63"
    codes = {f["code"] for f in validate_topology(topology)}
    assert "ipv6-subnet-size" in codes

    topology = _dual_stack_topology()
    del _get(topology, "nic-a")["config"]["private_ip"]
    codes = {f["code"] for f in validate_topology(topology)}
    assert "ipv6-without-ipv4" in codes

    topology = _dual_stack_topology()
    del _get(topology, "nic-b")["config"]["private_ip_v6"]
    result = simulate_request(topology, {
        "kind": "ping", "source": "vm-a", "destination": "vm-b",
        "ip_version": 6})
    assert result["outcome"] == "invalid-configuration"
    assert "private_ip_v6 MISSING" in result["explanation"]


def test_registry_declares_after_mvp_types_simulatable():
    from app.main import app  # noqa: F401  (app import must stay healthy)
    from app.registry import build_registry
    registry = build_registry([], {})
    types = {t["type"]: t for t in registry["types"]}
    for type_id in ("azure.azureFirewall", "azure.privateEndpoint",
                    "azure.applicationGateway", "azure.loadBalancer"):
        assert "SIMULATABLE" in types[type_id]["capabilities"], type_id


def test_after_mvp_determinism():
    topology = _firewall_topology([
        {"name": "AllowHttps", "priority": 100, "action": "Allow",
         "protocol": "tcp", "source_addresses": ["*"],
         "destination_addresses": ["*"], "destination_ports": ["443"]}])
    request = {"kind": "tcp", "source": "vm-a", "destination": "vm-b",
               "destination_port": 443}
    first = simulate_request(copy.deepcopy(topology), dict(request))
    second = simulate_request(copy.deepcopy(topology), dict(request))
    assert first["events"] == second["events"]
    assert first["snapshot_hash"] == second["snapshot_hash"]
    assert first["engine_version"] == "simcore-0.9.0"


def test_firewall_lab_initial_denied_then_rule_fix_delivers():
    from app.labs import get_lab, list_labs, public_lab, validate_lab
    assert "azure-firewall-default-deny" in {l["id"] for l in list_labs()}
    lab = get_lab("azure-firewall-default-deny")
    assert "intentional_mistake" not in public_lab(lab)
    initial = validate_lab(lab["id"], copy.deepcopy(lab["initial_topology"]))
    assert initial["simulation"]["outcome"] == "denied"
    assert not initial["passed"]
    fixed = copy.deepcopy(lab["initial_topology"])
    _get(fixed, "fw-1")["config"]["network_rules"][0][
        "destination_ports"] = ["443"]
    result = validate_lab(lab["id"], fixed)
    assert result["passed"], result["checks"]
    assert result["score"] == result["max_score"] == 100
