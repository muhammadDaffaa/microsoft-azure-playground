import type { LabResource } from './types';

/** Typed relationship edges (Phase 3). Containment (VNet>Subnet>VM) is
 *  shown by nesting, never as a cable. Only real associations get a line;
 *  the connection-test path is an overlay, not a resource relationship. */
export type RelationshipKind = 'association' | 'connectivity-overlay';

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
  { relationship: 'association', label: 'Dashed line = NSG association (a real setting)' },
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
