import { describe, expect, it } from 'vitest';
import {
  cleanServiceEndpoints, endpointPrefixes, endpointService,
  setEndpointPrefixes, toggleServiceEndpoint,
} from './serviceEndpoints';
import { configField } from './registry';
import { designToBicep } from './bicepExport';
import { designToTerraform } from './terraformExport';
import { defaultLab } from './topology';

describe('service endpoint editor helpers', () => {
  it('registry options are the simcore GA Microsoft.* list', () => {
    const field = configField('azure.subnet', 'service_endpoints');
    expect(field.type).toBe('multiselect');
    expect(field.options).toContain('Microsoft.Storage');
    expect(field.options).toContain('Microsoft.Storage.Global');
    expect(field.options).toHaveLength(10);
  });

  it('toggle preserves modelled prefixes and unknown entries', () => {
    const start = [
      { service: 'Microsoft.Storage', prefixes: ['203.0.113.0/24'] },
      'Microsoft.Nope',
    ];
    const on = toggleServiceEndpoint(start, 'Microsoft.Sql', true);
    expect(on).toEqual([...start, 'Microsoft.Sql']);
    // Enabling an already-enabled service is a no-op (no duplicates).
    expect(toggleServiceEndpoint(on, 'Microsoft.Sql', true)).toBe(on);
    const off = toggleServiceEndpoint(on, 'Microsoft.Storage', false);
    expect(off).toEqual(['Microsoft.Nope', 'Microsoft.Sql']);
    expect(toggleServiceEndpoint(['Microsoft.Sql'], 'Microsoft.Sql', false))
      .toBeUndefined();
  });

  it('prefix editing collapses to string form when cleared', () => {
    const withPrefixes = setEndpointPrefixes(
      ['Microsoft.Storage'], 'Microsoft.Storage',
      [' 203.0.113.0/24 ', '']);
    expect(withPrefixes).toEqual([
      { service: 'Microsoft.Storage', prefixes: ['203.0.113.0/24'] }]);
    expect(setEndpointPrefixes(withPrefixes, 'Microsoft.Storage', []))
      .toEqual(['Microsoft.Storage']);
    expect(endpointService(withPrefixes![0])).toBe('Microsoft.Storage');
    expect(endpointPrefixes(withPrefixes![0])).toEqual(['203.0.113.0/24']);
  });

  it('clean drops junk and duplicates, keeps unknown services', () => {
    expect(cleanServiceEndpoints([
      'Microsoft.Storage', 'Microsoft.Storage', 42, null,
      { service: 'Microsoft.Nope', prefixes: ['10.0.0.0/8', 7] },
      { prefixes: [] }, '',
    ])).toEqual([
      'Microsoft.Storage',
      { service: 'Microsoft.Nope', prefixes: ['10.0.0.0/8'] },
    ]);
    expect(cleanServiceEndpoints('Microsoft.Storage')).toBeUndefined();
    expect(cleanServiceEndpoints([])).toBeUndefined();
  });

  it('exports emit the service only, never modelled prefixes', () => {
    const resources = defaultLab.map((r) => r.id === 'sn-app'
      ? { ...r, serviceEndpoints: [
          { service: 'Microsoft.Storage',
            prefixes: ['203.0.113.0/24'] },
          'Microsoft.Sql'] }
      : r);
    const bicep = designToBicep('lab', resources as never);
    expect(bicep).toContain('serviceEndpoints: [');
    expect(bicep).toContain("{ service: 'Microsoft.Storage' }");
    expect(bicep).toContain("{ service: 'Microsoft.Sql' }");
    expect(bicep).not.toContain('203.0.113.0/24');
    const tf = designToTerraform('lab', resources as never);
    expect(tf).toMatch(
      /service_endpoints\s+= \["Microsoft\.Storage", "Microsoft\.Sql"\]/);
    expect(tf).not.toContain('203.0.113.0/24');
  });
});
