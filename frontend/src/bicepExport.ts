// Bicep export of the current design. Deterministic (same topology =>
// same file, independent of input order) and honest: only properties the
// design actually carries are emitted. Anything the design does not
// specify (VM size/image/admin, gateway SKU, ...) is a TODO comment, never
// an invented value; unmapped kinds are listed as comments, not dropped.
//
// Resource shapes/API versions verified against Microsoft Learn Bicep
// references (checked 23 Dec 2026): virtualNetworks + virtualNetworkPeerings
// @2024-05-01, networkSecurityGroups + networkInterfaces @2022-07-01,
// routeTables @2023-11-01, virtualNetworkGateways +
// localNetworkGateways + connections @2023-11-01 (sku/gatewayType Vpn/
// vpnType RouteBased, gatewayIpAddress + localNetworkAddressSpace,
// connectionType IPsec + virtualNetworkGateway1/localNetworkGateway2/
// sharedKey; checked 27 Dec 2026), Microsoft.Compute/disks @2022-03-02
// (sku Premium_LRS|StandardSSD_LRS|Standard_LRS, creationData
// createOption Empty, diskSizeGB; checked 27 Dec 2026). Subnet routeTable association uses the same
// { id } sub-resource shape as the verified networkSecurityGroup one.
import type { DataDiskAttachment, NsgRule, PeeringFlags, ServiceEndpointEntry } from './types';
import { endpointService } from './serviceEndpoints';
import { peeringFlags } from './topology';
import { normalizeNsgProtocol, splitNsgList } from './nsgRule';

export interface BicepRoute {
  name: string;
  prefix?: string;
  addressPrefix?: string;
  address_prefix?: string;
  nextHopType?: string;
  next_hop_type?: string;
  nextHopIpAddress?: string;
  next_hop_ip?: string;
  next_hop_ip_address?: string;
}

/** Structural input: LabResource satisfies this; future kinds (route
 *  table, peering, gateway, ...) ride the same shape where present. */
export interface BicepResource {
  id: string;
  kind: string;
  name: string;
  parentId?: string;
  addressSpace?: string;
  prefix?: string;
  privateIp?: string;
  nsgId?: string;
  rules?: NsgRule[];
  routeTableId?: string;
  serviceEndpoints?: ServiceEndpointEntry[]; // subnet
  routes?: BicepRoute[];
  remoteVnetId?: string;
  localVnetId?: string;
  peeringLocal?: PeeringFlags;
  peeringRemote?: PeeringFlags;
  // Legacy flat peering flags, migrated like the canvas loader.
  allowVirtualNetworkAccess?: boolean;
  allowForwardedTraffic?: boolean;
  allowGatewayTransit?: boolean;
  useRemoteGateways?: boolean;
  sku?: string; // vpnGateway
  gatewayIp?: string; // localNetworkGateway
  addressPrefixes?: string[]; // localNetworkGateway on-premises prefixes
  vpnGatewayId?: string; // vpnConnection
  localNetworkGatewayId?: string; // vpnConnection
  tunnelState?: string; // vpnConnection modelled state (not an ARM prop)
  bgp?: boolean; // vpnConnection
  forwardingEnabled?: boolean; // nva IP forwarding
  disableBgpRoutePropagation?: boolean;
  diskType?: string; // managedDisk plain type (Premium SSD, ...)
  sizeGb?: number; // managedDisk
  dataDisks?: DataDiskAttachment[]; // vm attachments
}

/** Plain disk type -> ARM sku name (Microsoft Learn disks reference). */
export const DISK_SKU: Record<string, string> = {
  'Premium SSD': 'Premium_LRS',
  'Standard SSD': 'StandardSSD_LRS',
  'Standard HDD': 'Standard_LRS',
};

const KIND_RANK: Record<string, number> = {
  nsg: 0, 'route-table': 1, routeTable: 1, vnet: 2, peering: 3,
  vnetPeering: 3, managedDisk: 4, vm: 5, nva: 5,
  localNetworkGateway: 6, vpnGateway: 7, vpnConnection: 8,
};

/** Bicep single-quoted string literal (escapes \, ', ${, newlines). */
export function bicepString(value: string): string {
  const escaped = value
    .replace(/\\/g, '\\\\')
    .replace(/'/g, "\\'")
    .replace(/\$\{/g, '\\${')
    .replace(/\r/g, '\\r')
    .replace(/\n/g, '\\n')
    .replace(/\t/g, '\\t');
  return `'${escaped}'`;
}

/** Comment-safe text: one line, no comment terminators to escape in //. */
function commentText(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

/** Deterministic Bicep symbolic name from a resource id (deduped by caller). */
export function bicepSymbol(id: string, kind: string): string {
  const parts = id.split(/[^A-Za-z0-9]+/).filter(Boolean);
  let symbol = parts
    .map((p, i) => (i === 0 ? p[0].toLowerCase() + p.slice(1) : p[0].toUpperCase() + p.slice(1)))
    .join('');
  if (!symbol || /^[0-9]/.test(symbol)) symbol = `${kind}${symbol}`;
  return symbol.replace(/[^A-Za-z0-9]/g, '') || kind;
}

const PROTOCOLS: Record<string, string> = {
  tcp: 'Tcp', udp: 'Udp', icmp: 'Icmp', ah: 'Ah', esp: 'Esp', '*': '*',
};

// Augmented field: one value keeps the singular ARM property; a comma
// list uses the plural array property. "*" anywhere collapses to "*".
function ruleFieldLines(indent: string, singular: string, plural: string,
                        value: string): string[] {
  const parts = splitNsgList(value).filter(Boolean);
  if (parts.length <= 1 || parts.includes('*')) {
    return [`${indent}    ${singular}: ${bicepString(parts.includes('*') ? '*' : (parts[0] ?? '*'))}`];
  }
  return [`${indent}    ${plural}: [${parts.map(bicepString).join(', ')}]`];
}

function ruleLines(rule: NsgRule, indent: string): string[] {
  const protocol = PROTOCOLS[normalizeNsgProtocol(rule.protocol)] ?? rule.protocol;
  const direction = rule.direction === 'outbound' ? 'Outbound' : 'Inbound';
  return [
    `${indent}{`,
    `${indent}  name: ${bicepString(rule.name)}`,
    `${indent}  properties: {`,
    `${indent}    priority: ${Math.trunc(rule.priority)}`,
    `${indent}    direction: ${bicepString(direction)}`,
    `${indent}    access: ${bicepString(rule.access)}`,
    `${indent}    protocol: ${bicepString(protocol)}`,
    ...ruleFieldLines(indent, 'sourceAddressPrefix', 'sourceAddressPrefixes', rule.source),
    ...ruleFieldLines(indent, 'sourcePortRange', 'sourcePortRanges', rule.source_port),
    ...ruleFieldLines(indent, 'destinationAddressPrefix', 'destinationAddressPrefixes', rule.destination),
    ...ruleFieldLines(indent, 'destinationPortRange', 'destinationPortRanges', rule.destination_port),
    `${indent}  }`,
    `${indent}}`,
  ];
}

/** Generate main.bicep content for the design. Pure and deterministic. */
export function designToBicep(projectName: string, resources: BicepResource[]): string {
  const sorted = [...resources].sort((a, b) =>
    (KIND_RANK[a.kind] ?? 9) - (KIND_RANK[b.kind] ?? 9)
    || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
  const byId = new Map(sorted.map((r) => [r.id, r]));

  const symbols = new Map<string, string>();
  const used = new Set<string>();
  for (const r of sorted) {
    let symbol = bicepSymbol(r.id, r.kind);
    if (used.has(symbol)) {
      let n = 2;
      while (used.has(`${symbol}${n}`)) n += 1;
      symbol = `${symbol}${n}`;
    }
    used.add(symbol);
    symbols.set(r.id, symbol);
  }
  const sym = (id: string) => symbols.get(id) as string;

  const lines: string[] = [
    `// ${commentText(projectName) || 'Azure Playground design'} — generated by Azure Playground`,
    '// (independent lab, not Microsoft). Deterministic export of the design',
    '// topology only: properties the design does not specify are TODO',
    '// comments below, never invented values. Review before deploying.',
    '',
    "@description('Azure region for all resources. Defaults to the resource group region; the design does not pin one.')",
    'param location string = resourceGroup().location',
    '',
  ];
  if (sorted.some((r) => r.kind === 'vpnConnection')) {
    lines.push(
      "@description('IPsec shared key for the VPN connection. Supplied at deploy time; never stored in the design.')",
      '@secure()',
      'param vpnSharedKey string',
      '',
    );
  }
  const unmapped: string[] = [];

  // NSGs first: subnets/NICs reference them by symbol.
  for (const r of sorted.filter((x) => x.kind === 'nsg')) {
    lines.push(
      `resource ${sym(r.id)} 'Microsoft.Network/networkSecurityGroups@2022-07-01' = {`,
      `  name: ${bicepString(r.name)}`,
      '  location: location',
      '  properties: {',
    );
    const rules = r.rules ?? [];
    if (rules.length) {
      lines.push('    securityRules: [');
      for (const rule of rules) lines.push(...ruleLines(rule, '      '));
      lines.push('    ]');
    } else {
      lines.push('    securityRules: [] // no custom rules in the design; Azure default rules still apply');
    }
    lines.push('  }', '}', '');
  }

  // Route tables (where present in the design state).
  for (const r of sorted.filter((x) => x.kind === 'route-table' || x.kind === 'routeTable')) {
    lines.push(
      `resource ${sym(r.id)} 'Microsoft.Network/routeTables@2023-11-01' = {`,
      `  name: ${bicepString(r.name)}`,
      '  location: location',
      '  properties: {',
    );
    if (typeof r.disableBgpRoutePropagation === 'boolean') {
      lines.push(`    disableBgpRoutePropagation: ${r.disableBgpRoutePropagation}`);
    }
    const routes = r.routes ?? [];
    if (routes.length) {
      lines.push('    routes: [');
      for (const route of routes) {
        const prefix = route.addressPrefix ?? route.address_prefix ?? route.prefix;
        const nextHopType = route.nextHopType ?? route.next_hop_type;
        const nextHopIp = route.nextHopIpAddress ?? route.next_hop_ip_address ?? route.next_hop_ip;
        lines.push('      {', `        name: ${bicepString(route.name)}`, '        properties: {');
        if (prefix) lines.push(`          addressPrefix: ${bicepString(prefix)}`);
        else lines.push('          // TODO: addressPrefix MISSING in the design');
        if (nextHopType) lines.push(`          nextHopType: ${bicepString(nextHopType)}`);
        else lines.push('          // TODO: nextHopType MISSING in the design (required)');
        if (nextHopIp) lines.push(`          nextHopIpAddress: ${bicepString(nextHopIp)}`);
        lines.push('        }', '      }');
      }
      lines.push('    ]');
    } else {
      lines.push('    routes: [] // no user-defined routes in the design');
    }
    lines.push('  }', '}', '');
  }

  // VNets with their subnets inline (subnet NSG / route-table association).
  const subnetsOf = (vnetId: string) =>
    sorted.filter((x) => x.kind === 'subnet' && x.parentId === vnetId);
  for (const r of sorted.filter((x) => x.kind === 'vnet')) {
    lines.push(
      `resource ${sym(r.id)} 'Microsoft.Network/virtualNetworks@2024-05-01' = {`,
      `  name: ${bicepString(r.name)}`,
      '  location: location',
      '  properties: {',
    );
    if (r.addressSpace) {
      lines.push('    addressSpace: {', `      addressPrefixes: [${bicepString(r.addressSpace)}]`, '    }');
    } else {
      lines.push('    // TODO: addressSpace MISSING in the design — set addressPrefixes before deploying');
    }
    const subnets = subnetsOf(r.id);
    if (subnets.length) {
      lines.push('    subnets: [');
      for (const sn of subnets) {
        lines.push('      {', `        name: ${bicepString(sn.name)}`, '        properties: {');
        if (sn.prefix) lines.push(`          addressPrefix: ${bicepString(sn.prefix)}`);
        else lines.push('          // TODO: subnet addressPrefix MISSING in the design');
        if (sn.nsgId && byId.get(sn.nsgId)?.kind === 'nsg') {
          lines.push('          networkSecurityGroup: {', `            id: ${sym(sn.nsgId)}.id`, '          }');
        } else if (sn.nsgId) {
          lines.push(`          // TODO: associated NSG '${commentText(sn.nsgId)}' is not in the design — association omitted`);
        }
        if (sn.routeTableId && symbols.has(sn.routeTableId)
          && ['route-table', 'routeTable'].includes(byId.get(sn.routeTableId)?.kind ?? '')) {
          lines.push('          routeTable: {', `            id: ${sym(sn.routeTableId)}.id`, '          }');
        } else if (sn.routeTableId) {
          lines.push(`          // TODO: associated route table '${commentText(sn.routeTableId)}' is not in the design — association omitted`);
        }
        if (sn.serviceEndpoints?.length) {
          // ARM shape verified on Microsoft Learn Bicep references
          // (checked 28 Dec 2026): serviceEndpoints: [{service}].
          // Modelled prefixes are simulation-only, never emitted.
          lines.push('          serviceEndpoints: [');
          for (const entry of sn.serviceEndpoints) {
            lines.push(`            { service: ${bicepString(endpointService(entry))} }`);
          }
          lines.push('          ]');
        }
        lines.push('        }', '      }');
      }
      lines.push('    ]');
    }
    lines.push('  }', '}', '');
  }
  for (const sn of sorted.filter((x) => x.kind === 'subnet')) {
    if (!sn.parentId || byId.get(sn.parentId)?.kind !== 'vnet') {
      unmapped.push(`subnet '${commentText(sn.name)}' (${commentText(sn.id)}): parent VNet MISSING in the design — not emitted`);
    }
  }

  // VNet peerings: Azure needs one peering resource per direction,
  // each with its own directional flags (local->remote, remote->local).
  for (const r of sorted.filter((x) => x.kind === 'peering' || x.kind === 'vnetPeering')) {
    const localId = r.localVnetId ?? r.parentId;
    const local = localId ? byId.get(localId) : undefined;
    const remote = r.remoteVnetId ? byId.get(r.remoteVnetId) : undefined;
    if (local?.kind !== 'vnet' || remote?.kind !== 'vnet') {
      unmapped.push(`peering '${commentText(r.name)}' (${commentText(r.id)}): local/remote VNet MISSING in the design — not emitted`);
      continue;
    }
    const flags = peeringFlags(r as never);
    const directions = [
      { from: local, to: remote, flags: flags.local,
        symbol: sym(r.id), name: r.name },
      { from: remote, to: local, flags: flags.remote,
        symbol: `${sym(r.id)}Reverse`, name: `${r.name}-reverse` },
    ];
    for (const d of directions) {
      lines.push(
        `// Peering ${commentText(d.from.name)} -> ${commentText(d.to.name)} (directional flags for this half).`,
        `resource ${d.symbol} 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01' = {`,
        `  parent: ${sym(d.from.id)}`,
        `  name: ${bicepString(d.name)}`,
        '  properties: {',
        '    remoteVirtualNetwork: {',
        `      id: ${sym(d.to.id)}.id`,
        '    }',
        `    allowVirtualNetworkAccess: ${d.flags.allowVirtualNetworkAccess}`,
        `    allowForwardedTraffic: ${d.flags.allowForwardedTraffic}`,
        `    allowGatewayTransit: ${d.flags.allowGatewayTransit}`,
        `    useRemoteGateways: ${d.flags.useRemoteGateways}`,
        '  }', '}', '',
      );
    }
  }

  // Managed disks: full resource (type + size are in the design).
  for (const r of sorted.filter((x) => x.kind === 'managedDisk')) {
    const sku = r.diskType ? DISK_SKU[r.diskType] : undefined;
    lines.push(
      `resource ${sym(r.id)} 'Microsoft.Compute/disks@2022-03-02' = {`,
      `  name: ${bicepString(r.name)}`,
      '  location: location',
    );
    if (sku) lines.push('  sku: {', `    name: ${bicepString(sku)}`, '  }');
    else lines.push(`  // TODO: disk type ${r.diskType ? `'${commentText(r.diskType)}' is not a mapped plain type` : 'MISSING in the design'} — set sku.name (Premium_LRS | StandardSSD_LRS | Standard_LRS)`);
    lines.push('  properties: {', '    creationData: {',
      "      createOption: 'Empty'", '    }');
    if (typeof r.sizeGb === 'number') lines.push(`    diskSizeGB: ${Math.trunc(r.sizeGb)}`);
    else lines.push('    // TODO: diskSizeGB MISSING in the design (required for Empty)');
    lines.push('  }', '}', '');
  }

  // VM (NIC) resources: the design models the NIC + private IP only, so a
  // NIC is emitted and the VM itself is an honest TODO (size, image and
  // admin credentials are MISSING — never invented).
  for (const r of sorted.filter((x) => x.kind === 'vm')) {
    const subnet = r.parentId ? byId.get(r.parentId) : undefined;
    const vnet = subnet?.parentId ? byId.get(subnet.parentId) : undefined;
    lines.push(
      `// '${commentText(r.name)}': design carries the NIC only. TODO: add a`,
      '// Microsoft.Compute/virtualMachines resource (size, image, admin',
      `// credentials MISSING in the design) referencing ${sym(r.id)}.id.`,
    );
    // Data disks: the VM resource itself is a TODO above, so the exact
    // storageProfile.dataDisks entries ride as a TODO snippet with the
    // real disk reference, LUN and host caching from the design.
    for (const d of r.dataDisks ?? []) {
      const disk = byId.get(d.diskId);
      if (disk?.kind === 'managedDisk') {
        lines.push(
          `// TODO: in that VM's storageProfile.dataDisks add: { lun: ${Math.trunc(d.lun)}, createOption: 'Attach', caching: ${bicepString(d.hostCaching)}, managedDisk: { id: ${sym(d.diskId)}.id } } // '${commentText(disk.name)}'`,
        );
      } else {
        lines.push(
          `// TODO: data disk '${commentText(d.diskId)}' (LUN ${Math.trunc(d.lun)}) is not in the design — attachment omitted`,
        );
      }
    }
    lines.push(
      `resource ${sym(r.id)} 'Microsoft.Network/networkInterfaces@2022-07-01' = {`,
      `  name: ${bicepString(`${r.name}-nic`)}`,
      '  location: location',
      '  properties: {',
    );
    if (r.nsgId && byId.get(r.nsgId)?.kind === 'nsg') {
      lines.push('    networkSecurityGroup: {', `      id: ${sym(r.nsgId)}.id`, '    }');
    } else if (r.nsgId) {
      lines.push(`    // TODO: associated NSG '${commentText(r.nsgId)}' is not in the design — association omitted`);
    }
    lines.push(
      '    ipConfigurations: [',
      '      {',
      `        name: ${bicepString(`${r.name}-ipconfig`)}`,
      '        properties: {',
    );
    if (r.privateIp) {
      lines.push(
        "          privateIPAllocationMethod: 'Static'",
        `          privateIPAddress: ${bicepString(r.privateIp)}`,
      );
    } else {
      lines.push(
        '          // No private IP in the design: Dynamic allocation chosen',
        '          // explicitly here — set Static + privateIPAddress to pin one.',
        "          privateIPAllocationMethod: 'Dynamic'",
      );
    }
    if (subnet?.kind === 'subnet' && vnet?.kind === 'vnet') {
      const index = subnetsOf(vnet.id).findIndex((sn) => sn.id === subnet.id);
      lines.push(
        '          subnet: {',
        `            id: ${sym(vnet.id)}.properties.subnets[${index}].id`,
        '          }',
      );
    } else {
      lines.push('          // TODO: parent subnet/VNet MISSING in the design — subnet reference omitted');
    }
    lines.push('        }', '      }', '    ]', '  }', '}', '');
  }

  // NVA: NIC with IP forwarding from the design; the appliance VM
  // itself is a TODO (image/size/admin MISSING, like the VM kind).
  for (const r of sorted.filter((x) => x.kind === 'nva')) {
    const subnet = r.parentId ? byId.get(r.parentId) : undefined;
    const vnet = subnet?.parentId ? byId.get(subnet.parentId) : undefined;
    lines.push(
      `// '${commentText(r.name)}' (NVA): design carries the NIC only. TODO: add a`,
      '// Microsoft.Compute/virtualMachines resource (appliance image, size,',
      `// admin credentials MISSING in the design) referencing ${sym(r.id)}.id,`,
      '// and enable forwarding inside the appliance OS as well.',
      `resource ${sym(r.id)} 'Microsoft.Network/networkInterfaces@2022-07-01' = {`,
      `  name: ${bicepString(`${r.name}-nic`)}`,
      '  location: location',
      '  properties: {',
      `    enableIPForwarding: ${r.forwardingEnabled ?? true}`,
      '    ipConfigurations: [',
      '      {',
      `        name: ${bicepString(`${r.name}-ipconfig`)}`,
      '        properties: {',
    );
    if (r.privateIp) {
      lines.push(
        "          privateIPAllocationMethod: 'Static'",
        `          privateIPAddress: ${bicepString(r.privateIp)}`,
      );
    } else {
      lines.push(
        '          // TODO: appliance private IP MISSING in the design',
        "          privateIPAllocationMethod: 'Dynamic'",
      );
    }
    if (subnet?.kind === 'subnet' && vnet?.kind === 'vnet') {
      const index = subnetsOf(vnet.id).findIndex((sn) => sn.id === subnet.id);
      lines.push(
        '          subnet: {',
        `            id: ${sym(vnet.id)}.properties.subnets[${index}].id`,
        '          }',
      );
    } else {
      lines.push('          // TODO: parent subnet/VNet MISSING in the design — subnet reference omitted');
    }
    lines.push('        }', '      }', '    ]', '  }', '}', '');
  }

  // Local network gateways: the on-premises device + its prefixes.
  for (const r of sorted.filter((x) => x.kind === 'localNetworkGateway')) {
    lines.push(
      `resource ${sym(r.id)} 'Microsoft.Network/localNetworkGateways@2023-11-01' = {`,
      `  name: ${bicepString(r.name)}`,
      '  location: location',
      '  properties: {',
    );
    if (r.gatewayIp) {
      lines.push(`    gatewayIpAddress: ${bicepString(r.gatewayIp)}`);
    } else {
      lines.push('    // TODO: gatewayIpAddress MISSING in the design (on-premises device public IP)');
    }
    const prefixes = r.addressPrefixes ?? [];
    if (prefixes.length) {
      lines.push('    localNetworkAddressSpace: {',
        `      addressPrefixes: [${prefixes.map(bicepString).join(', ')}]`,
        '    }');
    } else {
      lines.push('    // TODO: localNetworkAddressSpace MISSING — no on-premises prefixes in the design');
    }
    lines.push('  }', '}', '');
  }

  // VPN gateways: SKU from the design, GatewaySubnet reference when
  // the design has one; the gateway public IP is not in the design.
  for (const r of sorted.filter((x) => x.kind === 'vpnGateway')) {
    const vnet = r.parentId ? byId.get(r.parentId) : undefined;
    const gatewaySubnet = vnet?.kind === 'vnet'
      ? subnetsOf(vnet.id).find((sn) => sn.name === 'GatewaySubnet')
      : undefined;
    lines.push(
      `resource ${sym(r.id)} 'Microsoft.Network/virtualNetworkGateways@2023-11-01' = {`,
      `  name: ${bicepString(r.name)}`,
      '  location: location',
    );
    lines.push('  properties: {');
    if (r.sku) {
      lines.push('    sku: {', `      name: ${bicepString(r.sku)}`,
        `      tier: ${bicepString(r.sku)}`, '    }');
    } else {
      lines.push('    // TODO: sku MISSING in the design (e.g. VpnGw1AZ)');
    }
    lines.push(
      "    gatewayType: 'Vpn'",
      "    vpnType: 'RouteBased'",
      '    ipConfigurations: [',
      '      {',
      `        name: ${bicepString(`${r.name}-ipconfig`)}`,
      '        properties: {',
      "          privateIPAllocationMethod: 'Dynamic'",
      '          // TODO: publicIPAddress MISSING in the design — add a',
      '          // Microsoft.Network/publicIPAddresses resource (Standard,',
      '          // Static) and reference it here before deploying.',
    );
    if (gatewaySubnet && vnet) {
      const index = subnetsOf(vnet.id).findIndex(
        (sn) => sn.id === gatewaySubnet.id);
      lines.push(
        '          subnet: {',
        `            id: ${sym(vnet.id)}.properties.subnets[${index}].id`,
        '          }',
      );
    } else {
      lines.push(
        '          // TODO: no subnet named GatewaySubnet in the design —',
        '          // add one (/27 or larger recommended) and reference it here.',
      );
    }
    lines.push('        }', '      }', '    ]', '  }', '}', '');
  }

  // VPN connections: IPsec between the two gateways; the shared key
  // is a secure deploy-time parameter, never stored in the design.
  for (const r of sorted.filter((x) => x.kind === 'vpnConnection')) {
    const gw = r.vpnGatewayId ? byId.get(r.vpnGatewayId) : undefined;
    const lng = r.localNetworkGatewayId
      ? byId.get(r.localNetworkGatewayId) : undefined;
    if (gw?.kind !== 'vpnGateway' || lng?.kind !== 'localNetworkGateway') {
      unmapped.push(`VPN connection '${commentText(r.name)}' (${commentText(r.id)}): VPN gateway / local network gateway MISSING in the design — not emitted`);
      continue;
    }
    lines.push(
      `// Modelled tunnel state in the design: ${commentText(r.tunnelState ?? 'connected')} (runtime state, not an ARM property).`,
      `resource ${sym(r.id)} 'Microsoft.Network/connections@2023-11-01' = {`,
      `  name: ${bicepString(r.name)}`,
      '  location: location',
      '  properties: {',
      "    connectionType: 'IPsec'",
      `    enableBgp: ${r.bgp ?? false}`,
      '    virtualNetworkGateway1: {',
      `      id: ${sym(gw.id)}.id`,
      '    }',
      '    localNetworkGateway2: {',
      `      id: ${sym(lng.id)}.id`,
      '    }',
      '    sharedKey: vpnSharedKey',
      '  }', '}', '',
    );
  }

  // Everything else present in the design but not mapped above.
  const mapped = new Set([
    'nsg', 'route-table', 'routeTable', 'vnet', 'subnet',
    'peering', 'vnetPeering', 'vm', 'managedDisk', 'nva',
    'localNetworkGateway', 'vpnGateway', 'vpnConnection',
  ]);
  for (const r of sorted.filter((x) => !mapped.has(x.kind))) {
    unmapped.push(
      `${commentText(r.kind)} '${commentText(r.name)}' (${commentText(r.id)}): not mapped to Bicep by this exporter — add it manually (its properties are not in the design state)`,
    );
  }
  if (unmapped.length) {
    lines.push('// --- Not emitted (honest gaps, nothing invented) ---');
    for (const note of unmapped) lines.push(`// - ${note}`);
    lines.push('');
  }
  return lines.join('\n');
}

/** Download filename: `<project-slug>.bicep`. */
export function bicepFilename(projectName: string): string {
  const slug = projectName.trim().toLowerCase()
    .replace(/[^\w]+/g, '-').replace(/^-+|-+$/g, '') || 'azure-playground-design';
  return `${slug}.bicep`;
}
