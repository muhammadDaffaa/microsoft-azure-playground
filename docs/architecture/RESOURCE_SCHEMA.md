# Resource Schema & Catalog Model

Status: registry skeleton IMPLEMENTED 23 Dec 2026 (app/registry.py,
GET /api/registry); full schema-driven forms remain PROPOSED.

## Two layers: type registry vs project instances

**Resource type** (registry, versioned with the app): one entry per kind of
thing. **Resource instance** (in a project document): an occurrence with its
own id, name, parent, configuration, and layout. The current catalog conflates
these (a service row is both); the registry separates them so two VMs can
differ and a subnet can contain NICs.

```jsonc
// Resource type (registry entry, illustrative)
{
  "type": "azure.networkSecurityGroup",
  "provider": "azure",
  "display_name": "Network Security Group",
  "category": "Networking",
  "icon": "icons/network-security-groups.svg",
  "capabilities": ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
  "config_schema": { /* JSON-Schema-like field definitions, see below */ },
  "default_config": { "rules": [] },
  "ports": [
    { "id": "associate-subnet", "kind": "association", "accepts": ["azure.subnet"] },
    { "id": "associate-nic", "kind": "association", "accepts": ["azure.networkInterface"] }
  ],
  "containment": { "can_contain": [], "contained_by": ["azure.resourceGroup"] },
  "dependencies": [],
  "validation_rules": ["nsg.rule.priority.uniquePerDirection"],
  "simulation": { "module": "simcore.policy.nsg", "scope": "docs/architecture/NETWORK_BEHAVIOR.md#nsg" },
  "deployment": { "bicep_type": "Microsoft.Network/networkSecurityGroups", "status": "export-only" },
  "docs": [{ "title": "How network security groups filter network traffic",
             "url": "https://learn.microsoft.com/...", "checked_at": "2026-12-23" }]
}
```

Capability status rules: `VISUAL` = placeable/drawn; `CONFIGURABLE` = schema
+ validation; `CONNECTABLE` = typed ports with connection validation;
`SIMULATABLE` = behaviour implemented in simcore **and** covered by tests
mapped to cited docs; `DEPLOYABLE` = IaC export exists (deployment itself is
out of scope until separately approved). Status is per type, shown in the
palette, and never upgraded by intention.

Config schema fields carry: key, label, type (string/number/boolean/enum/
cidr/ip/port/rule-table/route-table), default, constraints, help text, docs
reference. Server validates authoritatively; client renders forms from the
same schema (continuing the current `resource_config.py` pattern, generalised).

## MVP registry (first networking release)

| Type | Capabilities at MVP | Key configuration |
|---|---|---|
| `core.internet` | VISUAL, CONNECTABLE, SIMULATABLE | — (egress/ingress boundary) |
| `azure.virtualNetwork` | all except DEPLOYABLE | address spaces[], DNS servers |
| `azure.subnet` | all except DEPLOYABLE | prefix, NSG ref, route table ref |
| `azure.virtualMachine` | all except DEPLOYABLE | OS, size, power state |
| `azure.networkInterface` | all except DEPLOYABLE | subnet ref, private IP (auto/manual), public IP ref, NSG ref |
| `azure.publicIpAddress` | CONFIGURABLE, CONNECTABLE, SIMULATABLE | SKU, allocation |
| `azure.networkSecurityGroup` | all except DEPLOYABLE | rule table (defaults implicit, shown read-only) |
| `azure.routeTable` (+ routes as config rows) | all except DEPLOYABLE | routes[], propagate gateway routes |
| `azure.virtualNetworkPeering` | all except DEPLOYABLE | allow VNet access, forwarded traffic, gateway transit, use remote gateways |
| `azure.vpnGateway` | all except DEPLOYABLE | SKU, active-active, BGP (route model) |
| `azure.localNetworkGateway` | all except DEPLOYABLE | gateway IP/FQDN, address prefixes[] |
| `azure.vpnConnection` | all except DEPLOYABLE | tunnel state (modelled), BGP on/off |
| `hybrid.onPremisesNetwork` / `hybrid.router` / `hybrid.host` | all except DEPLOYABLE | LAN prefixes, host IP |
| `azure.virtualAppliance` (generic NVA/forwarder) | all except DEPLOYABLE | forwarding on/off, private IP |

Note on scope honesty: the master prompt's MVP list omitted VPN Gateway,
Local Network Gateway, connection, public IP, and an appliance, but its
Scenario 6 (hub-spoke via hub) and Scenario 7 (hybrid VPN) cannot be
simulated truthfully without them. They are included above as the minimum
truthful set; Azure Firewall rule evaluation follows in the next increment
(the appliance covers forwarding first).

Existing 47 playable services migrate into the registry with their current
honest status: most are `VISUAL + CONFIGURABLE` plus architecture-lab
behaviour, **not** network-`SIMULATABLE`, and are labelled as such until
simcore behaviour exists. The 46 catalog-only rows remain `VISUAL`-catalog
entries (searchable, not placeable) until validated.

## Target catalog (direction, added only with honest status)

- **Network**: VNet, Subnet, NIC, Public/Private IP, NSG, Route Table/UDR,
  VNet Peering, Azure Firewall, NAT Gateway, VPN Gateway, Local Network
  Gateway, ExpressRoute (+ gateway), Private Endpoint, Private DNS Zone,
  Azure Bastion, Application Gateway, Load Balancer, DNS Server, Internet.
- **Compute**: Windows/Linux VM, VM Scale Set, AKS, App Service, Functions,
  Container Apps.
- **Storage/Database**: Storage Account, Managed Disk, Azure SQL, PostgreSQL,
  Cosmos DB, Recovery Services Vault.
- **Identity/Security**: Microsoft Entra ID, Managed Identity, RBAC, Key Vault,
  Defender for Cloud (representation).
- **Hybrid**: On-premises Datacenter, Physical Server, VMware vSphere, VM,
  Physical Router, Firewall Appliance, Branch Office, Corporate Network,
  Site-to-Site VPN, ExpressRoute connection.

Each addition requires: registry entry, schema, ports, validation, docs
citation with checked date, and — before `SIMULATABLE` — simcore behaviour +
tests. Breadth never outruns truth.
