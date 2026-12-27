import { describe, expect, it } from 'vitest';
import { buildEdges } from './edges';
import { defaultLab } from './topology';

describe('typed edges', () => {
  it('association edges only for subnet NSG links; containment is nesting', () => {
    const edges = buildEdges(defaultLab, null);
    expect(edges.length).toBeGreaterThan(0);
    expect(edges.every((e) => e.data.relationship === 'association')).toBe(true);
    // No containment cables parent->child.
    expect(edges.some((e) => defaultLab.some((r) => r.id === e.target && r.parentId === e.source && r.kind !== 'nsg'))).toBe(false);
  });
  it('traffic is an overlay, distinct from association', () => {
    const edges = buildEdges(defaultLab, { src: 'nic-a', dst: 'nic-b', label: 'ping' });
    const overlay = edges.find((e) => e.id === 'traffic');
    expect(overlay?.data.relationship).toBe('connectivity-overlay');
    expect(overlay?.animated).toBe(false); // no outcome = never animate as success
  });
  it('no overlay for same source/destination', () => {
    expect(buildEdges(defaultLab, { src: 'nic-a', dst: 'nic-a', label: 'x' })
      .some((e) => e.id === 'traffic')).toBe(false);
  });
});

describe('Phase 6 typed edges', () => {
  it('route table association is dashed; peering is solid connectivity', () => {
    const resources = [
      ...defaultLab.map((r) => r.id === 'sn-web' ? { ...r, routeTableId: 'rt-1' } : r),
      { id: 'rt-1', kind: 'routeTable' as const, name: 'rt-1', parentId: 'sn-web', routes: [], x: 0, y: 0 },
      { id: 'vnet-b', kind: 'vnet' as const, name: 'vnet-b', addressSpace: '10.1.0.0/16', x: 700, y: 0 },
      { id: 'peer-1', kind: 'peering' as const, name: 'peer-1', localVnetId: 'vnet-a', remoteVnetId: 'vnet-b', x: 0, y: 0 },
    ];
    const edges = buildEdges(resources, null);
    const assoc = edges.find((e) => e.id === 'assoc-rt-sn-web-rt-1');
    expect(assoc?.data.relationship).toBe('association');
    expect(assoc?.style?.strokeDasharray).toBe('5 4');
    const peerEdges = edges.filter((e) => e.data.relationship === 'connectivity');
    expect(peerEdges).toHaveLength(2);
    expect(peerEdges.every((e) => !e.animated)).toBe(true);
  });
});

describe('denied overlay', () => {
  it('animates only when delivered', () => {
    const ok = buildEdges(defaultLab, { src: 'nic-a', dst: 'nic-b', label: 'ping', outcome: 'delivered' });
    expect(ok.find((e) => e.id === 'traffic')?.animated).toBe(true);
    const denied = buildEdges(defaultLab, { src: 'nic-a', dst: 'nic-b', label: '⛔ denied', outcome: 'denied' });
    expect(denied.find((e) => e.id === 'traffic')?.animated).toBe(false);
  });
});
