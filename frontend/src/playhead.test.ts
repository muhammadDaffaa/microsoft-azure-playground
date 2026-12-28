import { describe, expect, it } from 'vitest';
import {
  activeHopIds, containmentChain, directHopIds, hierarchySegments, hopLabel,
} from './playhead';
import { defaultLab } from './topology';
import { cloneMeta, defaultMeta } from './parity';
import type { LabResource } from './types';

describe('playhead hop highlight', () => {
  it('direct ids are the event from/to that exist on canvas', () => {
    const ev = { kind: 'packet', from_resource: 'nic-a', to_resource: 'gone', explanation: '' };
    expect([...directHopIds(defaultLab, ev)]).toEqual(['nic-a']);
    expect(directHopIds(defaultLab, null).size).toBe(0);
  });

  it('active ids add containment ancestors so subnet/VNet boxes light up', () => {
    const ev = { kind: 'packet', from_resource: 'nic-a', to_resource: 'nic-b', explanation: '' };
    expect([...activeHopIds(defaultLab, ev)].sort()).toEqual(
      ['nic-a', 'nic-b', 'sn-app', 'sn-web', 'vnet-a'],
    );
  });

  it('NSG hop also highlights the associated NSG; route hop the route table', () => {
    const nsgEv = { kind: 'nsg-evaluation', from_resource: 'nic-a', to_resource: 'sn-app', explanation: '' };
    expect(activeHopIds(defaultLab, nsgEv).has('nsg-app')).toBe(true);
    const withRt: LabResource[] = defaultLab.map((r) =>
      r.id === 'sn-app' ? { ...r, routeTableId: 'rt-1' } : r);
    withRt.push({ id: 'rt-1', kind: 'routeTable', name: 'rt-1', parentId: 'sn-app', routes: [], x: 0, y: 0 });
    const routeEv = { kind: 'route-selection', from_resource: 'sn-app', to_resource: 'nic-b', explanation: '' };
    expect(activeHopIds(withRt, routeEv).has('rt-1')).toBe(true);
    // A packet hop does not pull in associations it did not evaluate.
    const packetEv = { kind: 'packet', from_resource: 'nic-a', to_resource: 'sn-app', explanation: '' };
    expect(activeHopIds(defaultLab, packetEv).has('nsg-app')).toBe(false);
  });

  it('containment chain is root-first and cycle-safe', () => {
    expect(containmentChain(defaultLab, 'nic-b').map((r) => r.id))
      .toEqual(['vnet-a', 'sn-app', 'nic-b']);
    const loop: LabResource[] = [
      { id: 'a', kind: 'subnet', name: 'a', parentId: 'b', x: 0, y: 0 },
      { id: 'b', kind: 'vnet', name: 'b', parentId: 'a', x: 0, y: 0 },
    ];
    expect(containmentChain(loop, 'a').map((r) => r.id)).toEqual(['b', 'a']);
    expect(containmentChain(defaultLab, null)).toEqual([]);
  });
});

describe('hierarchy breadcrumb segments', () => {
  it('MG -> subscription -> RG -> region -> containment, last is current', () => {
    const segs = hierarchySegments(cloneMeta(defaultMeta), defaultLab, 'nic-b');
    expect(segs.map((s) => `${s.kind}:${s.label}`)).toEqual([
      'Management group:Landing Zones',
      'Subscription:Production',
      'Resource group:rg-app-prod',
      'Region:indonesiacentral',
      'Virtual network:vnet-a',
      'Subnet:sn-app',
      'Virtual machine:vm-app',
    ]);
    expect(segs.filter((s) => s.current)).toHaveLength(1);
    expect(segs[segs.length - 1].current).toBe(true);
  });

  it('no selection stops at region; governance-only omits containment', () => {
    const meta = cloneMeta(defaultMeta);
    expect(hierarchySegments(meta, defaultLab, null)).toHaveLength(4);
    const gov = hierarchySegments(meta, defaultLab, 'nic-b', 'Indonesia Central', false);
    expect(gov.map((s) => s.label)).toEqual(
      ['Landing Zones', 'Production', 'rg-app-prod', 'Indonesia Central'],
    );
  });
});

describe('hop label', () => {
  it('names the hop position and resolved resource names', () => {
    const ev = { kind: 'nsg-evaluation', from_resource: 'nic-a', to_resource: 'sn-app', explanation: '' };
    expect(hopLabel(defaultLab, ev, 2, 9))
      .toBe('Hop 3 of 9: nsg-evaluation — vm-web → sn-app');
    expect(hopLabel(defaultLab, null, -1, 0)).toBe('No hop selected');
  });
});
