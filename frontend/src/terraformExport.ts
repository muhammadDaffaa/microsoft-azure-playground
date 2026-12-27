// Terraform (azurerm) export. Deterministic + honest like Bicep export:
// only properties the design carries; missing values are TODO comments,
// unmapped kinds are listed, never invented. Resource type names are the
// public azurerm provider names (azurerm_virtual_network, _subnet,
// _network_security_group, _route_table, _virtual_network_peering).
import type { BicepResource } from './bicepExport';
import { normalizeNsgProtocol, splitNsgList } from './nsgRule';

export function terraformFilename(name: string): string {
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'azure-playground';
  return `${base}.tf`;
}
const q = (v: string) => JSON.stringify(v);
const label = (id: string) => id.toLowerCase().replace(/[^a-z0-9_]/g, '_').replace(/^([0-9])/, '_$1') || 'resource';
const comment = (v: string) => v.replace(/\s+/g, ' ').trim();

export function designToTerraform(name: string, resources: BicepResource[]): string {
  const sorted = [...resources].sort((a, b) => a.kind.localeCompare(b.kind) || a.id.localeCompare(b.id));
  const byId = new Map(sorted.map((r) => [r.id, r]));
  const out: string[] = [
    `# ${comment(name)} — exported from Azure Playground (design topology).`,
    '# TODO comments mark values the design does not specify; nothing is invented.',
    '# Requires: terraform { required_providers { azurerm = { source = "hashicorp/azurerm" } } }',
    '# and an existing resource group + location supplied by you.',
    '',
    'variable "resource_group_name" { type = string }',
    'variable "location" { type = string }',
    '',
  ];
  for (const r of sorted) {
    const l = label(r.id);
    if (r.kind === 'vnet') {
      out.push(`resource "azurerm_virtual_network" "${l}" {`,
        `  name                = ${q(r.name)}`,
        '  resource_group_name = var.resource_group_name',
        '  location            = var.location',
        ...(r.addressSpace ? [`  address_space       = [${q(r.addressSpace)}]`]
          : ['  # TODO: address_space not specified in the design']),
        '}', '');
    } else if (r.kind === 'subnet') {
      const parent = r.parentId ? byId.get(r.parentId) : undefined;
      out.push(`resource "azurerm_subnet" "${l}" {`,
        `  name                 = ${q(r.name)}`,
        '  resource_group_name  = var.resource_group_name',
        parent ? `  virtual_network_name = azurerm_virtual_network.${label(parent.id)}.name`
               : '  # TODO: parent virtual network not specified',
        ...(r.prefix ? [`  address_prefixes     = [${q(r.prefix)}]`]
          : ['  # TODO: address_prefixes not specified in the design']),
        '}', '');
      if (r.nsgId && byId.has(r.nsgId)) {
        out.push(`resource "azurerm_subnet_network_security_group_association" "${l}_nsg" {`,
          `  subnet_id                 = azurerm_subnet.${l}.id`,
          `  network_security_group_id = azurerm_network_security_group.${label(r.nsgId)}.id`,
          '}', '');
      }
      if (r.routeTableId && byId.has(r.routeTableId)) {
        out.push(`resource "azurerm_subnet_route_table_association" "${l}_rt" {`,
          `  subnet_id      = azurerm_subnet.${l}.id`,
          `  route_table_id = azurerm_route_table.${label(r.routeTableId)}.id`,
          '}', '');
      }
    } else if (r.kind === 'nsg') {
      out.push(`resource "azurerm_network_security_group" "${l}" {`,
        `  name                = ${q(r.name)}`,
        '  resource_group_name = var.resource_group_name',
        '  location            = var.location');
      for (const rule of r.rules ?? []) {
        // Augmented field: one value keeps the singular argument; a
        // comma list uses the plural array argument. "*" collapses.
        const field = (singular: string, plural: string, value: string) => {
          const parts = splitNsgList(value).filter(Boolean);
          if (parts.length <= 1 || parts.includes('*')) {
            return `    ${singular.padEnd(29)}= ${q(parts.includes('*') ? '*' : (parts[0] ?? '*'))}`;
          }
          return `    ${plural.padEnd(29)}= [${parts.map(q).join(', ')}]`;
        };
        const proto = normalizeNsgProtocol(rule.protocol);
        out.push('  security_rule {',
          `    name                       = ${q(rule.name)}`,
          `    priority                   = ${rule.priority}`,
          `    direction                  = ${q(rule.direction === 'inbound' ? 'Inbound' : 'Outbound')}`,
          `    access                     = ${q(rule.access)}`,
          `    protocol                   = ${q(proto === '*' ? '*' : proto[0].toUpperCase() + proto.slice(1))}`,
          field('source_port_range', 'source_port_ranges', rule.source_port),
          field('destination_port_range', 'destination_port_ranges', rule.destination_port),
          field('source_address_prefix', 'source_address_prefixes', rule.source),
          field('destination_address_prefix', 'destination_address_prefixes', rule.destination),
          '  }');
      }
      out.push('}', '');
    } else if (r.kind === 'route-table' || r.kind === 'routeTable') {
      out.push(`resource "azurerm_route_table" "${l}" {`,
        `  name                = ${q(r.name)}`,
        '  resource_group_name = var.resource_group_name',
        '  location            = var.location');
      for (const route of r.routes ?? []) {
        const prefix = route.prefix ?? route.addressPrefix ?? route.address_prefix;
        const hop = route.nextHopType ?? route.next_hop_type;
        const ip = route.nextHopIpAddress ?? route.next_hop_ip ?? route.next_hop_ip_address;
        out.push('  route {',
          `    name           = ${q(route.name)}`,
          ...(prefix ? [`    address_prefix = ${q(prefix)}`] : ['    # TODO: address_prefix']),
          ...(hop ? [`    next_hop_type  = ${q(hop)}`] : ['    # TODO: next_hop_type']),
          ...(ip ? [`    next_hop_in_ip_address = ${q(ip)}`] : []),
          '  }');
      }
      out.push('}', '');
    } else if (r.kind === 'peering' || r.kind === 'vnetPeering') {
      const local = r.localVnetId ? byId.get(r.localVnetId) : undefined;
      const remote = r.remoteVnetId ? byId.get(r.remoteVnetId) : undefined;
      out.push(`resource "azurerm_virtual_network_peering" "${l}" {`,
        `  name                      = ${q(r.name)}`,
        '  resource_group_name       = var.resource_group_name',
        local ? `  virtual_network_name      = azurerm_virtual_network.${label(local.id)}.name`
              : '  # TODO: local virtual network',
        remote ? `  remote_virtual_network_id = azurerm_virtual_network.${label(remote.id)}.id`
               : '  # TODO: remote virtual network',
        ...(r.allowForwardedTraffic !== undefined
          ? [`  allow_forwarded_traffic   = ${r.allowForwardedTraffic}`] : []),
        ...(r.allowGatewayTransit !== undefined
          ? [`  allow_gateway_transit     = ${r.allowGatewayTransit}`] : []),
        ...(r.useRemoteGateways !== undefined
          ? [`  use_remote_gateways       = ${r.useRemoteGateways}`] : []),
        '  # NOTE: Azure peering needs the reverse peering too; add it explicitly.',
        '}', '');
    } else if (r.kind === 'vm') {
      out.push(`# TODO: VM "${comment(r.name)}" — size/image/admin credentials are not`,
        '# specified in the design; add azurerm_linux_virtual_machine or',
        '# azurerm_windows_virtual_machine with your verified values.', '');
    } else {
      out.push(`# Unmapped kind "${comment(r.kind)}" (${comment(r.name)}): not exported.`, '');
    }
  }
  return out.join('\n');
}
