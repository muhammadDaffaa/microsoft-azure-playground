import { describe, expect, it } from 'vitest';
import { bicepFilename, bicepString, designToBicep, type BicepResource } from './bicepExport';
import { defaultLab } from './topology';

const withRule: BicepResource[] = defaultLab.map((r) =>
  r.kind === 'nsg'
    ? {
        ...r,
        rules: [{
          name: 'DenyAllInbound', priority: 100, direction: 'inbound' as const,
          access: 'Deny' as const, protocol: '*', source: '*',
          destination: '*', source_port: '*', destination_port: '443',
        }],
      }
    : r);

describe('bicep export', () => {
  it('emits NSG+rules, VNet+subnets, NICs from the default lab', () => {
    const bicep = designToBicep('Basic VNet lab', withRule);
    expect(bicep).toContain("resource nsgApp 'Microsoft.Network/networkSecurityGroups@2022-07-01'");
    expect(bicep).toContain("name: 'DenyAllInbound'");
    expect(bicep).toContain('priority: 100');
    expect(bicep).toContain("direction: 'Inbound'");
    expect(bicep).toContain("destinationPortRange: '443'");
    expect(bicep).toContain("resource vnetA 'Microsoft.Network/virtualNetworks@2024-05-01'");
    expect(bicep).toContain("addressPrefixes: ['10.0.0.0/16']");
    expect(bicep).toContain("name: 'sn-app'");
    expect(bicep).toContain("addressPrefix: '10.0.2.0/24'");
    expect(bicep).toContain('id: nsgApp.id'); // subnet NSG association
    expect(bicep).toContain("resource nicA 'Microsoft.Network/networkInterfaces@2022-07-01'");
    expect(bicep).toContain("name: 'vm-web-nic'");
    expect(bicep).toContain("privateIPAllocationMethod: 'Static'");
    expect(bicep).toContain("privateIPAddress: '10.0.1.4'");
    expect(bicep).toContain('id: vnetA.properties.subnets[0].id');
    expect(bicep).toContain('param location string = resourceGroup().location');
  });

  it('is deterministic regardless of input order', () => {
    expect(designToBicep('Lab', [...withRule].reverse()))
      .toBe(designToBicep('Lab', withRule));
  });

  it('never invents VM properties: NIC only + honest TODO', () => {
    const bicep = designToBicep('Lab', defaultLab);
    expect(bicep).not.toContain('Microsoft.Compute/virtualMachines@');
    expect(bicep).toContain('size, image, admin');
    expect(bicep).toContain('MISSING in the design');
    expect(bicep).not.toMatch(/Standard_[A-Z]/);
  });

  it('route tables + peering both directions with directional flags', () => {
    const bicep = designToBicep('Hub spoke', [
      { id: 'vnet-hub', kind: 'vnet', name: 'vnet-hub', addressSpace: '10.1.0.0/16' },
      { id: 'vnet-spoke', kind: 'vnet', name: 'vnet-spoke', addressSpace: '10.2.0.0/16' },
      {
        id: 'rt-1', kind: 'routeTable', name: 'rt-spoke',
        routes: [{
          name: 'to-hub', address_prefix: '10.1.0.0/16',
          next_hop_type: 'VirtualAppliance', next_hop_ip: '10.2.0.4',
        }],
      },
      {
        id: 'sn-1', kind: 'subnet', name: 'sn-1', parentId: 'vnet-spoke',
        prefix: '10.2.1.0/24', routeTableId: 'rt-1',
      },
      {
        id: 'peer-1', kind: 'peering', name: 'spoke-to-hub',
        parentId: 'vnet-spoke', remoteVnetId: 'vnet-hub',
        allowVirtualNetworkAccess: true,
      },
    ]);
    expect(bicep).toContain("resource rt1 'Microsoft.Network/routeTables@2023-11-01'");
    expect(bicep).toContain("nextHopType: 'VirtualAppliance'");
    expect(bicep).toContain("nextHopIpAddress: '10.2.0.4'");
    expect(bicep).toContain('id: rt1.id'); // subnet route-table association
    expect(bicep).toContain(
      "resource peer1 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01'");
    expect(bicep).toContain('parent: vnetSpoke');
    expect(bicep).toContain('id: vnetHub.id');
    expect(bicep).toContain('allowVirtualNetworkAccess: true');
    // Both directions emitted, each with its own directional flags
    // (legacy flat access migrates to both halves; the rest default).
    expect(bicep).toContain("resource peer1Reverse 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01'");
    expect(bicep).toContain('parent: vnetHub');
    expect(bicep).toContain("name: 'spoke-to-hub-reverse'");
    expect(bicep).toContain('allowGatewayTransit: false');
    expect(bicep).toContain('useRemoteGateways: false');
    expect(bicep).not.toContain('disableBgpRoutePropagation');
  });

  it('unmapped kinds and broken references become comments, not drops', () => {
    const bicep = designToBicep('Lab', [
      { id: 'gw-1', kind: 'vpnGateway', name: 'vpngw' },
      { id: 'sn-x', kind: 'subnet', name: 'sn-x', prefix: '10.9.0.0/24' },
      { id: 'vm-x', kind: 'vm', name: 'vm-x' },
    ]);
    // VPN gateway is mapped now; missing SKU/GatewaySubnet/public IP
    // are honest TODOs, never invented values.
    expect(bicep).toContain("resource gw1 'Microsoft.Network/virtualNetworkGateways@2023-11-01'");
    expect(bicep).toContain('TODO: sku MISSING');
    expect(bicep).toContain('no subnet named GatewaySubnet');
    expect(bicep).toContain('TODO: publicIPAddress MISSING');
    expect(bicep).toContain("subnet 'sn-x' (sn-x): parent VNet MISSING");
    expect(bicep).toContain("privateIPAllocationMethod: 'Dynamic'");
    expect(bicep).toContain('subnet reference omitted');
  });

  it('escapes Bicep strings and slugifies the filename', () => {
    expect(bicepString("a'b ${x} \\ c")).toBe("'a\\'b \\${x} \\\\ c'");
    expect(bicepFilename('Basic VNet lab')).toBe('basic-vnet-lab.bicep');
    expect(bicepFilename('  ')).toBe('azure-playground-design.bicep');
  });
  it('augmented rule lists use plural ARM arrays; Any and * collapse', () => {
    const bicep = designToBicep('Aug', [{
      id: 'nsg-a', kind: 'nsg', name: 'nsg-a',
      rules: [{
        name: 'AllowWeb', priority: 200, direction: 'inbound' as const,
        access: 'Allow' as const, protocol: 'Any',
        source: '10.0.1.0/24,10.0.3.0/24', destination: 'VirtualNetwork',
        source_port: '*', destination_port: '80,443,8080-8090',
      }, {
        name: 'StarWins', priority: 210, direction: 'inbound' as const,
        access: 'Deny' as const, protocol: 'tcp',
        source: '10.0.1.0/24,*', destination: '*',
        source_port: '*', destination_port: '443,*',
      }],
    }]);
    expect(bicep).toContain("protocol: '*'");
    expect(bicep).toContain(
      "sourceAddressPrefixes: ['10.0.1.0/24', '10.0.3.0/24']");
    expect(bicep).toContain("destinationAddressPrefix: 'VirtualNetwork'");
    expect(bicep).toContain(
      "destinationPortRanges: ['80', '443', '8080-8090']");
    expect(bicep).toContain("sourceAddressPrefix: '*'");
    expect(bicep).toContain("destinationPortRange: '*'");
    expect(bicep).not.toContain('sourceAddressPrefixes: [\'10.0.1.0/24\', \'*\']');
  });
  it('service tag names are preserved verbatim (incl. regional)', () => {
    const bicep = designToBicep('Tags', [{
      id: 'nsg-a', kind: 'nsg', name: 'nsg-a',
      rules: [{
        name: 'AllowStorage', priority: 200, direction: 'outbound' as const,
        access: 'Allow' as const, protocol: 'tcp',
        source: 'VirtualNetwork', destination: 'Storage.WestUS',
        source_port: '*', destination_port: '443',
      }, {
        name: 'AllowEntra', priority: 210, direction: 'outbound' as const,
        access: 'Allow' as const, protocol: 'tcp',
        source: 'VirtualNetwork', destination: 'AzureActiveDirectory',
        source_port: '*', destination_port: '443',
      }],
    }]);
    expect(bicep).toContain("destinationAddressPrefix: 'Storage.WestUS'");
    expect(bicep).toContain(
      "destinationAddressPrefix: 'AzureActiveDirectory'");
    expect(bicep).not.toContain('destinationAddressPrefixes');
  });

});
