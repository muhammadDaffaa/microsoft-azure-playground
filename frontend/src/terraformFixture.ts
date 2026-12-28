// Representative topology for Terraform export validation
// (scripts/terraform_validate.sh, run in CI): hub/spoke VNets + subnets,
// an NSG with augmented (comma-list) rules and service tags (incl. a
// regional tag), a route table (VirtualAppliance + Internet hops) with
// subnet association, VNet peering in BOTH directions with directional
// flags, and a managed disk attached to a VM (attachment TODO snippet).
// Every value the exporter needs is specified, so the generated file
// must pass terraform fmt -check + init -backend=false + validate
// against the pinned azurerm provider — no credentials/plan/apply.
import type { BicepResource } from './bicepExport';

export const TERRAFORM_FIXTURE_NAME = 'Representative';

export const TERRAFORM_FIXTURE: BicepResource[] = [
  { id: 'vnet-hub', kind: 'vnet', name: 'vnet-hub', addressSpace: '10.0.0.0/16' },
  { id: 'vnet-spoke', kind: 'vnet', name: 'vnet-spoke', addressSpace: '10.1.0.0/16' },
  { id: 'sn-hub', kind: 'subnet', name: 'sn-hub', parentId: 'vnet-hub', prefix: '10.0.1.0/24' },
  {
    id: 'sn-web', kind: 'subnet', name: 'sn-web', parentId: 'vnet-spoke',
    prefix: '10.1.1.0/24', nsgId: 'nsg-web', routeTableId: 'rt-spoke',
    serviceEndpoints: ['Microsoft.Storage', 'Microsoft.Sql'],
  },
  {
    id: 'nsg-web', kind: 'nsg', name: 'nsg-web',
    rules: [
      {
        name: 'AllowWebAugmented', priority: 200, direction: 'inbound',
        access: 'Allow', protocol: 'tcp',
        source: '10.1.0.0/16,10.2.0.0/16',
        destination: '10.1.1.0/24,10.1.2.0/24',
        source_port: '1024,2048', destination_port: '80,443,8080-8090',
      },
      {
        name: 'AllowSqlTag', priority: 210, direction: 'outbound',
        access: 'Allow', protocol: 'tcp',
        source: 'VirtualNetwork', destination: 'Sql.SoutheastAsia',
        source_port: '*', destination_port: '1433',
      },
      {
        name: 'DenyPing', priority: 220, direction: 'inbound',
        access: 'Deny', protocol: 'icmp',
        source: 'Internet', destination: '*',
        source_port: '*', destination_port: '*',
      },
      {
        name: 'AllowAny', priority: 230, direction: 'outbound',
        access: 'Allow', protocol: 'Any',
        source: '*', destination: 'AzureCloud',
        source_port: '*', destination_port: '*',
      },
    ],
  },
  {
    id: 'rt-spoke', kind: 'route-table', name: 'rt-spoke',
    routes: [
      {
        name: 'to-hub-via-nva', prefix: '10.0.0.0/16',
        nextHopType: 'VirtualAppliance', nextHopIpAddress: '10.0.1.4',
      },
      { name: 'default-internet', prefix: '0.0.0.0/0', nextHopType: 'Internet' },
    ],
  },
  {
    id: 'peer-hub-spoke', kind: 'peering', name: 'peer-hub-spoke',
    localVnetId: 'vnet-hub', remoteVnetId: 'vnet-spoke',
    peeringLocal: {
      allowVirtualNetworkAccess: true, allowForwardedTraffic: true,
      allowGatewayTransit: true, useRemoteGateways: false,
    },
    peeringRemote: {
      allowVirtualNetworkAccess: true, allowForwardedTraffic: false,
      allowGatewayTransit: false, useRemoteGateways: true,
    },
  },
  {
    id: 'disk-data', kind: 'managedDisk', name: 'disk-data',
    diskType: 'Premium SSD', sizeGb: 128,
  },
  {
    id: 'vm-web', kind: 'vm', name: 'vm-web',
    dataDisks: [{ diskId: 'disk-data', lun: 0, hostCaching: 'ReadOnly' }],
  },
];
