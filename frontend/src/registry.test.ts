import { describe, expect, it } from 'vitest';
import {
  CATALOG_CONFIG_SCHEMAS, CATALOG_COPY, CONFIG_FIELDS, MVP_COPY,
  PRICING_BASELINES, PRICING_STATUS, REGISTRY_CHECKED_AT, REGISTRY_VERSION,
} from './registry.generated';
import {
  catalogCopy, configField, costServiceForKind, kindAnalogy, paletteItems,
} from './registry';

// Generated-module integrity (UX-07 copy + pricing/config single source).
// The pytest drift test proves this data matches the backend registry;
// these pin the shape consumers rely on.
describe('generated registry module', () => {
  it('is registry v2 with a checked_at date', () => {
    expect(REGISTRY_VERSION).toBe(2);
    expect(REGISTRY_CHECKED_AT).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it('covers the 47 playable services with purpose + analogy', () => {
    const withAnalogy = Object.values(CATALOG_COPY).filter((c) => c.analogy);
    expect(withAnalogy).toHaveLength(47);
    for (const c of withAnalogy) {
      expect(c.analogy!.length).toBeGreaterThan(10);
      expect(c.purpose).toBeTruthy();
      expect(c.palette_label).toBeTruthy();
    }
    // Catalog-only services are not projected (analogy MISSING in the
    // registry, purpose API-served); unknown ids stay undefined.
    expect(catalogCopy('advisor')).toBeUndefined();
    expect(catalogCopy('not-a-service')).toBeUndefined();
  });

  it('palette items carry generated label + analogy for the 11 canvas kinds', () => {
    const items = paletteItems();
    expect(items.map((i) => i.kind))
      .toEqual(['vnet', 'subnet', 'vm', 'managedDisk', 'nsg', 'routeTable',
        'peering', 'vpnGateway', 'localNetworkGateway', 'vpnConnection',
        'nva']);
    expect(items.find((i) => i.kind === 'vm')?.label)
      .toBe('Virtual Machine (NIC)');
    for (const i of items) expect(i.analogy.length).toBeGreaterThan(10);
    expect(kindAnalogy('subnet')).toBe('one street inside that neighbourhood');
    expect(Object.keys(MVP_COPY)).toHaveLength(11);
    expect(items.find((i) => i.kind === 'managedDisk')?.label)
      .toBe('Managed Disk');
  });

  it('inspector config fields carry options + defaults', () => {
    expect(configField('azure.virtualMachine', 'os').default).toBe('Linux');
    expect(configField('azure.virtualMachine', 'size').options)
      .toContain('Standard_D2s_v5');
    expect(configField('azure.virtualMachine', 'power_state').options)
      .toEqual(['running', 'stopped']);
    expect(configField('azure.virtualMachine', 'os_disk_size_gb'))
      .toMatchObject({ default: 30, min: 1, max: 32767 });
    expect(configField('azure.networkInterface', 'private_ip_allocation')
      .default).toBe('Static');
    expect(configField('azure.routeTable', 'propagate_gateway_routes')
      .default).toBe(true);
    expect(configField('azure.virtualNetworkPeering',
      'allow_virtual_network_access').default).toBe(true);
    expect(configField('azure.virtualNetworkPeering',
      'allow_forwarded_traffic').default).toBe(false);
    expect(() => configField('azure.virtualMachine', 'nope')).toThrow();
    expect(configField('azure.managedDisk', 'disk_type').options)
      .toEqual(['Premium SSD', 'Standard SSD', 'Standard HDD']);
    expect(configField('azure.managedDisk', 'size_gb'))
      .toMatchObject({ default: 128, min: 1, max: 32767 });
    expect(configField('azure.managedDisk', 'host_caching').options)
      .toEqual(['None', 'ReadOnly', 'ReadWrite']);
    expect(configField('azure.vpnGateway', 'sku').options)
      .toEqual(['VpnGw1AZ', 'VpnGw2AZ', 'VpnGw1', 'VpnGw2']);
    expect(configField('azure.vpnConnection', 'state').options)
      .toEqual(['connected', 'disconnected']);
    expect(configField('azure.virtualAppliance', 'forwarding').default)
      .toBe(true);
    expect(Object.keys(CONFIG_FIELDS).sort()).toEqual([
      'azure.localNetworkGateway', 'azure.managedDisk',
      'azure.networkInterface', 'azure.routeTable', 'azure.subnet',
      'azure.virtualAppliance', 'azure.virtualMachine',
      'azure.virtualNetworkPeering', 'azure.vpnConnection',
      'azure.vpnGateway',
    ]);
  });

  it('catalog config schemas are pinned for the 47 playable services', () => {
    expect(Object.keys(CATALOG_CONFIG_SCHEMAS)).toHaveLength(47);
    const instances = CATALOG_CONFIG_SCHEMAS['app-service']
      .find((f) => f.key === 'instance_count');
    expect(instances?.default).toBe(1);
  });

  it('pricing mapping: 32 baseline + 15 usage-only (playable projection)', () => {
    const counts = Object.values(PRICING_STATUS).reduce<Record<string, number>>(
      (acc, s) => ({ ...acc, [s]: (acc[s] ?? 0) + 1 }), {});
    expect(counts).toEqual({ baseline: 32, 'usage-only': 15 });
    expect(Object.keys(PRICING_BASELINES)).toHaveLength(47);
    expect(PRICING_BASELINES['front-door']).toMatchObject({
      status: 'baseline', sku: 'Standard',
    });
    expect(PRICING_BASELINES['virtual-network'].status).toBe('usage-only');
    expect(PRICING_BASELINES['virtual-network'].reason).toBeTruthy();
  });

  it('cost mapping sends only baseline/usage-only catalog services', () => {
    expect(costServiceForKind('vm')).toBe('virtual-machines');
    expect(costServiceForKind('vnet')).toBe('virtual-network');
    expect(costServiceForKind('subnet')).toBeNull();
    expect(costServiceForKind('nsg')).toBeNull();
    expect(costServiceForKind('routeTable')).toBeNull();
    expect(costServiceForKind('peering')).toBeNull();
    // No baseline meter mapped: sent as disk-storage so the backend
    // estimate reports an explicit MISSING line, never a guessed price.
    expect(costServiceForKind('managedDisk')).toBe('disk-storage');
    expect(costServiceForKind('vpnGateway')).toBe('vpn-gateway');
    expect(costServiceForKind('localNetworkGateway')).toBeNull();
    expect(costServiceForKind('vpnConnection')).toBeNull();
    expect(costServiceForKind('nva')).toBeNull();
  });
});
