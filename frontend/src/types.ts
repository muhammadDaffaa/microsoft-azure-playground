// Shared types. Networking rules live in the backend simcore only; the
// frontend sends topology and renders server-computed events.
export type ResourceKind = 'vnet' | 'subnet' | 'vm' | 'managedDisk' | 'nsg' | 'routeTable' | 'peering';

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
  routes?: RouteEntry[]; // routeTable user-defined routes
  propagateGatewayRoutes?: boolean; // routeTable (default true)
  localVnetId?: string; // peering: local (from) VNet id
  remoteVnetId?: string; // peering: remote (to) VNet id
  allowVirtualNetworkAccess?: boolean; // peering, both directions
  allowForwardedTraffic?: boolean; // peering, both directions
  allowGatewayTransit?: boolean; // peering, local half
  useRemoteGateways?: boolean; // peering, remote half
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
}
