import { describe, expect, it } from 'vitest';
import {
  decisionCards, derivePhases, deriveVerdict, packetDiff,
} from './packetFlow';
import type { SimEvent, SimResult } from './types';

const ev = (partial: Partial<SimEvent>): SimEvent => ({
  kind: 'hop', explanation: '', ...partial,
});

describe('derivePhases', () => {
  it('groups events into ordered phases with pass/fail state', () => {
    const phases = derivePhases([
      ev({ kind: 'dns', decision: 'resolved' }),
      ev({ kind: 'nsg-evaluation', decision: 'allow', evaluated: { scope: 'outbound' } }),
      ev({ kind: 'route-selection', decision: 'forward' }),
      ev({ kind: 'firewall-evaluation', decision: 'deny', resulting_state: 'dropped' }),
      ev({ kind: 'outcome', decision: 'denied' }),
    ]);
    expect(phases.map((p) => p.id)).toEqual(
      ['dns', 'nsg-outbound', 'route', 'firewall', 'endpoint']);
    expect(phases.find((p) => p.id === 'firewall')?.status).toBe('fail');
    expect(phases.find((p) => p.id === 'dns')?.firstIndex).toBe(0);
    expect(phases.find((p) => p.id === 'route')?.indices).toEqual([2]);
  });

  it('marks everything after stateful-return as Reply', () => {
    const phases = derivePhases([
      ev({ kind: 'nsg-evaluation', decision: 'allow', evaluated: { scope: 'inbound' } }),
      ev({ kind: 'stateful-return', decision: 'allow' }),
      ev({ kind: 'route-selection', decision: 'forward' }),
      ev({ kind: 'outcome', decision: 'delivered' }),
    ]);
    expect(phases.map((p) => p.id)).toEqual(['nsg-inbound', 'reply']);
    expect(phases[1].indices).toEqual([1, 2, 3]);
  });

  it('returns no phases for no events', () => {
    expect(derivePhases([])).toEqual([]);
  });
});

describe('packetDiff', () => {
  const events = [
    ev({ packet: { protocol: 'tcp', src_ip: '10.0.1.4', dst_ip: '8.8.8.8', src_port: 12345, dst_port: 443 } }),
    ev({ packet: { protocol: 'tcp', src_ip: '20.0.0.9', dst_ip: '8.8.8.8', src_port: 12345, dst_port: 443 } }),
  ];

  it('highlights only fields that changed vs the previous packet', () => {
    const fields = packetDiff(events, 1);
    const src = fields.find((f) => f.key === 'src_ip');
    expect(src).toMatchObject({ value: '20.0.0.9', previous: '10.0.1.4', changed: true });
    expect(fields.find((f) => f.key === 'dst_ip')?.changed).toBe(false);
  });

  it('first packet has no previous and nothing marked changed', () => {
    const fields = packetDiff(events, 0);
    expect(fields.every((f) => !f.changed && f.previous === null)).toBe(true);
  });

  it('returns empty when the event carries no packet', () => {
    expect(packetDiff([ev({})], 0)).toEqual([]);
  });
});

describe('decisionCards', () => {
  it('builds a routing card from the evaluated route', () => {
    const cards = decisionCards(ev({
      kind: 'route-selection',
      evaluated: {
        route: { prefix: '0.0.0.0/0', next_hop_type: 'VirtualAppliance', next_hop_ip: '10.0.2.4', source: 'User' },
        candidates: [{}, {}, {}],
      },
    }));
    expect(cards).toHaveLength(1);
    expect(cards[0].title).toBe('Routing decision');
    expect(cards[0].lines.join(' ')).toContain('VirtualAppliance');
    expect(cards[0].lines.join(' ')).toContain('3 candidate');
  });

  it('builds NSG cards with rule name, priority and scope', () => {
    const cards = decisionCards(ev({
      kind: 'nsg-evaluation',
      evaluated: {
        scope: 'outbound',
        trace: [{ scope: 'subnet', decision: 'deny', rule: { name: 'DenyInternet', priority: 100 } }],
      },
    }));
    expect(cards[0].title).toBe('NSG decision');
    expect(cards[0].lines.join(' ')).toContain('DenyInternet');
    expect(cards[0].lines.join(' ')).toContain('priority 100');
  });

  it('returns no cards without evaluated data', () => {
    expect(decisionCards(ev({}))).toEqual([]);
    expect(decisionCards(null)).toEqual([]);
  });
});

describe('deriveVerdict', () => {
  const result = (partial: Partial<SimResult>): SimResult => ({
    outcome: 'denied', explanation: 'why', events: [], ...partial,
  });

  it('finds the stop point at the denying event', () => {
    const verdict = deriveVerdict(result({
      events: [
        ev({ kind: 'route-selection', decision: 'forward', from_resource: 'subnet-a', to_resource: 'subnet-b' }),
        ev({ kind: 'nsg-evaluation', decision: 'deny', from_resource: 'vm-a', to_resource: 'subnet-a', resulting_state: 'dropped' }),
        ev({ kind: 'outcome', decision: 'denied' }),
      ],
    }));
    expect(verdict.ok).toBe(false);
    expect(verdict.headline).toContain('Blocked');
    expect(verdict.stopResourceId).toBe('subnet-a');
    expect(verdict.stopIndex).toBe(1);
  });

  it('delivered runs report allowed with the destination as stop point', () => {
    const verdict = deriveVerdict(result({
      outcome: 'delivered',
      events: [ev({ kind: 'outcome', decision: 'delivered', to_resource: 'vm-b' })],
    }));
    expect(verdict.ok).toBe(true);
    expect(verdict.stopResourceId).toBe('vm-b');
  });
});
