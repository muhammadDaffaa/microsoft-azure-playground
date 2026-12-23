import { describe, expect, it } from 'vitest';
import {
  initialControls, labComplete, loadCompleted, saveCompleted,
  scenarioCanvasResources, unmappedNodeCount, type ScenarioDetail,
} from './labs';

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
