import { describe, expect, it } from 'vitest';
import { designToTerraform, terraformFilename } from './terraformExport';

describe('terraform export', () => {
  it('emits vnet/subnet/nsg deterministically with associations', () => {
    const tf = designToTerraform('Demo', [
      { id: 'sn-web', kind: 'subnet', name: 'sn-web', parentId: 'vnet-a', prefix: '10.0.1.0/24', nsgId: 'nsg-a' },
      { id: 'vnet-a', kind: 'vnet', name: 'vnet-a', addressSpace: '10.0.0.0/16' },
      { id: 'nsg-a', kind: 'nsg', name: 'nsg-a', rules: [{ name: 'DenyPing', priority: 200, direction: 'inbound', access: 'Deny', protocol: 'icmp', source: '*', destination: '*', source_port: '*', destination_port: '*' }] },
      { id: 'vm-a', kind: 'vm', name: 'vm-a' },
    ]);
    expect(tf).toContain('resource "azurerm_virtual_network" "vnet_a"');
    expect(tf).toContain('address_space       = ["10.0.0.0/16"]');
    expect(tf).toContain('azurerm_subnet_network_security_group_association');
    expect(tf).toContain('priority                   = 200');
    expect(tf).toContain('# TODO: VM "vm-a"');
    expect(terraformFilename('My Design!')).toBe('my-design.tf');
  });
  it('augmented rule lists use plural azurerm arguments; Any -> *', () => {
    const tf = designToTerraform('Aug', [{
      id: 'nsg-a', kind: 'nsg', name: 'nsg-a',
      rules: [{
        name: 'AllowWeb', priority: 200, direction: 'inbound' as const,
        access: 'Allow' as const, protocol: 'Any',
        source: '10.0.1.0/24,10.0.3.0/24',
        destination: '10.0.2.0/24,10.0.4.0/24',
        source_port: '1024,2048', destination_port: '80,443,8080-8090',
      }],
    }]);
    expect(tf).toContain('protocol');
    expect(tf).toContain('"*"');
    expect(tf).toContain(
      'source_address_prefixes');
    expect(tf).toContain('["10.0.1.0/24", "10.0.3.0/24"]');
    expect(tf).toContain('destination_address_prefixes');
    expect(tf).toContain('["10.0.2.0/24", "10.0.4.0/24"]');
    expect(tf).toContain('source_port_ranges');
    expect(tf).toContain('destination_port_ranges');
    expect(tf).toContain('["80", "443", "8080-8090"]');
    expect(tf).not.toContain('source_address_prefix ');
  });
  it('service tag names are preserved verbatim (incl. regional)', () => {
    const tf = designToTerraform('Tags', [{
      id: 'nsg-a', kind: 'nsg', name: 'nsg-a',
      rules: [{
        name: 'AllowSql', priority: 200, direction: 'outbound' as const,
        access: 'Allow' as const, protocol: 'tcp',
        source: 'VirtualNetwork', destination: 'Sql.SoutheastAsia',
        source_port: '*', destination_port: '1433',
      }],
    }]);
    expect(tf).toContain('"Sql.SoutheastAsia"');
    expect(tf).toContain('destination_address_prefix ');
    expect(tf).not.toContain('destination_address_prefixes');
  });

});
