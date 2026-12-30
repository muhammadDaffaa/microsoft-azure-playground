import { beforeEach, describe, expect, it } from 'vitest';
import {
  defaultLab, fromSimcoreTopology, parseProjectDocument, peeringFlags,
  toProjectDocument, toSimcoreTopology,
} from './topology';
import { useStore } from './store';
import { collectCanvasIssues } from './validation';
import { designToBicep } from './bicepExport';
import { designToTerraform } from './terraformExport';
import { designToMarkdown } from './markdownExport';
import { defaultMeta } from './parity';
import type { LabResource } from './types';

beforeEach(() => {
  useStore.getState().replaceAll(defaultLab.map((r) => ({ ...r })));
});

/** Build a hybrid design through the store, like the palette does. */
function hybridDesign() {
  const s = useStore.getState();
  s.add('subnet');
  const gwSubnet = useStore.getState().resources.at(-1)!;
  s.update(gwSubnet.id, { name: 'GatewaySubnet', prefix: '10.0.255.0/27' });
  s.add('vpnGateway');
  const gw = useStore.getState().resources.at(-1)!;
  s.add('localNetworkGateway');
  const lng = useStore.getState().resources.at(-1)!;
  s.add('vpnConnection');
  const conn = useStore.getState().resources.at(-1)!;
  return { gwSubnet, gw, lng, conn, resources: useStore.getState().resources };
}

describe('VPN gateway / LNG / connection canvas nodes', () => {
  it('defaults wire gateway -> LNG with a connected tunnel', () => {
    const { gw, lng, conn, resources } = hybridDesign();
    expect(gw).toMatchObject({ kind: 'vpnGateway', parentId: 'vnet-a', sku: 'VpnGw1AZ' });
    expect(lng).toMatchObject({
      kind: 'localNetworkGateway', gatewayIp: '203.0.113.1',
      addressPrefixes: ['192.168.10.0/24'], testHostIp: '192.168.10.5',
    });
    expect(conn).toMatchObject({
      kind: 'vpnConnection', vpnGatewayId: gw.id,
      localNetworkGatewayId: lng.id, tunnelState: 'connected',
    });
    const t = toSimcoreTopology(resources);
    expect(t.resources.find((r) => r.id === gw.id)).toEqual({
      id: gw.id, type: 'azure.vpnGateway', parent_id: 'vnet-a',
      config: { sku: 'VpnGw1AZ' },
    });
    expect(t.resources.find((r) => r.id === lng.id)?.config).toEqual({
      gateway_ip: '203.0.113.1',
      address_prefixes: ['192.168.10.0/24'],
      test_host_ip: '192.168.10.5',
    });
    expect(t.connections).toEqual([{
      id: conn.id, type: 'azure.vpnConnection', from: gw.id, to: lng.id,
      config: { state: 'connected' },
    }]);
    // GatewaySubnet name is semantic and travels in the topology.
    const sn = t.resources.find((r) => r.name === 'GatewaySubnet');
    expect(sn?.config).toMatchObject({ prefix: '10.0.255.0/27' });
  });

  it('disconnected tunnel + BGP round-trip through project save/load', () => {
    const { conn, resources } = hybridDesign();
    useStore.getState().update(conn.id,
      { tunnelState: 'disconnected', bgp: true });
    const edited = useStore.getState().resources;
    expect(toSimcoreTopology(edited).connections[0]).toMatchObject({
      config: { state: 'disconnected', bgp: true },
    });
    const back = parseProjectDocument(
      JSON.stringify(toProjectDocument('hybrid', edited))).resources;
    expect(back.find((r) => r.id === conn.id)).toMatchObject({
      kind: 'vpnConnection', tunnelState: 'disconnected', bgp: true,
    });
    expect(back.find((r) => r.kind === 'vpnGateway')?.sku).toBe('VpnGw1AZ');
    expect(back.find((r) => r.kind === 'localNetworkGateway'))
      .toMatchObject({ addressPrefixes: ['192.168.10.0/24'] });
    expect(resources.length).toBeGreaterThan(0);
  });

  it('deleting the gateway removes the dangling VPN connection', () => {
    const { gw, conn } = hybridDesign();
    useStore.getState().remove(gw.id);
    expect(useStore.getState().resources.some((r) => r.id === conn.id))
      .toBe(false);
  });

  it('canvas validation flags missing endpoints + unconnected pieces', () => {
    const s = useStore.getState();
    s.add('vpnConnection'); // no gateway/LNG exist yet
    const issues = collectCanvasIssues(useStore.getState().resources);
    expect(issues.filter((i) => i.code === 'vpn-endpoint-missing'))
      .toHaveLength(2);
    useStore.getState().replaceAll(defaultLab.map((r) => ({ ...r })));
    const { resources } = hybridDesign();
    const clean = collectCanvasIssues(resources)
      .filter((i) => i.code.startsWith('vpn-'));
    expect(clean).toEqual([]);
  });
});

describe('NVA canvas node + VirtualAppliance route', () => {
  it('defaults forwarding on, topology carries private_ip + forwarding', () => {
    const s = useStore.getState();
    s.add('nva');
    const nva = useStore.getState().resources.at(-1)!;
    expect(nva).toMatchObject({ kind: 'nva', forwardingEnabled: true });
    const t = toSimcoreTopology(useStore.getState().resources);
    expect(t.resources.find((r) => r.id === nva.id)).toMatchObject({
      type: 'azure.virtualAppliance', parent_id: 'sn-web',
      config: { private_ip: nva.privateIp, forwarding: true },
    });
    s.update(nva.id, { forwardingEnabled: false });
    const t2 = toSimcoreTopology(useStore.getState().resources);
    expect(t2.resources.find((r) => r.id === nva.id)?.config)
      .toMatchObject({ forwarding: false });
    // Unrouted NVA warns plainly until a UDR points at it.
    expect(collectCanvasIssues(useStore.getState().resources)
      .some((i) => i.code === 'nva-unrouted')).toBe(true);
    s.add('routeTable');
    const rt = useStore.getState().resources.at(-1)!;
    s.addRoute(rt.id);
    s.updateRoute(rt.id, 0, {
      prefix: '10.0.2.0/24', next_hop_type: 'VirtualAppliance',
      next_hop_ip: nva.privateIp,
    });
    expect(collectCanvasIssues(useStore.getState().resources)
      .some((i) => i.code === 'nva-unrouted')).toBe(false);
  });
});

describe('directional peering flags + legacy migration', () => {
  const legacy: LabResource = {
    id: 'peer-1', kind: 'peering', name: 'peer-1',
    localVnetId: 'vnet-a', remoteVnetId: 'vnet-b',
    allowVirtualNetworkAccess: false, allowForwardedTraffic: true,
    allowGatewayTransit: true, useRemoteGateways: true, x: 0, y: 0,
  };

  it('flat flags migrate: access/forwarded both, transit local, remote-gw remote', () => {
    const flags = peeringFlags(legacy);
    expect(flags.local).toEqual({
      allowVirtualNetworkAccess: false, allowForwardedTraffic: true,
      allowGatewayTransit: true, useRemoteGateways: false,
    });
    expect(flags.remote).toEqual({
      allowVirtualNetworkAccess: false, allowForwardedTraffic: true,
      allowGatewayTransit: false, useRemoteGateways: true,
    });
    const t = toSimcoreTopology([legacy]);
    expect(t.connections[0]).toMatchObject({
      config: {
        from: { allow_gateway_transit: true, use_remote_gateways: false },
        to: { allow_gateway_transit: false, use_remote_gateways: true },
      },
    });
  });

  it('loading a legacy project document migrates to halves', () => {
    const doc = JSON.stringify({
      name: 'old', resources: [legacy,
        { id: 'vnet-a', kind: 'vnet', name: 'vnet-a', x: 0, y: 0 },
        { id: 'vnet-b', kind: 'vnet', name: 'vnet-b', x: 0, y: 0 }],
    });
    const peer = parseProjectDocument(doc).resources
      .find((r) => r.kind === 'peering')!;
    expect(peer.peeringLocal?.allowGatewayTransit).toBe(true);
    expect(peer.peeringRemote?.useRemoteGateways).toBe(true);
    expect(peer.allowGatewayTransit).toBeUndefined();
  });

  it('bare simcore topology with flat peering config migrates on import', () => {
    const resources = fromSimcoreTopology({
      resources: [
        { id: 'vnet-a', type: 'azure.virtualNetwork',
          config: { address_spaces: ['10.0.0.0/16'] } },
        { id: 'vnet-b', type: 'azure.virtualNetwork',
          config: { address_spaces: ['10.1.0.0/16'] } },
      ],
      connections: [{
        id: 'peer-1', type: 'azure.virtualNetworkPeering',
        from: 'vnet-a', to: 'vnet-b',
        config: { allow_forwarded_traffic: true,
                  allow_gateway_transit: true, use_remote_gateways: true },
      }],
    });
    const peer = resources.find((r) => r.kind === 'peering')!;
    expect(peer.peeringLocal).toMatchObject({
      allowForwardedTraffic: true, allowGatewayTransit: true,
      useRemoteGateways: false,
    });
    expect(peer.peeringRemote).toMatchObject({
      allowForwardedTraffic: true, allowGatewayTransit: false,
      useRemoteGateways: true,
    });
  });
});

describe('exports: Bicep two-way + hybrid/NVA, Terraform, Markdown', () => {
  function design(): LabResource[] {
    const { resources } = hybridDesign();
    const s = useStore.getState();
    s.add('vnet');
    const vnetB = useStore.getState().resources.at(-1)!;
    s.add('peering');
    const peer = useStore.getState().resources.at(-1)!;
    s.update(peer.id, {
      peeringLocal: {
        allowVirtualNetworkAccess: true, allowForwardedTraffic: true,
        allowGatewayTransit: true, useRemoteGateways: false,
      },
      peeringRemote: {
        allowVirtualNetworkAccess: true, allowForwardedTraffic: false,
        allowGatewayTransit: false, useRemoteGateways: true,
      },
    });
    s.add('nva');
    void vnetB;
    return useStore.getState().resources.length ? useStore.getState().resources : resources;
  }

  it('Bicep emits both peering directions with directional flags', () => {
    const bicep = designToBicep('Hybrid', design());
    expect(bicep).toContain('virtualNetworkPeerings@2024-05-01');
    expect(bicep).toContain('Reverse');
    expect(bicep).toContain('allowGatewayTransit: true');
    expect(bicep).toContain('useRemoteGateways: true');
    expect(bicep).toContain('allowForwardedTraffic: false');
  });

  it('Bicep emits gateway/LNG/connection/NVA honestly', () => {
    const bicep = designToBicep('Hybrid', design());
    expect(bicep).toContain('Microsoft.Network/virtualNetworkGateways@2023-11-01');
    expect(bicep).toContain("name: 'VpnGw1AZ'");
    expect(bicep).toContain("gatewayType: 'Vpn'");
    expect(bicep).toContain('Microsoft.Network/localNetworkGateways@2023-11-01');
    expect(bicep).toContain("gatewayIpAddress: '203.0.113.1'");
    expect(bicep).toContain("addressPrefixes: ['192.168.10.0/24']");
    expect(bicep).toContain('Microsoft.Network/connections@2023-11-01');
    expect(bicep).toContain("connectionType: 'IPsec'");
    expect(bicep).toContain('sharedKey: vpnSharedKey');
    expect(bicep).toContain('@secure()');
    expect(bicep).toContain('enableIPForwarding: true');
    // Public IP is not in the design: TODO, never invented.
    expect(bicep).toContain('TODO: publicIPAddress MISSING');
  });

  it('Terraform emits both peering directions', () => {
    const tf = designToTerraform('Hybrid', design());
    expect(tf).toContain('azurerm_virtual_network_peering');
    expect(tf).toContain('_reverse');
    expect(tf).toContain('allow_gateway_transit        = true');
    expect(tf).toContain('use_remote_gateways          = true');
  });

  it('Markdown describes hybrid pieces + directional peering', () => {
    const md = designToMarkdown({
      projectName: 'Hybrid', resources: design(), meta: defaultMeta,
      generatedAt: new Date('2026-12-27T00:00:00Z'),
    });
    expect(md).toContain('VPN Gateway');
    expect(md).toContain('GatewaySubnet present');
    expect(md).toContain('192.168.10.0/24');
    expect(md).toContain('tunnel connected');
    expect(md).toContain('local→remote:');
    expect(md).toContain('remote→local:');
    expect(md).toContain('IP forwarding on');
  });
});
