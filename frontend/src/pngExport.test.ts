import { describe, expect, it } from 'vitest';
import { absolutePosition, buildPngScene, pngFilename } from './pngExport';
import { defaultLab } from './topology';

describe('png export scene', () => {
  it('resolves parent-relative positions and bounds the default lab', () => {
    const byId = new Map(defaultLab.map((r) => [r.id, r]));
    // nic-b: vnet-a(40,40) + sn-app(330,60) + own(40,60)
    expect(absolutePosition(byId.get('nic-b')!, byId)).toEqual({ x: 410, y: 160 });
    const scene = buildPngScene(defaultLab);
    expect(scene.nodes.map((n) => n.id)).toEqual([
      'vnet-a', 'sn-app', 'sn-web', 'nsg-app', 'nic-b', 'nic-a',
    ]);
    for (const n of scene.nodes) {
      expect(n.x).toBeGreaterThanOrEqual(0);
      expect(n.y).toBeGreaterThanOrEqual(0);
      expect(n.x + n.width).toBeLessThanOrEqual(scene.width);
      expect(n.y + n.height).toBeLessThanOrEqual(scene.height);
    }
    expect(scene.associations).toHaveLength(1);
    expect(scene.associations[0].from.id).toBe('sn-app');
    expect(scene.associations[0].to.id).toBe('nsg-app');
  });

  it('carries icon + product name per node, glyph fallback for NSG/subnet', () => {
    const scene = buildPngScene(defaultLab);
    const byId = new Map(scene.nodes.map((n) => [n.id, n]));
    expect(byId.get('vnet-a')).toMatchObject({
      productName: 'Virtual Network', iconUrl: '/static/icons/virtual-network.svg',
    });
    expect(byId.get('nic-a')).toMatchObject({
      productName: 'Virtual Machine', iconUrl: '/static/icons/virtual-machines.svg',
      label: 'vm-web', sub: '10.0.1.4',
    });
    expect(byId.get('nsg-app')).toMatchObject({
      productName: 'Network Security Group', iconUrl: null,
    });
    expect(byId.get('sn-web')).toMatchObject({ productName: 'Subnet', iconUrl: null });
  });

  it('empty design still yields a valid canvas size; filename slugifies', () => {
    const scene = buildPngScene([]);
    expect(scene.width).toBeGreaterThan(0);
    expect(scene.height).toBeGreaterThan(0);
    expect(pngFilename('Basic VNet lab')).toBe('basic-vnet-lab.png');
    expect(pngFilename('')).toBe('azure-playground-design.png');
  });
});
