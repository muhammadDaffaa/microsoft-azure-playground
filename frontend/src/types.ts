// Shared types. Networking rules live in the backend simcore only; the
// frontend sends topology and renders server-computed events.
export type ResourceKind = 'vnet' | 'subnet' | 'vm' | 'managedDisk' | 'nsg' | 'routeTable' | 'peering'
  | 'vpnGateway' | 'localNetworkGateway' | 'vpnConnection' | 'nva';

/** One directional half of a VNet peering (Azure configures each
 *  direction separately: local->remote and remote->local). */
export interface PeeringFlags {
  allowVirtualNetworkAccess: boolean;
  allowForwardedTraffic: boolean;
  allowGatewayTransit: boolean;
  useRemoteGateways: boolean;
}

/** One user-defined route, in the simcore config shape. */
export interface RouteEntry {
  name: string;
  prefix: string; // CIDR (or service tag, modelled server-side)
  next_hop_type: string; // VirtualNetwork|VirtualAppliance|VirtualNetworkGateway|Internet|None
  next_hop_ip?: string; // required for VirtualAppliance
}

/** One custom NSG security rule, in the simcore config shape. */
export interface NsgRule {
  name: string;
  priority: number;
  direction: 'inbound' | 'outbound';
  access: 'Allow' | 'Deny';
  protocol: string; // tcp | udp | icmp | * | Any (= *)
  // Augmented rules: comma-separated lists; a service tag must be the
  // only entry in its field (see nsgRule.ts / simcore nsg.py).
  source: string; // IP/CIDR list, *, or one service tag
  destination: string;
  source_port: string; // port/range list or *
  destination_port: string;
}

/** One data-disk attachment on a VM (simcore config data_disks[] shape).
 *  The disk itself is a separate managedDisk resource; a disk attaches
 *  to at most one VM, LUNs are unique per VM (server-validated). */
export interface DataDiskAttachment {
  diskId: string;
  lun: number;
  hostCaching: string; // None | ReadOnly | ReadWrite
}

/** One subnet VNet service endpoint: "Microsoft.Storage" string form,
 *  or {service, prefixes} where prefixes are MODELLED service prefixes
 *  only (real prefixes are Microsoft-managed, never invented; an
 *  endpoint without modelled prefixes matches nothing in simcore). */
export type ServiceEndpointEntry =
  string | { service: string; prefixes?: string[] };

export interface LabResource {
  id: string;
  kind: ResourceKind;
  name: string;
  /** Containment/canvas parent: subnet -> vnet, vm -> subnet, nsg -> subnet
   *  (canvas nesting only; the semantic NSG association is `nsgId`). */
  parentId?: string;
  addressSpace?: string; // vnet CIDR
  prefix?: string; // subnet CIDR
  privateIp?: string; // vm NIC IP
  // Phase 4 VM/NIC configuration (persisted in topology config).
  os?: string; // Linux | Windows
  size?: string; // VM size, e.g. Standard_D2s_v5
  powerState?: string; // running | stopped (simcore honours stopped)
  osDiskType?: string; // Premium SSD | Standard SSD | Standard HDD
  osDiskSizeGb?: number;
  dataDisks?: DataDiskAttachment[]; // vm: attached managed data disks
  diskType?: string; // managedDisk: Premium SSD | Standard SSD | Standard HDD
  sizeGb?: number; // managedDisk: 1-32767
  privateIpAllocation?: string; // Static | Dynamic
  nsgId?: string; // subnet (or vm NIC) -> associated NSG resource id
  rules?: NsgRule[]; // nsg custom rules
  // Phase 6 advanced networking.
  routeTableId?: string; // subnet -> associated route table resource id
  // subnet: VNet service endpoints (Phase 1; canvas editor in the
  // subnet inspector). Simulated by simcore: route only on this
  // subnet, preferred over BGP, cannot be overridden by a UDR.
  serviceEndpoints?: ServiceEndpointEntry[];
  routes?: RouteEntry[]; // routeTable user-defined routes
  propagateGatewayRoutes?: boolean; // routeTable (default true)
  localVnetId?: string; // peering: local (from) VNet id
  remoteVnetId?: string; // peering: remote (to) VNet id
  peeringLocal?: PeeringFlags; // peering flags on the local VNet's half
  peeringRemote?: PeeringFlags; // peering flags on the remote VNet's half
  // Legacy flat peering flags (pre-directional saves): migrated to the
  // two halves on load (access/forwarded both halves, gateway transit
  // local, use-remote-gateways remote). Never written by new code.
  allowVirtualNetworkAccess?: boolean;
  allowForwardedTraffic?: boolean;
  allowGatewayTransit?: boolean;
  useRemoteGateways?: boolean;
  // Hybrid VPN + NVA (M3).
  sku?: string; // vpnGateway SKU, e.g. VpnGw1AZ
  gatewayIp?: string; // localNetworkGateway: on-premises device public IP
  addressPrefixes?: string[]; // localNetworkGateway: on-premises prefixes
  testHostIp?: string; // localNetworkGateway: modelled on-premises host
  vpnGatewayId?: string; // vpnConnection: Azure-side gateway id
  localNetworkGatewayId?: string; // vpnConnection: on-premises side id
  tunnelState?: string; // vpnConnection: connected | disconnected
  bgp?: boolean; // vpnConnection: BGP route learning
  forwardingEnabled?: boolean; // nva: IP forwarding (privateIp = its IP)
  x: number;
  y: number;
}

export interface SimEvent {
  seq?: number;
  kind: string;
  from_resource?: string | null;
  to_resource?: string | null;
  decision?: string;
  explanation: string;
  packet?: Record<string, unknown> | null;
  evaluated?: Record<string, unknown> | null;
  resulting_state?: string | null;
}

export interface SimResult {
  /** M1.4: persisted simulation-run id, when the backend records the run. */
  run_id?: number;
  outcome: string;
  explanation: string;
  events: SimEvent[];
  engine_version?: string;
  snapshot_hash?: string;
  request?: Record<string, unknown>;
}
/** Back-compat alias (ping and tcp share the result shape). */
export type PingResult = SimResult;

export interface CatalogService {
  id: string;
  name: string;
  category: string;
  depth: string;
  purpose?: string;
  docs_url?: string;
}
