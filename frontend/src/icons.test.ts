// @ts-ignore -- @types/node is not installed; vitest runs this in Node.
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { ICON_SLUGS, catalogIconUrl, kindIcon } from './icons';

describe('azure icons', () => {
  it('slug set matches app/static/icons/manifest.json (source of truth)', () => {
    const manifest = JSON.parse(
      readFileSync(new URL('../../app/static/icons/manifest.json', import.meta.url), 'utf8'),
    ) as { icons: Record<string, string>; missing_fallback_generic: string[] };
    expect([...ICON_SLUGS].sort()).toEqual(Object.keys(manifest.icons).sort());
    for (const slug of manifest.missing_fallback_generic) {
      expect(catalogIconUrl(slug)).toBeNull();
    }
  });

  it('catalog services resolve by slug; unknown falls back to glyph', () => {
    expect(catalogIconUrl('virtual-network')).toBe('/static/icons/virtual-network.svg');
    expect(catalogIconUrl('vpn-gateway')).toBe('/static/icons/vpn-gateway.svg');
    expect(catalogIconUrl('ms-entra-id')).toBeNull();
    expect(catalogIconUrl('ms-fabric')).toBeNull();
    expect(catalogIconUrl('not-a-service')).toBeNull();
  });

  it('MVP kinds: icon where the pack has one, generic glyph otherwise', () => {
    expect(kindIcon('vnet')).toEqual({
      slug: 'virtual-network', productName: 'Virtual Network',
      url: '/static/icons/virtual-network.svg',
    });
    expect(kindIcon('vm').url).toBe('/static/icons/virtual-machines.svg');
    expect(kindIcon('vm').productName).toBe('Virtual Machine');
    // No subnet/NSG/route-table/peering icon exists in the V25 pack:
    // generic glyph + product name, never another service's icon
    // (route-server is Azure Route Server, not a route table).
    for (const [kind, name] of [
      ['subnet', 'Subnet'], ['nsg', 'Network Security Group'],
      ['route-table', 'Route Table'], ['peering', 'Virtual Network Peering'],
    ] as const) {
      expect(kindIcon(kind)).toEqual({ slug: null, productName: name, url: null });
    }
    expect(kindIcon('vpn-gateway').url).toBe('/static/icons/vpn-gateway.svg');
    expect(kindIcon('mystery-kind')).toEqual({
      slug: null, productName: 'mystery-kind', url: null,
    });
  });
});
