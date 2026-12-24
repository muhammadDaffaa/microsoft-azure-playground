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

describe('denied overlay', () => {
  it('animates only when delivered', () => {
    const ok = buildEdges(defaultLab, { src: 'nic-a', dst: 'nic-b', label: 'ping', outcome: 'delivered' });
    expect(ok.find((e) => e.id === 'traffic')?.animated).toBe(true);
    const denied = buildEdges(defaultLab, { src: 'nic-a', dst: 'nic-b', label: '⛔ denied', outcome: 'denied' });
    expect(denied.find((e) => e.id === 'traffic')?.animated).toBe(false);
  });
});
