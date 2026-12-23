import { describe, expect, it } from 'vitest';
import {
  addNicToAsg, addUdrRoute, associateRouteTable, buildNsgAnswers, initialControls,
  labCanvasResources, labComplete, loadCompleted, loadMvpCompleted,
  mergeCanvasIntoLabTopology, resourceCidr, runLabel, saveCompleted,
  saveMvpCompleted, scenarioCanvasResources, setLocalNetworkPrefixes,
  setResourceCidr, setTunnelState, topologySummary, tunnelState,
  unmappedNodeCount, type ScenarioDetail, type SimTopology,
} from './labs';
import type { LabResource } from './types';

const detail = (over: Partial<ScenarioDetail> = {}): ScenarioDetail => ({
  id: 'sqli-waf', title: 'SQLi, no WAF', question: 'q', objective: 'o',
  controlsAvailable: ['waf', 'private_endpoint', 'private_dns_linked'],
  initialState: {
    nodes: [
      { id: 'appgw', service: 'application-gateway-v2' },
      { id: 'hub-vnet', service: 'virtual-network' },
      { id: 'spoke-vnet', service: 'virtual-network' },
    ],
    controls: { waf: false, private_endpoint: true },
  },
  ...over,
});

describe('labs parity helpers', () => {
  it('initial controls come from scenario state, dns defaults on', () => {
    expect(initialControls(detail())).toEqual({
      waf: false, private_endpoint: true, private_dns_linked: true,
    });
  });

  it('only virtual-network nodes map to canvas, CIDR stays MISSING (empty)', () => {
    const res = scenarioCanvasResources(detail());
    expect(res.map((r) => r.name)).toEqual(['hub-vnet', 'spoke-vnet']);
    expect(res.every((r) => r.kind === 'vnet' && r.addressSpace === '')).toBe(true);
    expect(unmappedNodeCount(detail())).toBe(1);
  });

  it('no VNet nodes -> nothing loadable, all unmapped', () => {
    const d = detail({ initialState: { nodes: [{ id: 'app', service: 'app-service' }] } });
    expect(scenarioCanvasResources(d)).toEqual([]);
    expect(unmappedNodeCount(d)).toBe(1);
  });

  it('completion needs reveal + all quiz correct', () => {
    const quiz = [{ correct: 'a' }, { correct: 'b' }];
    expect(labComplete(false, quiz, { 0: 'a', 1: 'b' })).toBe(false);
    expect(labComplete(true, quiz, { 0: 'a' })).toBe(false);
    expect(labComplete(true, quiz, { 0: 'a', 1: 'x' })).toBe(false);
    expect(labComplete(true, quiz, { 0: 'a', 1: 'b' })).toBe(true);
    expect(labComplete(true, undefined, {})).toBe(true);
  });

  it('completed set round-trips and tolerates junk', () => {
    const store = new Map<string, string>();
    const fake = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => { store.set(k, v); },
    };
    saveCompleted(fake, ['a', 'a', 'b']);
    expect(loadCompleted(fake)).toEqual(['a', 'b']);
    store.set('pg-labs-completed', 'not json');
    expect(loadCompleted(fake)).toEqual([]);
  });
});

/** Lab 4-7 style topology: supported canvas resources + panel-only
 *  route table / peering / LNG / VPN connection + connections. */
const labTopo = (): SimTopology => ({
  resources: [
    { id: 'hub', type: 'azure.virtualNetwork', config: { address_spaces: ['10.0.0.0/16'] } },
    {
      id: 'sn-spoke', type: 'azure.subnet', parent_id: 'hub',
      config: { prefix: '10.0.1.0/24', route_table_id: 'rt-1', nsg_id: 'nsg-1' },
    },
    { id: 'nic-a', type: 'azure.networkInterface', parent_id: 'sn-spoke', config: { private_ip: '10.0.1.4' } },
    { id: 'nsg-1', type: 'azure.networkSecurityGroup', config: { rules: [] } },
    { id: 'rt-1', type: 'azure.routeTable', config: { routes: [] } },
    { id: 'peer-1', type: 'azure.virtualNetworkPeering', config: { allow_forwarded_traffic: false } },
    { id: 'lng-1', type: 'azure.localNetworkGateway', config: { address_prefixes: [] } },
    { id: 'conn-1', type: 'azure.vpnConnection', config: { tunnel_state: 'Disconnected' } },
  ],
  connections: [{ from: 'hub', to: 'lng-1', kind: 'vpn' }],
});

describe('M3 MVP lab topology helpers', () => {
  it('only supported resources load to canvas', () => {
    const res = labCanvasResources(labTopo());
    expect(res.map((r) => r.id)).toEqual(['hub', 'sn-spoke', 'nic-a', 'nsg-1']);
    expect(res.find((r) => r.id === 'sn-spoke')?.nsgId).toBe('nsg-1');
  });

  it('canvas merge preserves unsupported resources, connections, extra config', () => {
    const canvas: LabResource[] = [
      { id: 'hub', kind: 'vnet', name: 'hub', addressSpace: '10.9.0.0/16', x: 0, y: 0 },
      // NSG association removed on canvas; prefix edited.
      { id: 'sn-spoke', kind: 'subnet', name: 'sn-spoke', parentId: 'hub', prefix: '10.9.1.0/24', x: 0, y: 0 },
      { id: 'nic-a', kind: 'vm', name: 'nic-a', parentId: 'sn-spoke', privateIp: '10.9.1.4', x: 0, y: 0 },
      { id: 'vm-new', kind: 'vm', name: 'vm-new', parentId: 'sn-spoke', privateIp: '10.9.1.5', x: 0, y: 0 },
      // nsg-1 deleted on canvas
    ];
    const merged = mergeCanvasIntoLabTopology(labTopo(), canvas);
    const byId = Object.fromEntries(merged.resources.map((r) => [r.id, r]));
    expect(byId.hub.config.address_spaces).toEqual(['10.9.0.0/16']);
    expect(byId['sn-spoke'].config.prefix).toBe('10.9.1.0/24');
    expect(byId['sn-spoke'].config.route_table_id).toBe('rt-1'); // preserved
    expect(byId['sn-spoke'].config.nsg_id).toBeUndefined(); // canvas removal wins
    expect(byId['nsg-1']).toBeUndefined();
    expect(byId['vm-new']).toBeDefined();
    expect(byId['rt-1'].type).toBe('azure.routeTable');
    expect(byId['peer-1'].config.allow_forwarded_traffic).toBe(false);
    expect(byId['lng-1']).toBeDefined();
    expect(byId['conn-1'].config.tunnel_state).toBe('Disconnected');
    expect(merged.connections).toEqual([{ from: 'hub', to: 'lng-1', kind: 'vpn' }]);
  });

  it('guided configuration actions edit config only, immutably', () => {
    const t0 = labTopo();
    const t1 = associateRouteTable(t0, 'sn-spoke', 'rt-1');
    expect(t1.resources[1].config.route_table_id).toBe('rt-1');

    const t2 = addUdrRoute(t1, 'rt-1', {
      name: 'to-onprem', address_prefix: '192.168.0.0/16',
      next_hop_type: 'VirtualAppliance', next_hop_ip_address: '10.0.0.4',
    });
    expect(t2.resources[4].config.routes).toEqual([{
      name: 'to-onprem', prefix: '192.168.0.0/16',
      next_hop_type: 'VirtualAppliance', next_hop_ip: '10.0.0.4',
    }]);
    // Same name replaces, does not duplicate.
    const t3 = addUdrRoute(t2, 'rt-1', {
      name: 'to-onprem', address_prefix: '192.168.1.0/24', next_hop_type: 'VirtualNetworkGateway',
    });
    expect(t3.resources[4].config.routes).toHaveLength(1);

    expect(resourceCidr(t0.resources[0])).toBe('10.0.0.0/16');
    expect(setResourceCidr(t0, 'hub', '10.1.0.0/16').resources[0].config.address_spaces)
      .toEqual(['10.1.0.0/16']);
    expect(setResourceCidr(t0, 'sn-spoke', '10.0.2.0/24').resources[1].config.prefix)
      .toBe('10.0.2.0/24');

    const t4 = setLocalNetworkPrefixes(t0, 'lng-1', ['192.168.0.0/16']);
    expect(t4.resources[6].config.address_prefixes).toEqual(['192.168.0.0/16']);
    const t5 = setTunnelState(t0, 'conn-1', 'Connected');
    expect(tunnelState(t5.resources[7])).toBe('connected');
    // Original untouched.
    expect(t0.resources[4].config.routes).toEqual([]);
    expect(t0.resources[7].config.tunnel_state).toBe('Disconnected');
  });

  it('addNicToAsg adds membership immutably, dedupes, preserves config', () => {
    const t0 = labTopo();
    t0.resources.push(
      { id: 'asg-web', type: 'azure.applicationSecurityGroup', config: {} },
      { id: 'asg-db', type: 'azure.applicationSecurityGroup', config: {} },
    );
    const nic = (t: SimTopology) => t.resources.find((r) => r.id === 'nic-a')!;

    // No asg_ids yet: created, other NIC config preserved.
    const t1 = addNicToAsg(t0, 'nic-a', 'asg-web');
    expect(nic(t1).config.asg_ids).toEqual(['asg-web']);
    expect(nic(t1).config.private_ip).toBe('10.0.1.4');
    expect(t1.connections).toEqual(t0.connections);
    expect(t1.resources).toHaveLength(t0.resources.length);
    // Original untouched (no shared mutation).
    expect(nic(t0).config.asg_ids).toBeUndefined();
    expect(t1).not.toBe(t0);
    expect(nic(t1)).not.toBe(nic(t0));

    // Appends after existing memberships, keeping order.
    const t2 = addNicToAsg(t1, 'nic-a', 'asg-db');
    expect(nic(t2).config.asg_ids).toEqual(['asg-web', 'asg-db']);
    expect(nic(t1).config.asg_ids).toEqual(['asg-web']);

    // Dedupe: re-adding an existing ASG does not duplicate it.
    expect(nic(addNicToAsg(t2, 'nic-a', 'asg-web')).config.asg_ids)
      .toEqual(['asg-web', 'asg-db']);
    // Pre-existing duplicates / junk entries are collapsed away.
    const messy = labTopo();
    messy.resources[2].config = {
      private_ip: '10.0.1.4', nsg_id: 'nsg-1',
      asg_ids: ['asg-web', 'asg-web', 42],
    };
    const cleaned = addNicToAsg(messy, 'nic-a', 'asg-db');
    expect(nic(cleaned).config.asg_ids).toEqual(['asg-web', 'asg-db']);
    expect(nic(cleaned).config.nsg_id).toBe('nsg-1');

    // Malformed asg_ids is replaced; unknown NIC / empty ids are no-ops.
    const bad = labTopo();
    bad.resources[2].config = { private_ip: '10.0.1.4', asg_ids: 'asg-web' };
    expect(nic(addNicToAsg(bad, 'nic-a', 'asg-db')).config.asg_ids).toEqual(['asg-db']);
    expect(addNicToAsg(t0, 'nic-missing', 'asg-web')).toEqual(t0);
    expect(addNicToAsg(t0, '', 'asg-web')).toEqual(t0);
    expect(addNicToAsg(t0, 'nic-a', '')).toEqual(t0);
  });

  it('ASG membership survives canvas merge; ASG stays panel-only', () => {
    const t0 = labTopo();
    t0.resources.push(
      { id: 'asg-web', type: 'azure.applicationSecurityGroup', config: {} },
    );
    const withAsg = addNicToAsg(t0, 'nic-a', 'asg-web');
    const canvas: LabResource[] = [
      { id: 'hub', kind: 'vnet', name: 'hub', addressSpace: '10.0.0.0/16', x: 0, y: 0 },
      { id: 'sn-spoke', kind: 'subnet', name: 'sn-spoke', parentId: 'hub', prefix: '10.0.1.0/24', x: 0, y: 0 },
      { id: 'nic-a', kind: 'vm', name: 'nic-a', parentId: 'sn-spoke', privateIp: '10.0.1.4', x: 0, y: 0 },
      { id: 'nsg-1', kind: 'nsg', name: 'nsg-1', x: 0, y: 0 },
    ];
    const merged = mergeCanvasIntoLabTopology(withAsg, canvas);
    const byId = Object.fromEntries(merged.resources.map((r) => [r.id, r]));
    expect(byId['nic-a'].config.asg_ids).toEqual(['asg-web']);
    expect(byId['asg-web'].type).toBe('azure.applicationSecurityGroup');
    const rows = topologySummary(withAsg);
    expect(rows.find((r) => r.id === 'asg-web')?.canvas).toBe(false);
    expect(rows.find((r) => r.id === 'nic-a')?.detail).toContain('ASG asg-web');
  });

  it('summary marks panel-only resources', () => {
    const rows = topologySummary(labTopo());
    expect(rows.find((r) => r.id === 'rt-1')?.canvas).toBe(false);
    expect(rows.find((r) => r.id === 'hub')?.canvas).toBe(true);
    expect(rows.find((r) => r.id === 'sn-spoke')?.detail).toContain('route table rt-1');
  });

  it('NSG answers omit empty fields', () => {
    expect(buildNsgAnswers({ ruleName: '', priority: '', scope: '' })).toBeUndefined();
    expect(buildNsgAnswers({ ruleName: ' DenyAllInbound ', priority: '100', scope: 'sn-app' }))
      .toEqual({ rule_name: 'DenyAllInbound', priority: 100, scope: 'sn-app' });
    expect(buildNsgAnswers({ ruleName: '', priority: 'abc', scope: '' })).toBeUndefined();
  });

  it('MVP completed set uses its own key', () => {
    const store = new Map<string, string>();
    const fake = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => { store.set(k, v); },
    };
    saveCompleted(fake, ['classic-1']);
    saveMvpCompleted(fake, ['mvp-1', 'mvp-1']);
    expect(loadCompleted(fake)).toEqual(['classic-1']);
    expect(loadMvpCompleted(fake)).toEqual(['mvp-1']);
    expect(store.has('pg-mvp-labs-completed')).toBe(true);
  });

  it('run label is compact and includes lab/hash', () => {
    const label = runLabel({
      id: 7, kind: 'mvp_lab', outcome: 'delivered', lab_id: 'lab-1',
      snapshot_hash: 'abcdef012345', engine_version: 'simcore-0.3.0',
    });
    expect(label).toContain('#7');
    expect(label).toContain('lab lab-1');
    expect(label).toContain('hash abcdef01');
  });
});
