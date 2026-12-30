import type { DataDiskAttachment, LabResource, NsgRule, PeeringFlags, ResourceKind, RouteEntry } from './types';
import { defaultMeta, metaFromDocument, type ProjectMeta } from './parity';

// Default lab: Basic VNet connectivity. One VNet, two subnets, one VM (NIC)
// each, one NSG (no custom rules yet) associated to subnet B (sn-app) —
// mirrors tests/test_simcore.py topo() + with_nsg() so the same server
// behaviour is exercised end-to-end. Ping is delivered until a deny rule
// is added to nsg-app.
export const defaultLab: LabResource[] = [
  { id: 'vnet-a', kind: 'vnet', name: 'vnet-a', addressSpace: '10.0.0.0/16', x: 40, y: 40, resourceGroupId: 'rg-app-prod' },
  { id: 'sn-web', kind: 'subnet', name: 'sn-web', parentId: 'vnet-a', prefix: '10.0.1.0/24', x: 30, y: 60 , resourceGroupId: 'rg-app-prod' },
  { id: 'sn-app', kind: 'subnet', name: 'sn-app', parentId: 'vnet-a', prefix: '10.0.2.0/24', nsgId: 'nsg-app', x: 330, y: 60 , resourceGroupId: 'rg-app-prod' },
  { id: 'nic-a', kind: 'vm', name: 'vm-web', parentId: 'sn-web', privateIp: '10.0.1.4', x: 40, y: 70 , resourceGroupId: 'rg-app-prod' },
  { id: 'nic-b', kind: 'vm', name: 'vm-app', parentId: 'sn-app', privateIp: '10.0.2.4', x: 40, y: 60 , resourceGroupId: 'rg-app-prod' },
  { id: 'nsg-app', kind: 'nsg', name: 'nsg-app', parentId: 'sn-app', rules: [], x: 40, y: 140 , resourceGroupId: 'rg-app-prod' },
];

const TYPE: Record<ResourceKind, string> = {
  vnet: 'azure.virtualNetwork',
  subnet: 'azure.subnet',
  vm: 'azure.networkInterface',
  managedDisk: 'azure.managedDisk',
  nsg: 'azure.networkSecurityGroup',
  routeTable: 'azure.routeTable',
  // Peering + VPN connection are simcore connections, not resources.
  peering: 'azure.virtualNetworkPeering',
  vpnGateway: 'azure.vpnGateway',
  localNetworkGateway: 'azure.localNetworkGateway',
  vpnConnection: 'azure.vpnConnection',
  nva: 'azure.virtualAppliance',
};
const KIND: Record<string, ResourceKind> = {
  'azure.virtualNetwork': 'vnet',
  'azure.subnet': 'subnet',
  'azure.networkInterface': 'vm',
  'azure.managedDisk': 'managedDisk',
  'azure.networkSecurityGroup': 'nsg',
  'azure.routeTable': 'routeTable',
  'azure.vpnGateway': 'vpnGateway',
  'azure.localNetworkGateway': 'localNetworkGateway',
  'azure.virtualAppliance': 'nva',
};

/** Default directional peering flags (Azure defaults). */
export const defaultPeeringFlags = (): PeeringFlags => ({
  allowVirtualNetworkAccess: true,
  allowForwardedTraffic: false,
  allowGatewayTransit: false,
  useRemoteGateways: false,
});

/** Resolve a peering node's two directional halves, migrating legacy
 *  flat flags (access/forwarded applied to both halves, gateway
 *  transit was the local half, use-remote-gateways the remote half). */
export function peeringFlags(r: LabResource): {
  local: PeeringFlags; remote: PeeringFlags;
} {
  const local = { ...defaultPeeringFlags(), ...(r.peeringLocal ?? {}) };
  const remote = { ...defaultPeeringFlags(), ...(r.peeringRemote ?? {}) };
  if (!r.peeringLocal && !r.peeringRemote) {
    if (r.allowVirtualNetworkAccess !== undefined) {
      local.allowVirtualNetworkAccess = r.allowVirtualNetworkAccess;
      remote.allowVirtualNetworkAccess = r.allowVirtualNetworkAccess;
    }
    if (r.allowForwardedTraffic !== undefined) {
      local.allowForwardedTraffic = r.allowForwardedTraffic;
      remote.allowForwardedTraffic = r.allowForwardedTraffic;
    }
    if (r.allowGatewayTransit !== undefined) {
      local.allowGatewayTransit = r.allowGatewayTransit;
    }
    if (r.useRemoteGateways !== undefined) {
      remote.useRemoteGateways = r.useRemoteGateways;
    }
  }
  return { local, remote };
}

function peeringHalfConfig(flags: PeeringFlags) {
  return {
    allow_virtual_network_access: flags.allowVirtualNetworkAccess,
    allow_forwarded_traffic: flags.allowForwardedTraffic,
    allow_gateway_transit: flags.allowGatewayTransit,
    use_remote_gateways: flags.useRemoteGateways,
  };
}

/** Convert workspace resources to the simcore topology contract.
 *  NSG association travels as subnet/NIC config `nsg_id`; the NSG itself is
 *  a top-level resource carrying `config.rules` (no parent_id). Peering
 *  and VPN-connection canvas nodes become simcore connections with
 *  directional config; a subnet's name is semantic (GatewaySubnet). */
export function toSimcoreTopology(resources: LabResource[]) {
  const configFor = (r: LabResource): Record<string, unknown> => {
    switch (r.kind) {
      case 'vnet': return { address_spaces: [r.addressSpace ?? ''] };
      case 'subnet': return {
        prefix: r.prefix ?? '',
        ...(r.nsgId ? { nsg_id: r.nsgId } : {}),
        ...(r.routeTableId ? { route_table_id: r.routeTableId } : {}),
        ...(r.serviceEndpoints?.length
          ? { service_endpoints: r.serviceEndpoints } : {}),
      };
      case 'managedDisk': return {
        ...(r.diskType ? { disk_type: r.diskType } : {}),
        ...(r.sizeGb != null ? { size_gb: r.sizeGb } : {}),
      };
      case 'nsg': return { rules: (r.rules ?? []).map((rule) => ({ ...rule })) };
      case 'routeTable': return {
        routes: (r.routes ?? []).map((route) => ({ ...route })),
        ...(r.propagateGatewayRoutes === false
          ? { propagate_gateway_routes: false } : {}),
      };
      case 'vpnGateway': return { ...(r.sku ? { sku: r.sku } : {}) };
      case 'localNetworkGateway': return {
        ...(r.gatewayIp ? { gateway_ip: r.gatewayIp } : {}),
        address_prefixes: [...(r.addressPrefixes ?? [])],
        ...(r.testHostIp ? { test_host_ip: r.testHostIp } : {}),
      };
      case 'nva': return {
        private_ip: r.privateIp ?? '',
        forwarding: r.forwardingEnabled ?? true,
        ...(r.nsgId ? { nsg_id: r.nsgId } : {}),
      };
      default: return { // vm (NIC)
        private_ip: r.privateIp ?? '',
        ...(r.nsgId ? { nsg_id: r.nsgId } : {}),
        ...(r.os ? { os: r.os } : {}),
        ...(r.size ? { size: r.size } : {}),
        ...(r.powerState ? { power_state: r.powerState } : {}),
        ...(r.osDiskType ? { os_disk_type: r.osDiskType } : {}),
        ...(r.osDiskSizeGb != null ? { os_disk_size_gb: r.osDiskSizeGb } : {}),
        ...(r.privateIpAllocation
          ? { private_ip_allocation: r.privateIpAllocation } : {}),
        ...(r.dataDisks?.length
          ? { data_disks: r.dataDisks.map((d) => ({
              disk_id: d.diskId, lun: d.lun, host_caching: d.hostCaching })) }
          : {}),
      };
    }
  };
  return {
    resources: resources
      .filter((r) => r.kind !== 'peering' && r.kind !== 'vpnConnection')
      .map((r) => ({
        id: r.id,
        type: TYPE[r.kind],
        // Subnet name is semantic: Azure requires exactly
        // "GatewaySubnet" for a VPN gateway (simcore warns otherwise).
        ...(r.kind === 'subnet' ? { name: r.name } : {}),
        ...(r.parentId && (r.kind === 'subnet' || r.kind === 'vm'
          || r.kind === 'vpnGateway' || r.kind === 'nva')
          ? { parent_id: r.parentId } : {}),
        config: configFor(r),
      })),
    connections: [
      ...resources
        .filter((r) => r.kind === 'peering' && r.localVnetId && r.remoteVnetId)
        .map((r) => {
          const flags = peeringFlags(r);
          return {
            id: r.id,
            type: 'azure.virtualNetworkPeering',
            from: r.localVnetId as string,
            to: r.remoteVnetId as string,
            config: {
              from: peeringHalfConfig(flags.local),
              to: peeringHalfConfig(flags.remote),
            },
          };
        }),
      ...resources
        .filter((r) => r.kind === 'vpnConnection'
          && r.vpnGatewayId && r.localNetworkGatewayId)
        .map((r) => ({
          id: r.id,
          type: 'azure.vpnConnection',
          from: r.vpnGatewayId as string,
          to: r.localNetworkGatewayId as string,
          config: {
            state: r.tunnelState ?? 'connected',
            ...(r.bgp ? { bgp: true } : {}),
          },
        })),
    ] as unknown[],
  };
}

/** Stable fingerprint of the semantic topology (layout/name excluded).
 *  A simulation result is STALE when the current fingerprint differs from
 *  the one captured at run time. */
export function topologyFingerprint(resources: LabResource[]): string {
  return JSON.stringify(toSimcoreTopology(resources));
}
export function isResultStale(
  resources: LabResource[],
  runFingerprint: string | null,
): boolean {
  return runFingerprint !== null && topologyFingerprint(resources) !== runFingerprint;
}

export function nextId(kind: ResourceKind, resources: LabResource[]): string {
  let n = resources.filter((r) => r.kind === kind).length + 1;
  const ids = new Set(resources.map((r) => r.id));
  while (ids.has(`${kind}-${n}`)) n += 1;
  return `${kind}-${n}`;
}

/** Default custom rule for the "add inbound deny" action (fully editable). */
export function defaultDenyRule(existing: NsgRule[]): NsgRule {
  const used = new Set(
    existing.filter((r) => r.direction === 'inbound').map((r) => r.priority),
  );
  let priority = 100;
  while (used.has(priority)) priority += 10;
  return {
    name: 'DenyAllInbound',
    priority,
    direction: 'inbound',
    access: 'Deny',
    protocol: '*',
    source: '*',
    destination: '*',
    source_port: '*',
    destination_port: '*',
  };
}

/** Project document contract (schema v4): simcore topology + frontend
 *  layout + governance assignments. RG binding rides on topology
 *  resources/connections as `resource_group_id` in the DOCUMENT only —
 *  toSimcoreTopology never emits it, so simulation + fingerprint are
 *  scope-blind. Relationships are omitted: backend derives them. */
export function toProjectDocument(
  name: string, resources: LabResource[], meta: ProjectMeta = defaultMeta,
) {
  // Backend B2 contract: layout is {resource_id: {x, y}} (extra keys kept).
  // Display name + NSG canvas nesting ride in the layout entry; semantics
  // (incl. NSG rules/association) live in topology only.
  const topo = toSimcoreTopology(resources);
  const rgOf = (id: string) => {
    const r = resources.find((x) => x.id === id);
    // Explicit binding preserved verbatim (a missing RG stays a visible
    // validation issue); unbound resources save under the setup RG.
    return r?.resourceGroupId ?? meta.setup.resource_group_id;
  };
  return {
    name,
    schema_version: 4 as const,
    topology: {
      resources: topo.resources.map((r) => ({
        ...r, resource_group_id: rgOf(r.id),
      })),
      connections: (topo.connections as Record<string, unknown>[]).map(
        (c) => ({ ...c, resource_group_id: rgOf(String(c.id)) })),
    },
    governance: {
      rbac_assignments: meta.governance?.rbac_assignments ?? [],
      policy_assignments: meta.governance?.policy_assignments ?? [],
    },
    layout: Object.fromEntries(
      resources.map((r) => [
        r.id,
        {
          x: r.x, y: r.y, name: r.name,
          ...((r.kind === 'nsg' || r.kind === 'routeTable') && r.parentId
            ? { parentId: r.parentId } : {}),
        },
      ]),
    ) as Record<string, { x: number; y: number; name: string; parentId?: string }>,
    // M2.6 parity: hierarchy setup + regions ride along; backend
    // clean_hierarchy/clean_setup validate them on save.
    hierarchy: meta.hierarchy,
    setup: meta.setup,
    region_a: meta.regionA,
    region_b: meta.regionB,
    controls: { waf: meta.setup.awaf_mode === 'Prevention' },
  };
}

const KINDS: ResourceKind[] = ['vnet', 'subnet', 'vm', 'managedDisk', 'nsg',
  'routeTable', 'peering', 'vpnGateway', 'localNetworkGateway',
  'vpnConnection', 'nva'];

function cleanPeeringFlags(raw: unknown): PeeringFlags | undefined {
  if (!raw || typeof raw !== 'object') return undefined;
  const f = raw as Record<string, unknown>;
  const out = defaultPeeringFlags();
  let seen = false;
  for (const key of Object.keys(out) as (keyof PeeringFlags)[]) {
    if (typeof f[key] === 'boolean') { out[key] = f[key] as boolean; seen = true; }
  }
  return seen ? out : undefined;
}
function cleanDataDisks(raw: unknown[]): DataDiskAttachment[] {
  return raw.flatMap((entry) => {
    if (!entry || typeof entry !== 'object') return [];
    const d = entry as Record<string, unknown>;
    if (typeof d.diskId !== 'string') return [];
    return [{
      diskId: d.diskId,
      lun: typeof d.lun === 'number' ? d.lun : 0,
      hostCaching: typeof d.hostCaching === 'string' ? d.hostCaching : 'None',
    }];
  });
}

function cleanResource(raw: unknown): LabResource | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.id !== 'string' || !KINDS.includes(r.kind as ResourceKind)) return null;
  return {
    id: r.id,
    kind: r.kind as ResourceKind,
    name: typeof r.name === 'string' && r.name ? r.name : r.id,
    ...(typeof r.parentId === 'string' ? { parentId: r.parentId } : {}),
    ...(typeof r.resourceGroupId === 'string' ? { resourceGroupId: r.resourceGroupId } : {}),
    ...(typeof r.resource_group_id === 'string' ? { resourceGroupId: r.resource_group_id } : {}),
    ...(typeof r.addressSpace === 'string' ? { addressSpace: r.addressSpace } : {}),
    ...(typeof r.prefix === 'string' ? { prefix: r.prefix } : {}),
    ...(typeof r.privateIp === 'string' ? { privateIp: r.privateIp } : {}),
    ...(typeof r.os === 'string' ? { os: r.os } : {}),
    ...(typeof r.size === 'string' ? { size: r.size } : {}),
    ...(typeof r.powerState === 'string' ? { powerState: r.powerState } : {}),
    ...(typeof r.osDiskType === 'string' ? { osDiskType: r.osDiskType } : {}),
    ...(typeof r.osDiskSizeGb === 'number' ? { osDiskSizeGb: r.osDiskSizeGb } : {}),
    ...(typeof r.privateIpAllocation === 'string'
      ? { privateIpAllocation: r.privateIpAllocation } : {}),
    ...(Array.isArray(r.dataDisks)
      ? { dataDisks: cleanDataDisks(r.dataDisks) } : {}),
    ...(typeof r.diskType === 'string' ? { diskType: r.diskType } : {}),
    ...(typeof r.sizeGb === 'number' ? { sizeGb: r.sizeGb } : {}),
    ...(typeof r.nsgId === 'string' ? { nsgId: r.nsgId } : {}),
    ...(Array.isArray(r.rules) ? { rules: r.rules as NsgRule[] } : {}),
    ...(typeof r.routeTableId === 'string' ? { routeTableId: r.routeTableId } : {}),
    ...(Array.isArray(r.routes) ? { routes: r.routes as RouteEntry[] } : {}),
    ...(typeof r.propagateGatewayRoutes === 'boolean'
      ? { propagateGatewayRoutes: r.propagateGatewayRoutes } : {}),
    ...(typeof r.localVnetId === 'string' ? { localVnetId: r.localVnetId } : {}),
    ...(typeof r.remoteVnetId === 'string' ? { remoteVnetId: r.remoteVnetId } : {}),
    // Directional peering halves; legacy flat flags migrate into them
    // here so a loaded design never carries the old shape again.
    ...(() => {
      const local = cleanPeeringFlags(r.peeringLocal);
      const remote = cleanPeeringFlags(r.peeringRemote);
      if (local || remote) {
        return { ...(local ? { peeringLocal: local } : {}),
                 ...(remote ? { peeringRemote: remote } : {}) };
      }
      const legacy = {
        allowVirtualNetworkAccess: r.allowVirtualNetworkAccess,
        allowForwardedTraffic: r.allowForwardedTraffic,
        allowGatewayTransit: r.allowGatewayTransit,
        useRemoteGateways: r.useRemoteGateways,
      };
      if (!Object.values(legacy).some((v) => typeof v === 'boolean')) return {};
      const flags = peeringFlags(legacy as LabResource);
      return { peeringLocal: flags.local, peeringRemote: flags.remote };
    })(),
    ...(typeof r.sku === 'string' ? { sku: r.sku } : {}),
    ...(typeof r.gatewayIp === 'string' ? { gatewayIp: r.gatewayIp } : {}),
    ...(Array.isArray(r.addressPrefixes)
      ? { addressPrefixes: r.addressPrefixes.filter(
          (x): x is string => typeof x === 'string') } : {}),
    ...(typeof r.testHostIp === 'string' ? { testHostIp: r.testHostIp } : {}),
    ...(typeof r.vpnGatewayId === 'string'
      ? { vpnGatewayId: r.vpnGatewayId } : {}),
    ...(typeof r.localNetworkGatewayId === 'string'
      ? { localNetworkGatewayId: r.localNetworkGatewayId } : {}),
    ...(typeof r.tunnelState === 'string'
      ? { tunnelState: r.tunnelState } : {}),
    ...(typeof r.bgp === 'boolean' ? { bgp: r.bgp } : {}),
    ...(typeof r.forwardingEnabled === 'boolean'
      ? { forwardingEnabled: r.forwardingEnabled } : {}),
    x: typeof r.x === 'number' ? r.x : 40,
    y: typeof r.y === 'number' ? r.y : 40,
  };
}

/** Rebuild workspace resources from a bare simcore topology (import fallback
 *  when no layout was saved). Names fall back to ids; positions are a grid. */
export function fromSimcoreTopology(topology: unknown): LabResource[] {
  const resources = (topology as { resources?: unknown[] })?.resources ?? [];
  const out: LabResource[] = [];
  const counters: Record<string, number> = {};
  for (const raw of resources) {
    const r = raw as Record<string, unknown>;
    const kind = KIND[String(r.type)];
    if (!kind || typeof r.id !== 'string') continue;
    const cfg = (r.config ?? {}) as Record<string, unknown>;
    const i = (counters[kind] = (counters[kind] ?? 0) + 1) - 1;
    out.push({
      id: r.id,
      kind,
      name: typeof r.name === 'string' && r.name ? r.name : r.id,
      ...(typeof r.parent_id === 'string' ? { parentId: r.parent_id } : {}),
      ...(typeof r.resource_group_id === 'string'
        ? { resourceGroupId: r.resource_group_id } : {}),
      ...(kind === 'vnet'
        ? { addressSpace: String((cfg.address_spaces as string[])?.[0] ?? '') }
        : {}),
      ...(kind === 'subnet' ? { prefix: String(cfg.prefix ?? '') } : {}),
      ...(kind === 'vm' ? { privateIp: String(cfg.private_ip ?? '') } : {}),
      ...(kind === 'vm' && typeof cfg.os === 'string' ? { os: cfg.os } : {}),
      ...(kind === 'vm' && typeof cfg.size === 'string' ? { size: cfg.size } : {}),
      ...(kind === 'vm' && typeof cfg.power_state === 'string'
        ? { powerState: cfg.power_state } : {}),
      ...(kind === 'vm' && typeof cfg.os_disk_type === 'string'
        ? { osDiskType: cfg.os_disk_type } : {}),
      ...(kind === 'vm' && typeof cfg.os_disk_size_gb === 'number'
        ? { osDiskSizeGb: cfg.os_disk_size_gb } : {}),
      ...(kind === 'vm' && typeof cfg.private_ip_allocation === 'string'
        ? { privateIpAllocation: cfg.private_ip_allocation } : {}),
      ...(kind === 'vm' && Array.isArray(cfg.data_disks)
        ? { dataDisks: (cfg.data_disks as Record<string, unknown>[])
            .filter((d) => typeof d?.disk_id === 'string')
            .map((d) => ({
              diskId: d.disk_id as string,
              lun: typeof d.lun === 'number' ? d.lun : 0,
              hostCaching: typeof d.host_caching === 'string'
                ? d.host_caching : 'None',
            })) }
        : {}),
      ...(kind === 'managedDisk' && typeof cfg.disk_type === 'string'
        ? { diskType: cfg.disk_type } : {}),
      ...(kind === 'managedDisk' && typeof cfg.size_gb === 'number'
        ? { sizeGb: cfg.size_gb } : {}),
      ...(typeof cfg.nsg_id === 'string' ? { nsgId: cfg.nsg_id } : {}),
      ...(kind === 'nsg' ? { rules: (cfg.rules as NsgRule[]) ?? [] } : {}),
      ...(kind === 'subnet' && typeof cfg.route_table_id === 'string'
        ? { routeTableId: cfg.route_table_id } : {}),
      ...(kind === 'subnet' && Array.isArray(cfg.service_endpoints)
        ? { serviceEndpoints: cfg.service_endpoints as
            LabResource['serviceEndpoints'] } : {}),
      ...(kind === 'routeTable'
        ? { routes: (cfg.routes as RouteEntry[]) ?? [],
            ...(cfg.propagate_gateway_routes === false
              ? { propagateGatewayRoutes: false } : {}) }
        : {}),
      ...(kind === 'vpnGateway' && typeof cfg.sku === 'string'
        ? { sku: cfg.sku } : {}),
      ...(kind === 'localNetworkGateway'
        ? { ...(typeof cfg.gateway_ip === 'string'
              ? { gatewayIp: cfg.gateway_ip } : {}),
            addressPrefixes: Array.isArray(cfg.address_prefixes)
              ? (cfg.address_prefixes as string[]) : [],
            ...(typeof cfg.test_host_ip === 'string'
              ? { testHostIp: cfg.test_host_ip } : {}) }
        : {}),
      ...(kind === 'nva'
        ? { privateIp: String(cfg.private_ip ?? ''),
            forwardingEnabled: cfg.forwarding !== false }
        : {}),
      x: 40 + (i % 3) * 300,
      y: 40 + Math.floor(i / 3) * 240,
    });
  }
  // Nest each NSG visually inside the subnet that references it.
  for (const r of out) {
    if (r.kind === 'nsg' && !r.parentId) {
      const owner = out.find((s) => s.kind === 'subnet' && s.nsgId === r.id);
      if (owner) { r.parentId = owner.id; r.x = 40; r.y = 140; }
    }
    if (r.kind === 'routeTable' && !r.parentId) {
      const owner = out.find((s) => s.kind === 'subnet' && s.routeTableId === r.id);
      if (owner) { r.parentId = owner.id; r.x = 150; r.y = 140; }
    }
  }
  // Peering + VPN connections become canvas nodes. Peering flags are
  // read per directional half; legacy flat keys migrate (access/
  // forwarded both halves, transit local, use-remote remote).
  const connections = (topology as { connections?: unknown[] })?.connections ?? [];
  let pi = 0;
  const halfFrom = (cfg: Record<string, unknown>,
                    half: Record<string, unknown>,
                    legacy: Partial<PeeringFlags>): PeeringFlags => ({
    allowVirtualNetworkAccess:
      (half.allow_virtual_network_access as boolean)
      ?? (cfg.allow_virtual_network_access as boolean)
      ?? legacy.allowVirtualNetworkAccess ?? true,
    allowForwardedTraffic:
      (half.allow_forwarded_traffic as boolean)
      ?? (cfg.allow_forwarded_traffic as boolean)
      ?? legacy.allowForwardedTraffic ?? false,
    allowGatewayTransit:
      (half.allow_gateway_transit as boolean)
      ?? legacy.allowGatewayTransit ?? false,
    useRemoteGateways:
      (half.use_remote_gateways as boolean)
      ?? legacy.useRemoteGateways ?? false,
  });
  for (const raw of connections) {
    const c = raw as Record<string, unknown>;
    if (typeof c.id !== 'string') continue;
    const cfg = (c.config ?? {}) as Record<string, unknown>;
    if (c.type === 'azure.virtualNetworkPeering') {
      out.push({
        id: c.id, kind: 'peering', name: c.id,
        ...(typeof c.resource_group_id === 'string'
          ? { resourceGroupId: c.resource_group_id } : {}),
        ...(typeof c.from === 'string' ? { localVnetId: c.from } : {}),
        ...(typeof c.to === 'string' ? { remoteVnetId: c.to } : {}),
        peeringLocal: halfFrom(cfg, (cfg.from ?? {}) as Record<string, unknown>,
          { allowGatewayTransit: cfg.allow_gateway_transit as boolean }),
        peeringRemote: halfFrom(cfg, (cfg.to ?? {}) as Record<string, unknown>,
          { useRemoteGateways: cfg.use_remote_gateways as boolean }),
        x: 700, y: 40 + pi * 120,
      });
      pi += 1;
    } else if (c.type === 'azure.vpnConnection') {
      out.push({
        id: c.id, kind: 'vpnConnection', name: c.id,
        ...(typeof c.resource_group_id === 'string'
          ? { resourceGroupId: c.resource_group_id } : {}),
        ...(typeof c.from === 'string' ? { vpnGatewayId: c.from } : {}),
        ...(typeof c.to === 'string'
          ? { localNetworkGatewayId: c.to } : {}),
        tunnelState: typeof cfg.state === 'string' ? cfg.state : 'connected',
        ...(cfg.bgp ? { bgp: true } : {}),
        x: 700, y: 40 + pi * 120,
      });
      pi += 1;
    }
  }
  return out;
}

/** Parse an imported/exported project JSON document.
 *  Accepts schema-v3 {name, topology, layout}, {layout:{resources}},
 *  {resources:[...]}, or a bare simcore topology. Throws on anything else. */
export function parseProjectDocument(
  text: string,
): { name: string; resources: LabResource[]; meta: ProjectMeta } {
  const doc = JSON.parse(text) as Record<string, unknown>;
  const name = typeof doc.name === 'string' && doc.name ? doc.name : 'Imported lab';
  const layout = doc.layout as
    | { resources?: unknown[] }
    | Record<string, { x?: number; y?: number; name?: string; parentId?: string }>
    | undefined;
  const rawList = (layout as { resources?: unknown[] })?.resources
    ?? (doc.resources as unknown[] | undefined);
  if (Array.isArray(rawList) && rawList.length && (rawList[0] as Record<string, unknown>)?.kind) {
    const resources = rawList.map(cleanResource).filter((r): r is LabResource => !!r);
    if (resources.length) return { name, resources, meta: metaFromDocument(doc) };
  }
  if (doc.topology) {
    const resources = fromSimcoreTopology(doc.topology);
    // Apply B2 layout map {resource_id: {x, y, name?, parentId?}}.
    if (layout && !Array.isArray((layout as { resources?: unknown[] }).resources)) {
      const map = layout as Record<string, { x?: number; y?: number; name?: string; parentId?: string }>;
      for (const r of resources) {
        const pos = map[r.id];
        if (!pos) continue;
        if (typeof pos.x === 'number') r.x = pos.x;
        if (typeof pos.y === 'number') r.y = pos.y;
        if (pos.name) r.name = pos.name;
        if (pos.parentId) r.parentId = pos.parentId;
      }
    }
    if (resources.length) return { name, resources, meta: metaFromDocument(doc) };
  }
  if (Array.isArray(doc.resources)) {
    const resources = fromSimcoreTopology(doc);
    if (resources.length) return { name, resources, meta: metaFromDocument(doc) };
  }
  throw new Error('Unrecognised project file: expected schema_version 3/4 document with topology/layout.');
}
