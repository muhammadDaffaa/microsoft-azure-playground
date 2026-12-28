// Terraform (azurerm) export. Deterministic + honest like Bicep export:
// only properties the design carries; missing values are TODO comments,
// unmapped kinds are listed, never invented. Resource type names are the
// public azurerm provider names (azurerm_virtual_network, _subnet,
// _network_security_group, _route_table, _virtual_network_peering,
// _managed_disk, _virtual_machine_data_disk_attachment).
//
// Output is `terraform fmt`-canonical (attribute `=` alignment computed
// per contiguous group, the way fmt aligns them) and is validated in CI:
// scripts/terraform_validate.sh generates a representative topology
// (frontend/src/terraformFixture.ts), then runs terraform fmt -check,
// init -backend=false and validate against a pinned azurerm provider —
// no credentials, no plan, no apply. A design with TODO values will not
// validate until those TODOs are filled in; that is deliberate.
import { DISK_SKU, type BicepResource } from './bicepExport';
import { peeringFlags } from './topology';
import { normalizeNsgProtocol, splitNsgList } from './nsgRule';
import { endpointService } from './serviceEndpoints';

export function terraformFilename(name: string): string {
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'azure-playground';
  return `${base}.tf`;
}

/** HCL string literal: JSON escaping plus $${ / %%{ so a design name
 *  containing ${ or %{ stays literal text, not interpolation/directive. */
const q = (v: string) => JSON.stringify(v)
  .replace(/\$\{/g, () => '$${')
  .replace(/%\{/g, () => '%%{');
const baseLabel = (id: string) => id.toLowerCase().replace(/[^a-z0-9_]/g, '_').replace(/^([0-9])/, '_$1') || 'resource';
const comment = (v: string) => v.replace(/\s+/g, ' ').trim();

type Attr = [key: string, value: string];

/** Attribute lines aligned the way `terraform fmt` aligns a contiguous
 *  group: every `=` in the longest-key column. A string item is a
 *  comment line and breaks the alignment group (as fmt does). */
function attrs(indent: string, items: (Attr | string)[]): string[] {
  const out: string[] = [];
  let group: Attr[] = [];
  const flush = () => {
    const width = Math.max(...group.map(([k]) => k.length));
    for (const [k, v] of group) out.push(`${indent}${k.padEnd(width)} = ${v}`);
    group = [];
  };
  for (const item of items) {
    if (typeof item === 'string') { flush(); out.push(item); }
    else group.push(item);
  }
  flush();
  return out;
}

const TF_TYPE: Record<string, string> = {
  vnet: 'azurerm_virtual_network',
  subnet: 'azurerm_subnet',
  nsg: 'azurerm_network_security_group',
  'route-table': 'azurerm_route_table',
  routeTable: 'azurerm_route_table',
  peering: 'azurerm_virtual_network_peering',
  vnetPeering: 'azurerm_virtual_network_peering',
  managedDisk: 'azurerm_managed_disk',
};

export function designToTerraform(name: string, resources: BicepResource[]): string {
  const sorted = [...resources].sort((a, b) => a.kind.localeCompare(b.kind) || a.id.localeCompare(b.id));
  const byId = new Map(sorted.map((r) => [r.id, r]));

  // Labels are unique per resource type: ids that normalise to the same
  // label ("vnet-a" vs "vnet_a") get a deterministic _2, _3, ... suffix
  // instead of emitting a duplicate resource address.
  const used = new Map<string, Set<string>>();
  const claim = (type: string, desired: string): string => {
    const taken = used.get(type) ?? new Set<string>();
    used.set(type, taken);
    let candidate = desired;
    for (let n = 2; taken.has(candidate); n += 1) candidate = `${desired}_${n}`;
    taken.add(candidate);
    return candidate;
  };
  const primary = new Map<BicepResource, string>();
  for (const r of sorted) {
    const type = TF_TYPE[r.kind];
    if (type) primary.set(r, claim(type, baseLabel(r.id)));
  }
  /** Label of the (first) resource of `type` with this id, if it exists —
   *  a reference is only emitted when its target is really exported. */
  const refLabel = (type: string, id: string | undefined): string | undefined => {
    if (!id) return undefined;
    const target = sorted.find((r) => r.id === id && TF_TYPE[r.kind] === type);
    return target ? primary.get(target) : undefined;
  };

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
    const l = primary.get(r) ?? baseLabel(r.id);
    if (r.kind === 'vnet') {
      out.push(`resource "azurerm_virtual_network" "${l}" {`,
        ...attrs('  ', [
          ['name', q(r.name)],
          ['resource_group_name', 'var.resource_group_name'],
          ['location', 'var.location'],
          ...(r.addressSpace
            ? [['address_space', `[${q(r.addressSpace)}]`] as Attr]
            : ['  # TODO: address_space not specified in the design']),
        ]),
        '}', '');
    } else if (r.kind === 'subnet') {
      const parent = refLabel('azurerm_virtual_network', r.parentId);
      out.push(`resource "azurerm_subnet" "${l}" {`,
        ...attrs('  ', [
          ['name', q(r.name)],
          ['resource_group_name', 'var.resource_group_name'],
          ...(parent
            ? [['virtual_network_name', `azurerm_virtual_network.${parent}.name`] as Attr]
            : ['  # TODO: parent virtual network not specified']),
          ...(r.prefix
            ? [['address_prefixes', `[${q(r.prefix)}]`] as Attr]
            : ['  # TODO: address_prefixes not specified in the design']),
          // azurerm_subnet service_endpoints: Microsoft.* names only;
          // modelled prefixes are simulation-only, never emitted.
          ...(r.serviceEndpoints?.length
            ? [['service_endpoints',
                `[${r.serviceEndpoints.map((e) => q(endpointService(e))).join(', ')}]`] as Attr]
            : []),
        ]),
        '}', '');
      const nsg = refLabel('azurerm_network_security_group', r.nsgId);
      if (nsg) {
        const assoc = claim('azurerm_subnet_network_security_group_association', `${l}_nsg`);
        out.push(`resource "azurerm_subnet_network_security_group_association" "${assoc}" {`,
          ...attrs('  ', [
            ['subnet_id', `azurerm_subnet.${l}.id`],
            ['network_security_group_id', `azurerm_network_security_group.${nsg}.id`],
          ]),
          '}', '');
      }
      const routeTable = refLabel('azurerm_route_table', r.routeTableId);
      if (routeTable) {
        const assoc = claim('azurerm_subnet_route_table_association', `${l}_rt`);
        out.push(`resource "azurerm_subnet_route_table_association" "${assoc}" {`,
          ...attrs('  ', [
            ['subnet_id', `azurerm_subnet.${l}.id`],
            ['route_table_id', `azurerm_route_table.${routeTable}.id`],
          ]),
          '}', '');
      }
    } else if (r.kind === 'nsg') {
      out.push(`resource "azurerm_network_security_group" "${l}" {`,
        ...attrs('  ', [
          ['name', q(r.name)],
          ['resource_group_name', 'var.resource_group_name'],
          ['location', 'var.location'],
        ]));
      for (const rule of r.rules ?? []) {
        // Augmented field: one value keeps the singular argument; a
        // comma list uses the plural array argument. "*" collapses.
        const field = (singular: string, plural: string, value: string): Attr => {
          const parts = splitNsgList(value).filter(Boolean);
          if (parts.length <= 1 || parts.includes('*')) {
            return [singular, q(parts.includes('*') ? '*' : (parts[0] ?? '*'))];
          }
          return [plural, `[${parts.map(q).join(', ')}]`];
        };
        const proto = normalizeNsgProtocol(rule.protocol);
        out.push('  security_rule {',
          ...attrs('    ', [
            ['name', q(rule.name)],
            ['priority', String(Math.trunc(rule.priority))],
            ['direction', q(rule.direction === 'inbound' ? 'Inbound' : 'Outbound')],
            ['access', q(rule.access)],
            ['protocol', q(proto === '*' ? '*' : proto[0].toUpperCase() + proto.slice(1))],
            field('source_port_range', 'source_port_ranges', rule.source_port),
            field('destination_port_range', 'destination_port_ranges', rule.destination_port),
            field('source_address_prefix', 'source_address_prefixes', rule.source),
            field('destination_address_prefix', 'destination_address_prefixes', rule.destination),
          ]),
          '  }');
      }
      out.push('}', '');
    } else if (r.kind === 'route-table' || r.kind === 'routeTable') {
      out.push(`resource "azurerm_route_table" "${l}" {`,
        ...attrs('  ', [
          ['name', q(r.name)],
          ['resource_group_name', 'var.resource_group_name'],
          ['location', 'var.location'],
        ]));
      for (const route of r.routes ?? []) {
        const prefix = route.prefix ?? route.addressPrefix ?? route.address_prefix;
        const hop = route.nextHopType ?? route.next_hop_type;
        const ip = route.nextHopIpAddress ?? route.next_hop_ip ?? route.next_hop_ip_address;
        out.push('  route {',
          ...attrs('    ', [
            ['name', q(route.name)],
            ...(prefix ? [['address_prefix', q(prefix)] as Attr] : ['    # TODO: address_prefix']),
            ...(hop ? [['next_hop_type', q(hop)] as Attr] : ['    # TODO: next_hop_type']),
            ...(ip ? [['next_hop_in_ip_address', q(ip)] as Attr] : []),
          ]),
          '  }');
      }
      out.push('}', '');
    } else if (r.kind === 'peering' || r.kind === 'vnetPeering') {
      // Azure peering is two directional resources; emit both halves
      // with their own flags.
      const local = refLabel('azurerm_virtual_network', r.localVnetId);
      const remote = refLabel('azurerm_virtual_network', r.remoteVnetId);
      const flags = peeringFlags(r as never);
      const directions = [
        { from: local, to: remote, flags: flags.local, label: l, name: r.name },
        { from: remote, to: local, flags: flags.remote,
          label: claim('azurerm_virtual_network_peering', `${l}_reverse`),
          name: `${r.name}-reverse` },
      ];
      for (const d of directions) {
        out.push(`resource "azurerm_virtual_network_peering" "${d.label}" {`,
          ...attrs('  ', [
            ['name', q(d.name)],
            ['resource_group_name', 'var.resource_group_name'],
            ...(d.from
              ? [['virtual_network_name', `azurerm_virtual_network.${d.from}.name`] as Attr]
              : ['  # TODO: local virtual network']),
            ...(d.to
              ? [['remote_virtual_network_id', `azurerm_virtual_network.${d.to}.id`] as Attr]
              : ['  # TODO: remote virtual network']),
            ['allow_virtual_network_access', String(d.flags.allowVirtualNetworkAccess)],
            ['allow_forwarded_traffic', String(d.flags.allowForwardedTraffic)],
            ['allow_gateway_transit', String(d.flags.allowGatewayTransit)],
            ['use_remote_gateways', String(d.flags.useRemoteGateways)],
          ]),
          '}', '');
      }
    } else if (r.kind === 'managedDisk') {
      const sku = r.diskType ? DISK_SKU[r.diskType] : undefined;
      out.push(`resource "azurerm_managed_disk" "${l}" {`,
        ...attrs('  ', [
          ['name', q(r.name)],
          ['resource_group_name', 'var.resource_group_name'],
          ['location', 'var.location'],
          ...(sku
            ? [['storage_account_type', q(sku)] as Attr]
            : ['  # TODO: storage_account_type — disk type MISSING/unmapped in the design (Premium_LRS | StandardSSD_LRS | Standard_LRS)']),
          ['create_option', q('Empty')],
          ...(typeof r.sizeGb === 'number'
            ? [['disk_size_gb', String(Math.trunc(r.sizeGb))] as Attr]
            : ['  # TODO: disk_size_gb MISSING in the design (required for Empty)']),
        ]),
        '}', '');
    } else if (r.kind === 'vm') {
      out.push(`# TODO: VM "${comment(r.name)}" — size/image/admin credentials are not`,
        '# specified in the design; add azurerm_linux_virtual_machine or',
        '# azurerm_windows_virtual_machine with your verified values.');
      // Attachment needs that VM's id, so it rides as an exact TODO
      // snippet (real disk reference, LUN, caching from the design).
      for (const d of r.dataDisks ?? []) {
        const disk = byId.get(d.diskId);
        const diskLabel = refLabel('azurerm_managed_disk', d.diskId);
        if (disk?.kind === 'managedDisk' && diskLabel) {
          out.push(`# TODO: attach "${comment(disk.name)}" to that VM:`,
            `# resource "azurerm_virtual_machine_data_disk_attachment" "${diskLabel}_attach" {`,
            `#   managed_disk_id    = azurerm_managed_disk.${diskLabel}.id`,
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
