import { describe, expect, it } from 'vitest';
import { designToTerraform, terraformFilename } from './terraformExport';
import { TERRAFORM_FIXTURE, TERRAFORM_FIXTURE_NAME } from './terraformFixture';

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
  it('representative fixture covers every exported kind (CI validate input)', () => {
    const tf = designToTerraform(TERRAFORM_FIXTURE_NAME, TERRAFORM_FIXTURE);
    for (const type of [
      'azurerm_virtual_network', 'azurerm_subnet',
      'azurerm_network_security_group',
      'azurerm_subnet_network_security_group_association',
      'azurerm_route_table', 'azurerm_subnet_route_table_association',
      'azurerm_managed_disk',
    ]) expect(tf).toContain(`resource "${type}"`);
    // Peering both directions, with directional flags.
    expect(tf).toContain('resource "azurerm_virtual_network_peering" "peer_hub_spoke"');
    expect(tf).toContain('resource "azurerm_virtual_network_peering" "peer_hub_spoke_reverse"');
    expect(tf).toContain('allow_gateway_transit        = true');
    expect(tf).toContain('use_remote_gateways          = true');
    // Augmented lists + service tags ride along.
    expect(tf).toContain('destination_address_prefixes = ["10.1.1.0/24", "10.1.2.0/24"]');
    expect(tf).toContain('"Sql.SoutheastAsia"');
    expect(tf).toContain('# resource "azurerm_virtual_machine_data_disk_attachment" "disk_data_attach"');
  });
  it('attribute alignment is terraform fmt-canonical per group', () => {
    const tf = designToTerraform(TERRAFORM_FIXTURE_NAME, TERRAFORM_FIXTURE);
    // Longest key in each contiguous group sets the `=` column:
    // peering (allow_virtual_network_access), augmented NSG rule
    // (destination_address_prefixes), route with next-hop IP.
    expect(tf).toContain('  name                         = "peer-hub-spoke"');
    expect(tf).toContain('    name                         = "AllowWebAugmented"');
    expect(tf).toContain('    name                       = "AllowSqlTag"');
    expect(tf).toContain('    name                   = "to-hub-via-nva"');
    expect(tf).toContain('    name           = "default-internet"');
  });
  it('names with ${ or %{ stay literal, never interpolation', () => {
    const tf = designToTerraform('Esc', [
      { id: 'vnet-a', kind: 'vnet', name: 'vnet-${var.x}-%{ if true }', addressSpace: '10.0.0.0/16' },
    ]);
    expect(tf).toContain('name                = "vnet-$${var.x}-%%{ if true }"');
    expect(tf).not.toContain('"vnet-${');
  });
  it('labels that normalise alike are deduped, references follow', () => {
    const tf = designToTerraform('Dup', [
      { id: 'vnet-a', kind: 'vnet', name: 'vnet-a', addressSpace: '10.0.0.0/16' },
      { id: 'vnet_a', kind: 'vnet', name: 'vnet_a', addressSpace: '10.1.0.0/16' },
      { id: 'sn-a', kind: 'subnet', name: 'sn-a', parentId: 'vnet_a', prefix: '10.1.1.0/24' },
    ]);
    expect(tf).toContain('resource "azurerm_virtual_network" "vnet_a"');
    expect(tf).toContain('resource "azurerm_virtual_network" "vnet_a_2"');
    // Sorted order claims "vnet_a" for id vnet_a first; vnet-a is _2.
    expect(tf).toContain('virtual_network_name = azurerm_virtual_network.vnet_a.name');
  });
  it('references to missing or wrong-kind targets are TODO, not dangling', () => {
    const tf = designToTerraform('Dangling', [
      { id: 'sn-a', kind: 'subnet', name: 'sn-a', parentId: 'nsg-a', prefix: '10.0.1.0/24', nsgId: 'gone' },
      { id: 'nsg-a', kind: 'nsg', name: 'nsg-a', rules: [] },
    ]);
    expect(tf).toContain('# TODO: parent virtual network not specified');
    expect(tf).not.toContain('azurerm_virtual_network.nsg_a');
    expect(tf).not.toContain('azurerm_subnet_network_security_group_association');
  });
});
