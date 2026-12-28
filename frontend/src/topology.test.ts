import { beforeEach, describe, expect, it } from 'vitest';
import {
  defaultDenyRule, defaultLab, fromSimcoreTopology, isResultStale, nextId,
  parseProjectDocument, toProjectDocument, toSimcoreTopology, topologyFingerprint,
} from './topology';
import { selectStale, useStore } from './store';

beforeEach(() => {
  useStore.getState().replaceAll(defaultLab.map((r) => ({ ...r, rules: r.rules?.map((x) => ({ ...x })) })));
});

describe('toSimcoreTopology', () => {
  it('maps the default lab incl. NSG resource + subnet nsg_id association', () => {
    const t = toSimcoreTopology(defaultLab);
    expect(t.resources).toHaveLength(6);
    expect(t.resources[0]).toEqual({
      id: 'vnet-a', type: 'azure.virtualNetwork',
      config: { address_spaces: ['10.0.0.0/16'] },
    });
    expect(t.resources.find((r) => r.id === 'sn-app')).toEqual({
      id: 'sn-app', type: 'azure.subnet', parent_id: 'vnet-a',
      // Subnet name is semantic (GatewaySubnet requirement).
      name: 'sn-app',
      config: { prefix: '10.0.2.0/24', nsg_id: 'nsg-app' },
    });
    // NSG is top-level (canvas nesting must not leak as parent_id), rules carried.
    expect(t.resources.find((r) => r.id === 'nsg-app')).toEqual({
      id: 'nsg-app', type: 'azure.networkSecurityGroup', config: { rules: [] },
    });
    expect(t.resources.find((r) => r.id === 'nic-a')).toEqual({
      id: 'nic-a', type: 'azure.networkInterface', parent_id: 'sn-web',
      config: { private_ip: '10.0.1.4' },
    });
  });

  it('carries custom NSG rules verbatim', () => {
    const resources = defaultLab.map((r) =>
      r.id === 'nsg-app' ? { ...r, rules: [defaultDenyRule([])] } : r);
    const nsg = toSimcoreTopology(resources).resources.find((r) => r.id === 'nsg-app');
    expect(nsg?.config).toEqual({
      rules: [{
        name: 'DenyAllInbound', priority: 100, direction: 'inbound', access: 'Deny',
        protocol: '*', source: '*', destination: '*', source_port: '*', destination_port: '*',
      }],
    });
  });

  it('Phase 4 VM config persists through topology + project round-trip', () => {
    const resources = defaultLab.map((r) => r.id === 'nic-a'
      ? { ...r, os: 'Windows', size: 'Standard_D4s_v5', powerState: 'stopped',
          osDiskType: 'Standard SSD', osDiskSizeGb: 128,
          privateIpAllocation: 'Dynamic', nsgId: 'nsg-app' } : r);
    const nic = toSimcoreTopology(resources).resources.find((r) => r.id === 'nic-a');
    expect(nic?.config).toMatchObject({
      os: 'Windows', size: 'Standard_D4s_v5', power_state: 'stopped',
      os_disk_type: 'Standard SSD', os_disk_size_gb: 128,
      private_ip_allocation: 'Dynamic', nsg_id: 'nsg-app',
    });
    const back = parseProjectDocument(
      JSON.stringify(toProjectDocument('x', resources)));
    const vm = back.resources.find((r) => r.id === 'nic-a');
    expect(vm).toMatchObject({
      os: 'Windows', size: 'Standard_D4s_v5', powerState: 'stopped',
      osDiskType: 'Standard SSD', osDiskSizeGb: 128,
      privateIpAllocation: 'Dynamic', nsgId: 'nsg-app',
    });
  });

  it('defaultDenyRule bumps priority past collisions', () => {
    expect(defaultDenyRule([defaultDenyRule([])]).priority).toBe(110);
  });

  it('nextId avoids collisions', () => {
    expect(nextId('vm', defaultLab)).toBe('vm-3');
    expect(nextId('nsg', defaultLab)).toBe('nsg-2');
  });
});

describe('project document (schema v3) + import', () => {
  it('builds {name, schema_version:3, topology, layout} and round-trips', () => {
    const doc = toProjectDocument('Basic VNet lab', defaultLab);
    expect(doc.schema_version).toBe(3);
    expect(doc.topology.resources).toHaveLength(6);
    expect(Object.keys(doc.layout)).toHaveLength(6);
    expect(doc.layout['nsg-app']).toEqual({ x: 40, y: 140, name: 'nsg-app', parentId: 'sn-app' });
    const back = parseProjectDocument(JSON.stringify(doc));
    expect(back.name).toBe('Basic VNet lab');
    expect(back.resources.find((r) => r.id === 'sn-app')?.nsgId).toBe('nsg-app');
    expect(back.resources.find((r) => r.id === 'nsg-app')?.parentId).toBe('sn-app');
  });

  it('imports a bare simcore topology, rebuilding NSG association + nesting', () => {
    const resources = fromSimcoreTopology(toSimcoreTopology(defaultLab));
    expect(resources.find((r) => r.id === 'sn-app')?.nsgId).toBe('nsg-app');
    expect(resources.find((r) => r.id === 'nsg-app')?.parentId).toBe('sn-app');
    expect(resources.find((r) => r.id === 'nic-b')?.privateIp).toBe('10.0.2.4');
    const parsed = parseProjectDocument(
      JSON.stringify({ name: 'x', schema_version: 3, topology: toSimcoreTopology(defaultLab) }),
    );
    expect(parsed.resources).toHaveLength(6);
  });

  it('rejects unrecognised documents', () => {
    expect(() => parseProjectDocument('{"hello":1}')).toThrow(/Unrecognised/);
  });
});

describe('stale-result logic', () => {
  it('topology edits stale a result; layout moves and renames do not', () => {
    const s = useStore.getState();
    const fp = topologyFingerprint(s.resources);
    s.setResult({ outcome: 'delivered', explanation: 'ok', events: [] }, fp);
    expect(selectStale(useStore.getState())).toBe(false);
    expect(isResultStale(useStore.getState().resources, fp)).toBe(false);

    useStore.getState().move('nic-a', 99, 99); // layout only
    useStore.getState().update('nic-a', { name: 'renamed' }); // not in topology
    expect(selectStale(useStore.getState())).toBe(false);

    useStore.getState().addRule('nsg-app'); // semantic edit
    expect(selectStale(useStore.getState())).toBe(true);

    useStore.getState().resetSim();
    expect(selectStale(useStore.getState())).toBe(false);
  });
});

describe('simulation store', () => {
  it('steps through server events and stops at the end', () => {
    const s = useStore.getState();
    s.setResult({
      outcome: 'delivered', explanation: 'ok',
      events: [{ kind: 'a', explanation: '1' }, { kind: 'b', explanation: '2' }],
    });
    expect(useStore.getState().playhead).toBe(0);
    s.step(); s.step();
    expect(useStore.getState().playhead).toBe(1);
    s.resetSim();
    expect(useStore.getState().result).toBeNull();
  });

  it('inspector edits and NSG rule edits flow into topology', () => {
    const s = useStore.getState();
    s.update('nic-a', { privateIp: '10.0.1.9' });
    s.addRule('nsg-app');
    s.updateRule('nsg-app', 0, { name: 'DenyWeb', source: '10.0.1.0/24' });
    const t = toSimcoreTopology(useStore.getState().resources);
    expect(t.resources.find((r) => r.id === 'nic-a')?.config)
      .toEqual({ private_ip: '10.0.1.9' });
    const rules = (t.resources.find((r) => r.id === 'nsg-app')?.config as { rules: { name: string }[] }).rules;
    expect(rules[0].name).toBe('DenyWeb');
    s.removeRule('nsg-app', 0);
    expect(useStore.getState().resources.find((r) => r.id === 'nsg-app')?.rules).toEqual([]);
  });

  it('deleting an NSG clears subnet association; deleting a subnet cascades', () => {
    useStore.getState().remove('nsg-app');
    expect(useStore.getState().resources.find((r) => r.id === 'sn-app')?.nsgId).toBeUndefined();
    useStore.getState().remove('sn-web');
    expect(useStore.getState().resources.some((r) => r.id === 'nic-a')).toBe(false);
  });

  it('adding an NSG associates it to a subnet without one', () => {
    useStore.getState().add('nsg');
    const resources = useStore.getState().resources;
    const added = resources[resources.length - 1];
    expect(added.kind).toBe('nsg');
    expect(resources.find((r) => r.id === 'sn-web')?.nsgId).toBe(added.id);
  });

  it('Phase 6 route table + peering round-trip through topology/project', () => {
    const s = useStore.getState();
    s.add('vnet'); // vnet-2, second VNet for the peering
    s.add('routeTable');
    const rt = useStore.getState().resources.at(-1)!;
    expect(rt.kind).toBe('routeTable');
    // Associated to the first subnet without one.
    expect(useStore.getState().resources.find((r) => r.id === 'sn-web')?.routeTableId)
      .toBe(rt.id);
    s.addRoute(rt.id);
    s.updateRoute(rt.id, 0, {
      name: 'ViaHub', prefix: '10.2.0.0/16',
      next_hop_type: 'VirtualAppliance', next_hop_ip: '10.0.1.10',
    });
    s.add('peering');
    const peer = useStore.getState().resources.at(-1)!;
    expect(peer.kind).toBe('peering');
    s.update(peer.id, {
      peeringLocal: {
        allowVirtualNetworkAccess: true, allowForwardedTraffic: true,
        allowGatewayTransit: true, useRemoteGateways: false,
      },
      peeringRemote: {
        allowVirtualNetworkAccess: true, allowForwardedTraffic: true,
        allowGatewayTransit: false, useRemoteGateways: true,
      },
    });
    const resources = useStore.getState().resources;
    const t = toSimcoreTopology(resources);
    // Peering is a connection, never a resource.
    expect(t.resources.some((r) => r.id === peer.id)).toBe(false);
    expect(t.connections).toEqual([{
      id: peer.id, type: 'azure.virtualNetworkPeering',
      from: 'vnet-a', to: peer.remoteVnetId,
      config: {
        from: {
          allow_virtual_network_access: true,
          allow_forwarded_traffic: true,
          allow_gateway_transit: true,
          use_remote_gateways: false,
        },
        to: {
          allow_virtual_network_access: true,
          allow_forwarded_traffic: true,
          allow_gateway_transit: false,
          use_remote_gateways: true,
        },
      },
    }]);
    expect(t.resources.find((r) => r.id === rt.id)?.config).toEqual({
      routes: [{
        name: 'ViaHub', prefix: '10.2.0.0/16',
        next_hop_type: 'VirtualAppliance', next_hop_ip: '10.0.1.10',
      }],
    });
    expect(t.resources.find((r) => r.id === 'sn-web')?.config)
      .toMatchObject({ route_table_id: rt.id });
    // Project document round-trip preserves both kinds + flags.
    const doc = toProjectDocument('phase6', resources);
    const back = parseProjectDocument(JSON.stringify(doc)).resources;
    expect(back.find((r) => r.id === rt.id)?.routes?.[0].name).toBe('ViaHub');
    expect(back.find((r) => r.id === 'sn-web')?.routeTableId).toBe(rt.id);
    const peerBack = back.find((r) => r.id === peer.id);
    expect(peerBack?.kind).toBe('peering');
    expect(peerBack?.peeringLocal).toEqual({
      allowVirtualNetworkAccess: true, allowForwardedTraffic: true,
      allowGatewayTransit: true, useRemoteGateways: false,
    });
    expect(peerBack?.peeringRemote).toEqual({
      allowVirtualNetworkAccess: true, allowForwardedTraffic: true,
      allowGatewayTransit: false, useRemoteGateways: true,
    });
    // Deleting the remote VNet removes the dangling peering.
    s.remove(peer.remoteVnetId!);
    expect(useStore.getState().resources.some((r) => r.id === peer.id)).toBe(false);
    // Deleting the route table clears the subnet association.
    s.remove(rt.id);
    expect(useStore.getState().resources.find((r) => r.id === 'sn-web')?.routeTableId)
      .toBeUndefined();
  });

  it('preserves subnet service endpoints through simcore round-trip', () => {
    const endpoints = [{ service: 'Microsoft.Storage',
      prefixes: ['203.0.113.0/24'] }];
    const resources = defaultLab.map((r) =>
      r.id === 'sn-app' ? { ...r, serviceEndpoints: endpoints } : r);
    const t = toSimcoreTopology(resources);
    expect(t.resources.find((r) => r.id === 'sn-app')?.config)
      .toMatchObject({ service_endpoints: endpoints });
    const back = fromSimcoreTopology(t);
    expect(back.find((r) => r.id === 'sn-app')?.serviceEndpoints)
      .toEqual(endpoints);
    // Project document (save/draft) round-trip keeps them too.
    const doc = toProjectDocument('lab', resources);
    const restored = parseProjectDocument(JSON.stringify(doc)).resources;
    expect(restored.find((r) => r.id === 'sn-app')?.serviceEndpoints)
      .toEqual(endpoints);
  });
});
