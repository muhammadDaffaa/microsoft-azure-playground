// Shared types. Networking rules live in the backend simcore only; the
// frontend sends topology and renders server-computed events.
export type ResourceKind = 'vnet' | 'subnet' | 'vm' | 'nsg';

/** One custom NSG security rule, in the simcore config shape. */
export interface NsgRule {
  name: string;
  priority: number;
  direction: 'inbound' | 'outbound';
  access: 'Allow' | 'Deny';
  protocol: string; // tcp | udp | icmp | *
  source: string; // IP, CIDR, *, or service tag
  destination: string;
  source_port: string;
  destination_port: string;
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
  privateIpAllocation?: string; // Static | Dynamic
  nsgId?: string; // subnet (or vm NIC) -> associated NSG resource id
  rules?: NsgRule[]; // nsg custom rules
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
