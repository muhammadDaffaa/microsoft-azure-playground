"""Connected read-only Azure snapshot import.

This is deliberately *not* a live Azure connection: the user exports a
snapshot themselves (for example `az resource list --output json`, an Azure
Resource Graph result, or an ARM template) and uploads that JSON.  The
Playground never receives Azure credentials, never calls ARM, and cannot
mutate Azure.  Only network resources whose behaviour the workspace can
represent are mapped; everything else is reported as unsupported/MISSING
instead of being guessed.
"""
import re

MAX_SNAPSHOT_RESOURCES = 500

_VNET = "microsoft.network/virtualnetworks"
_SUBNET = "microsoft.network/virtualnetworks/subnets"
_NSG = "microsoft.network/networksecuritygroups"
_NIC = "microsoft.network/networkinterfaces"


def _slug(value, fallback):
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return slug[:64] or fallback


def _resources(snapshot):
    if isinstance(snapshot, list):
        return snapshot
    if not isinstance(snapshot, dict):
        return None
    for key in ("resources", "data", "value"):
        value = snapshot.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict) and isinstance(value.get("resources"), list):
            return value["resources"]
    # A single resource object is accepted for convenience.
    if snapshot.get("type") and snapshot.get("name"):
        return [snapshot]
    return None


def _props(resource):
    props = resource.get("properties")
    return props if isinstance(props, dict) else {}


def _azure_name(resource):
    name = str(resource.get("name") or "").strip()
    if name:
        return name
    rid = str(resource.get("id") or "")
    return rid.rstrip("/").split("/")[-1] if rid else "unnamed"


def _rule(raw):
    props = _props(raw)
    def pick(*keys, default=""):
        for key in keys:
            value = props.get(key, raw.get(key))
            if value not in (None, ""):
                return value
        return default
    protocol = str(pick("protocol", default="*")).strip().lower()
    if protocol == "any":  # augmented-rule spelling of "*"
        protocol = "*"
    if protocol not in ("tcp", "udp", "icmp", "*"):
        protocol = "*"

    def field(plural, singular, snake):
        # Augmented rules carry plural ARM arrays; join to the stored
        # comma-list string. Singular values pass through unchanged.
        value = pick(plural, singular, snake, default="*")
        if isinstance(value, list):
            return ",".join(str(v).strip() for v in value) or "*"
        return str(value)

    return {
        "name": str(raw.get("name") or "rule")[:80],
        "priority": int(pick("priority", default=1000)),
        "direction": str(pick("direction", default="Inbound")).lower(),
        "access": str(pick("access", default="Allow")).title(),
        "protocol": protocol,
        "source": field("sourceAddressPrefixes", "sourceAddressPrefix", "source"),
        "destination": field("destinationAddressPrefixes",
                             "destinationAddressPrefix", "destination"),
        "source_port": field("sourcePortRanges", "sourcePortRange", "source_port"),
        "destination_port": field("destinationPortRanges",
                                  "destinationPortRange", "destination_port"),
    }


def import_azure_snapshot(snapshot):
    """Map an exported Azure snapshot to workspace LabResource dicts.

    Returns a JSON-ready dict.  Raises ValueError for an unrecognised or
    oversized snapshot.  Unknown resource types and missing network fields
    are findings, never invented values.
    """
    raw_resources = _resources(snapshot)
    if raw_resources is None:
        raise ValueError(
            "unrecognised Azure snapshot: expected a resource array, "
            "{resources:[...]}, {data:[...]}, or an ARM template")
    if len(raw_resources) > MAX_SNAPSHOT_RESOURCES:
        raise ValueError(f"snapshot over {MAX_SNAPSHOT_RESOURCES} resources")

    findings = []
    unsupported = []
    mapped = []
    used_ids = set()
    by_azure_id = {}
    by_type_name = {}

    def new_id(kind, name):
        base = _slug(name, kind)
        candidate, n = base, 2
        while candidate in used_ids:
            candidate = f"{base}-{n}"
            n += 1
        used_ids.add(candidate)
        return candidate

    def remember(resource, local_id, kind):
        rid = str(resource.get("id") or "").lower()
        if rid:
            by_azure_id[rid] = local_id
        by_type_name[(kind, _azure_name(resource).lower())] = local_id

    # First pass: VNets + NSGs (parents/associations for later passes).
    vnet_rows = []
    for resource in raw_resources:
        if not isinstance(resource, dict):
            unsupported.append({"type": "unknown", "name": "non-object entry"})
            continue
        rtype = str(resource.get("type") or "").lower()
        name = _azure_name(resource)
        if rtype == _VNET:
            props = _props(resource)
            prefixes = ((props.get("addressSpace") or {}).get("addressPrefixes")
                        if isinstance(props.get("addressSpace"), dict) else None)
            address_space = str(prefixes[0]) if prefixes else ""
            if not address_space:
                findings.append({
                    "severity": "warning", "code": "missing-address-space",
                    "msg": f"VNet {name}: addressSpace MISSING in snapshot; "
                           "set it before simulating"})
            local_id = new_id("vnet", name)
            row = {"id": local_id, "kind": "vnet", "name": name,
                   "addressSpace": address_space,
                   "x": 40, "y": 40 + len(vnet_rows) * 360}
            mapped.append(row)
            vnet_rows.append((resource, row))
            remember(resource, local_id, "vnet")
        elif rtype == _NSG:
            props = _props(resource)
            raw_rules = props.get("securityRules") or []
            rules = []
            for raw_rule in raw_rules if isinstance(raw_rules, list) else []:
                if isinstance(raw_rule, dict):
                    try:
                        rules.append(_rule(raw_rule))
                    except (TypeError, ValueError):
                        findings.append({
                            "severity": "warning", "code": "bad-nsg-rule",
                            "msg": f"NSG {name}: one rule skipped (bad priority)"})
            local_id = new_id("nsg", name)
            mapped.append({"id": local_id, "kind": "nsg", "name": name,
                           "rules": rules, "x": 40, "y": 140})
            remember(resource, local_id, "nsg")

    def resolve_ref(ref, kind):
        if not isinstance(ref, dict):
            return None
        rid = str(ref.get("id") or "").lower()
        if rid in by_azure_id:
            return by_azure_id[rid]
        # ARM ids end .../networkSecurityGroups/<name> or .../subnets/<name>.
        tail = rid.rstrip("/").split("/")[-1] if rid else ""
        return by_type_name.get((kind, tail))

    # Second pass: subnets, both nested in VNets and top-level resources.
    subnet_rows = []
    def add_subnet(name, parent_id, prefix, nsg_ref, azure_id=""):
        local_id = new_id("subnet", name)
        index = len([r for r in subnet_rows if r.get("parentId") == parent_id])
        row = {"id": local_id, "kind": "subnet", "name": name,
               "parentId": parent_id, "prefix": prefix or "",
               "x": 30 + (index % 2) * 300, "y": 60 + (index // 2) * 240}
        nsg_id = resolve_ref(nsg_ref, "nsg") if nsg_ref else None
        if nsg_id:
            row["nsgId"] = nsg_id
            for item in mapped:
                if item["id"] == nsg_id:
                    item["parentId"] = local_id
        elif nsg_ref:
            findings.append({
                "severity": "warning", "code": "missing-nsg",
                "msg": f"Subnet {name}: associated NSG not in snapshot (MISSING)"})
        if not prefix:
            findings.append({
                "severity": "warning", "code": "missing-subnet-prefix",
                "msg": f"Subnet {name}: addressPrefix MISSING in snapshot"})
        mapped.append(row)
        subnet_rows.append(row)
        if azure_id:
            by_azure_id[azure_id.lower()] = local_id
        by_type_name[("subnet", name.lower())] = local_id
        return row

    for resource, vnet in vnet_rows:
        subnets = _props(resource).get("subnets") or []
        for subnet in subnets if isinstance(subnets, list) else []:
            if not isinstance(subnet, dict):
                continue
            props = _props(subnet)
            add_subnet(_azure_name(subnet), vnet["id"],
                       props.get("addressPrefix") or subnet.get("addressPrefix"),
                       props.get("networkSecurityGroup") or subnet.get("networkSecurityGroup"),
                       str(subnet.get("id") or ""))

    for resource in raw_resources:
        if not isinstance(resource, dict):
            continue
        rtype = str(resource.get("type") or "").lower()
        name = _azure_name(resource)
        if rtype == _SUBNET:
            # Top-level subnet names are often "<vnet>/<subnet>".
            vnet_name, _, subnet_name = name.partition("/")
            parent_id = by_type_name.get(("vnet", vnet_name.lower()))
            if not parent_id:
                findings.append({
                    "severity": "warning", "code": "missing-parent-vnet",
                    "msg": f"Subnet {name}: parent VNet not in snapshot (MISSING)"})
                continue
            props = _props(resource)
            add_subnet(subnet_name or name, parent_id,
                       props.get("addressPrefix"),
                       props.get("networkSecurityGroup"),
                       str(resource.get("id") or ""))
        elif rtype == _NIC:
            props = _props(resource)
            configs = props.get("ipConfigurations") or []
            first = configs[0] if isinstance(configs, list) and configs else {}
            ip_props = _props(first) if isinstance(first, dict) else {}
            private_ip = str(ip_props.get("privateIPAddress") or "")
            parent_id = resolve_ref(ip_props.get("subnet"), "subnet")
            if not parent_id:
                findings.append({
                    "severity": "warning", "code": "missing-nic-subnet",
                    "msg": f"NIC {name}: subnet not in snapshot (MISSING); NIC skipped"})
                continue
            if not private_ip:
                findings.append({
                    "severity": "warning", "code": "missing-private-ip",
                    "msg": f"NIC {name}: privateIPAddress MISSING in snapshot"})
            local_id = new_id("vm", name)
            siblings = len([r for r in mapped
                            if r["kind"] == "vm" and r.get("parentId") == parent_id])
            mapped.append({"id": local_id, "kind": "vm", "name": name,
                           "parentId": parent_id, "privateIp": private_ip,
                           "x": 40, "y": 60 + siblings * 70})
            remember(resource, local_id, "vm")
        elif rtype in (_VNET, _NSG):
            continue
        else:
            unsupported.append({"type": str(resource.get("type") or "unknown"),
                                "name": name})

    if unsupported:
        findings.append({
            "severity": "info", "code": "unsupported-resources",
            "msg": f"{len(unsupported)} resource(s) not mapped to the "
                   "networking canvas (listed in unsupported)"})
    return {
        "name": "Connected Azure snapshot (read-only)",
        "resources": mapped,
        "findings": findings,
        "unsupported": unsupported[:100],
        "summary": {
            "input": len(raw_resources),
            "mapped": len(mapped),
            "unsupported": len(unsupported),
        },
        "source": "azure-snapshot-json",
        "read_only": True,
        "credentials_used": False,
        "azure_mutated": False,
    }
