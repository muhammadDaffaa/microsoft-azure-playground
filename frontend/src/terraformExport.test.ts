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
});
