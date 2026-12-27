// Terraform (azurerm) export. Deterministic + honest like Bicep export:
// only properties the design carries; missing values are TODO comments,
// unmapped kinds are listed, never invented. Resource type names are the
// public azurerm provider names (azurerm_virtual_network, _subnet,
// _network_security_group, _route_table, _virtual_network_peering,
// _managed_disk, _virtual_machine_data_disk_attachment).
import { DISK_SKU, type BicepResource } from './bicepExport';
import { peeringFlags } from './topology';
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
      // Azure peering is two directional resources; emit both halves
      // with their own flags.
      const local = r.localVnetId ? byId.get(r.localVnetId) : undefined;
      const remote = r.remoteVnetId ? byId.get(r.remoteVnetId) : undefined;
      const flags = peeringFlags(r as never);
      const directions = [
        { from: local, to: remote, flags: flags.local, label: l, name: r.name },
        { from: remote, to: local, flags: flags.remote,
          label: `${l}_reverse`, name: `${r.name}-reverse` },
      ];
      for (const d of directions) {
        out.push(`resource "azurerm_virtual_network_peering" "${d.label}" {`,
          `  name                      = ${q(d.name)}`,
          '  resource_group_name       = var.resource_group_name',
          d.from ? `  virtual_network_name      = azurerm_virtual_network.${label(d.from.id)}.name`
                 : '  # TODO: local virtual network',
          d.to ? `  remote_virtual_network_id = azurerm_virtual_network.${label(d.to.id)}.id`
               : '  # TODO: remote virtual network',
          `  allow_virtual_network_access = ${d.flags.allowVirtualNetworkAccess}`,
          `  allow_forwarded_traffic   = ${d.flags.allowForwardedTraffic}`,
          `  allow_gateway_transit     = ${d.flags.allowGatewayTransit}`,
          `  use_remote_gateways       = ${d.flags.useRemoteGateways}`,
          '}', '');
      }
    } else if (r.kind === 'managedDisk') {
      const sku = r.diskType ? DISK_SKU[r.diskType] : undefined;
      out.push(`resource "azurerm_managed_disk" "${l}" {`,
        `  name                 = ${q(r.name)}`,
        '  resource_group_name  = var.resource_group_name',
        '  location             = var.location',
        ...(sku ? [`  storage_account_type = ${q(sku)}`]
          : ['  # TODO: storage_account_type — disk type MISSING/unmapped in the design (Premium_LRS | StandardSSD_LRS | Standard_LRS)']),
        '  create_option        = "Empty"',
        ...(typeof r.sizeGb === 'number' ? [`  disk_size_gb         = ${Math.trunc(r.sizeGb)}`]
          : ['  # TODO: disk_size_gb MISSING in the design (required for Empty)']),
        '}', '');
    } else if (r.kind === 'vm') {
      out.push(`# TODO: VM "${comment(r.name)}" — size/image/admin credentials are not`,
        '# specified in the design; add azurerm_linux_virtual_machine or',
        '# azurerm_windows_virtual_machine with your verified values.');
      // Attachment needs that VM's id, so it rides as an exact TODO
      // snippet (real disk reference, LUN, caching from the design).
      for (const d of r.dataDisks ?? []) {
        const disk = byId.get(d.diskId);
        if (disk?.kind === 'managedDisk') {
          out.push(`# TODO: attach "${comment(disk.name)}" to that VM:`,
            `# resource "azurerm_virtual_machine_data_disk_attachment" "${label(d.diskId)}_attach" {`,
            `#   managed_disk_id    = azurerm_managed_disk.${label(d.diskId)}.id`,
            '#   virtual_machine_id = <the VM resource above>.id # TODO',
            `#   lun                = ${Math.trunc(d.lun)}`,
            `#   caching            = ${q(d.hostCaching)}`,
            '# }');
        } else {
          out.push(`# TODO: data disk "${comment(d.diskId)}" (LUN ${Math.trunc(d.lun)}) is not in the design — attachment omitted.`);
        }
      }
      out.push('');
    } else {
      out.push(`# Unmapped kind "${comment(r.kind)}" (${comment(r.name)}): not exported.`, '');
    }
  }
  return out.join('\n');
}
