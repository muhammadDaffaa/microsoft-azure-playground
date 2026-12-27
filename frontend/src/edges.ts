import type { LabResource } from './types';

/** Typed relationship edges (Phase 3). Containment (VNet>Subnet>VM) is
 *  shown by nesting, never as a cable. Only real associations get a line;
 *  the connection-test path is an overlay, not a resource relationship. */
export type RelationshipKind = 'association' | 'connectivity' | 'connectivity-overlay';

export interface TypedEdge {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string;
  targetHandle?: string;
  label: string;
  animated?: boolean;
  style?: Record<string, string | number>;
  data: { relationship: RelationshipKind };
}

export const EDGE_LEGEND: { relationship: RelationshipKind; label: string }[] = [
  { relationship: 'association', label: 'Dashed line = NSG / route table / data disk association (a real setting)' },
  { relationship: 'connectivity', label: 'Solid line = VNet peering / VPN tunnel (traffic can flow when connected)' },
  { relationship: 'connectivity-overlay', label: 'Orange line = connection test path only (not a cable)' },
];

export function buildEdges(
  resources: LabResource[],
  traffic: { src: string; dst: string; label: string; outcome?: string } | null,
): TypedEdge[] {
  const out: TypedEdge[] = resources
    .filter((r) => r.kind === 'subnet' && r.nsgId)
    .map((r) => ({
      id: `assoc-${r.id}-${r.nsgId}`, source: r.id, target: r.nsgId as string,
      sourceHandle: 'associate-nsg', targetHandle: 'associated-subnet',
      label: 'NSG association', style: { strokeDasharray: '5 4' },
      data: { relationship: 'association' as const },
    }));
  for (const r of resources) {
    if (r.kind === 'subnet' && r.routeTableId) {
      out.push({
        id: `assoc-rt-${r.id}-${r.routeTableId}`, source: r.id,
        target: r.routeTableId, sourceHandle: 'associate-route-table',
        targetHandle: 'associated-subnet', label: 'Route table association',
        style: { strokeDasharray: '5 4' },
        data: { relationship: 'association' },
      });
    }
    if (r.kind === 'vm') {
      for (const d of r.dataDisks ?? []) {
        if (!resources.some((x) => x.id === d.diskId && x.kind === 'managedDisk')) continue;
        out.push({
          id: `assoc-disk-${r.id}-${d.diskId}`, source: r.id, target: d.diskId,
          sourceHandle: 'data-disk-out', targetHandle: 'data-disk-in',
          label: `Data disk LUN ${d.lun}`, style: { strokeDasharray: '5 4' },
          data: { relationship: 'association' as const },
        });
      }
    }
    if (r.kind === 'vpnConnection' && r.vpnGatewayId
      && r.localNetworkGatewayId) {
      const connected = (r.tunnelState ?? 'connected') === 'connected';
      out.push({
        id: `vpn-in-${r.id}`, source: r.vpnGatewayId, target: r.id,
        sourceHandle: 'vpn-out', targetHandle: 'vpn-in',
        label: connected ? 'VPN tunnel (connected)' : 'VPN tunnel (disconnected)',
        style: connected ? { strokeWidth: 2 } : { strokeWidth: 2, strokeDasharray: '2 4' },
        data: { relationship: 'connectivity' },
      }, {
        id: `vpn-out-${r.id}`, source: r.id, target: r.localNetworkGatewayId,
        sourceHandle: 'vpn-out', targetHandle: 'vpn-in',
        label: connected ? 'VPN tunnel (connected)' : 'VPN tunnel (disconnected)',
        style: connected ? { strokeWidth: 2 } : { strokeWidth: 2, strokeDasharray: '2 4' },
        data: { relationship: 'connectivity' },
      });
    }
    if (r.kind === 'peering' && r.localVnetId && r.remoteVnetId
      && r.localVnetId !== r.remoteVnetId) {
      out.push({
        id: `peer-in-${r.id}`, source: r.localVnetId, target: r.id,
        sourceHandle: 'peering-out', targetHandle: 'peering-in',
        label: 'Peering', style: { strokeWidth: 2 },
        data: { relationship: 'connectivity' },
      }, {
        id: `peer-out-${r.id}`, source: r.id, target: r.remoteVnetId,
        sourceHandle: 'peering-out', targetHandle: 'peering-in',
        label: 'Peering', style: { strokeWidth: 2 },
        data: { relationship: 'connectivity' },
      });
    }
  }
  if (traffic && traffic.src !== traffic.dst) {
    out.push({
      id: 'traffic', source: traffic.src, target: traffic.dst,
      sourceHandle: 'traffic-out', targetHandle: 'traffic-in',
      // Denied results never animate as a successful connection.
      animated: traffic.outcome === 'delivered', label: traffic.label,
      style: { stroke: '#e8710a', strokeWidth: 2 },
      data: { relationship: 'connectivity-overlay' },
    });
  }
  return out;
}
