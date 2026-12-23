import { describe, expect, it } from 'vitest';
import {
  designToMarkdown, formatGeneratedAt, markdownFilename,
} from './markdownExport';
import { cloneMeta, defaultMeta, type CostEstimate } from './parity';
import { defaultDenyRule, defaultLab } from './topology';
import { costFingerprint, selectCostStale, useStore } from './store';
import type { LabResource } from './types';

const AT = new Date(Date.UTC(2026, 11, 23, 9, 24));

function base() {
  return {
    projectName: 'Basic VNet lab',
    projectId: null,
    resources: defaultLab.map((r) => ({ ...r, rules: r.rules?.map((x) => ({ ...x })) })) as LabResource[],
    meta: cloneMeta(defaultMeta),
    generatedAt: AT,
  };
}

const estimate: CostEstimate = {
  label: 'ESTIMATE', currency: 'USD', region: 'indonesiacentral',
  basis: 'Retail Prices baseline', monthly_total: 42.5,
  priced_nodes: 3, total_nodes: 3, complete: false,
  lines: [
    {
      service: 'virtual-machines', name: 'Virtual Machines', qty: 2,
      status: 'priced', monthly: 40, assumption: 'baseline size',
    },
    {
      service: 'virtual-network', name: 'Virtual Network', qty: 1,
      status: 'unpriced', monthly: null, note: 'no meter found',
    },
  ],
  excluded: 'egress, support', source: 'Azure Retail Prices',
  source_url: 'https://prices.azure.com', fetched_at: '2026-12-23T00:00:00Z',
  stale_cache: false,
};

describe('designToMarkdown', () => {
  it('summarises hierarchy, regions, resources and connections from state', () => {
    const md = designToMarkdown(base());
    expect(md).toContain('# Basic VNet lab');
    expect(md).toContain('Generated: 23 Dec 2026, 09:24 UTC');
    expect(md).toContain('unsaved design');
    expect(md).toContain('Landing Zones (`mg-landing-zones`)');
    expect(md).toContain('Production (`sub-production`)');
    expect(md).toContain('rg-app-prod (`rg-app-prod`), region `indonesiacentral`');
    expect(md).toContain('Azure WAF (AWAF) mode: Prevention');
    expect(md).toContain('Region A (primary): `indonesiacentral`');
    expect(md).toContain('Region B (secondary): `southeastasia`');
    expect(md).toContain('| Virtual Network | vnet-a | `vnet-a` | — | address space 10.0.0.0/16 |');
    expect(md).toContain('prefix 10.0.2.0/24; NSG nsg-app (`nsg-app`)');
    expect(md).toContain('private IP 10.0.1.4; no NSG associated');
    expect(md).toContain('0 custom rule(s)');
    expect(md).toContain('- sn-web (`sn-web`) is contained in vnet-a (`vnet-a`)');
    expect(md).toContain('- vm-web (`nic-a`) is contained in sn-web (`sn-web`)');
    expect(md).toContain('- sn-app (`sn-app`) is associated with NSG nsg-app (`nsg-app`)');
    // NSG canvas nesting must not be reported as containment.
    expect(md).not.toContain('nsg-app (`nsg-app`) is contained in');
    expect(md.endsWith('\n')).toBe(true);
  });

  it('labels absent cost/simulation/lab MISSING and invents no figures', () => {
    const md = designToMarkdown(base());
    expect(md).toContain('MISSING — no cost estimate has been run');
    expect(md).toContain('MISSING — no simulation has been run');
    expect(md).toContain('MISSING — no lab has been run');
    expect(md).not.toMatch(/USD \d/);
    expect(md).not.toContain('/month**');
  });

  it('reports empty config values and dangling parents as MISSING', () => {
    const input = base();
    input.resources = [
      { id: 'v1', kind: 'vnet', name: 'v|1', addressSpace: '', x: 0, y: 0 },
      { id: 's1', kind: 'subnet', name: 's1', parentId: 'gone', prefix: '', x: 0, y: 0 },
    ];
    const md = designToMarkdown(input);
    expect(md).toContain('address space MISSING');
    expect(md).toContain('prefix MISSING');
    expect(md).toContain('MISSING (`gone` not in design)');
    // Pipe in a name is escaped so the table cannot break.
    expect(md).toContain('v\\|1');
  });

  it('lists NSG custom rules verbatim', () => {
    const input = base();
    input.resources = input.resources.map((r) =>
      r.id === 'nsg-app' ? { ...r, rules: [defaultDenyRule([])] } : r);
    const md = designToMarkdown(input);
    expect(md).toContain(
      '1 custom rule(s): DenyAllInbound (priority 100, inbound, Deny, *, *:* → *:* )'
        .replace(' )', ')'),
    );
  });

  it('includes a held cost estimate as ESTIMATE with unpriced MISSING lines', () => {
    const md = designToMarkdown({
      ...base(), projectId: 7,
      cost: { estimate, unpriced: 3 },
    });
    expect(md).toContain('saved project #7');
    expect(md).toContain('**ESTIMATE USD 42.50/month**');
    expect(md).toContain('not a commitment or quote');
    expect(md).toContain('3 subnet/NSG node(s) unpriced');
    expect(md).toContain('incomplete — not every node is priced');
    expect(md).toContain('| Virtual Machines (`virtual-machines`) | 2 | USD 40.00/month |');
    expect(md).toContain('| Virtual Network (`virtual-network`) | 1 | MISSING |');
    expect(md).toContain('no meter found');
    expect(md).toContain('- Excluded: egress, support');
    expect(md).toContain('- Prices fetched: 2026-12-23T00:00:00Z');
    expect(md).not.toContain('**STALE**');
  });

  it('marks a stale cost estimate and stale simulation', () => {
    const md = designToMarkdown({
      ...base(),
      cost: { estimate, unpriced: 0, stale: true },
      simulation: {
        stale: true,
        result: {
          run_id: 12, outcome: 'delivered', explanation: 'ICMP echo reply',
          engine_version: 'simcore-1', snapshot_hash: 'abc123',
          events: [
            {
              kind: 'route-selection', decision: 'vnet-local',
              from_resource: 'nic-a', to_resource: 'nic-b',
              explanation: 'local route',
            },
          ],
        },
      },
    });
    expect(md).toContain('**STALE** — the design or Region A changed');
    expect(md).toContain('Outcome: **delivered** (**STALE**');
    expect(md).toContain('- Run ID: 12');
    expect(md).toContain('1. route-selection — vnet-local nic-a → nic-b: local route');
  });

  it('includes MVP and scenario lab results held in state', () => {
    const mvp = designToMarkdown({
      ...base(),
      lab: {
        kind: 'mvp', title: 'NSG deny lab',
        result: {
          lab_id: 'nsg-deny', passed: true, score: 10, max_score: 10,
          checks: [{ id: 'c1', label: 'Traffic denied', points: 10, passed: true }],
          simulation: { outcome: 'denied', explanation: 'rule matched', events: [] },
          run_id: 3, engine_version: 'simcore-1', snapshot_hash: 'def456',
        },
      },
    });
    expect(mvp).toContain('- Lab: NSG deny lab (`nsg-deny`)');
    expect(mvp).toContain('**Passed** — 10/10 pts');
    expect(mvp).toContain('- ✓ Traffic denied (10 pts)');

    const scenario = designToMarkdown({
      ...base(),
      lab: {
        kind: 'scenario', title: 'Public data lab',
        result: {
          scenario_id: 'public-data', outcome_key: 'breached', run_id: 4,
          log: [{ step: 1, message: 'attacker scans' }],
          grading: {
            prediction: 'safe', expected: 'breached', correct: false,
            weak_area: 'private endpoint',
          },
        },
      },
    });
    expect(scenario).toContain('- Outcome: **breached**');
    expect(scenario).toContain('Prediction: wrong (predicted safe, expected breached)');
    expect(scenario).toContain('weak area: private endpoint');
    expect(scenario).toContain('1. attacker scans');
  });

  it('handles an empty design without fabricating resources', () => {
    const md = designToMarkdown({ ...base(), resources: [] });
    expect(md).toContain('No resources in the current design (0).');
    expect(md).toContain('MISSING — no containment or NSG-association connections');
  });
});

describe('markdown filename / date', () => {
  it('slugifies the project name with the UTC date', () => {
    expect(markdownFilename('Basic VNet lab!', AT)).toBe('basic-vnet-lab-20261223.md');
    expect(markdownFilename('  ', AT)).toBe('azure-playground-design-20261223.md');
    expect(formatGeneratedAt(AT)).toBe('23 Dec 2026, 09:24 UTC');
  });
});

describe('held cost/lab state', () => {
  it('cost staleness follows topology + Region A; replaceAll clears held evidence', () => {
    const s = useStore.getState();
    s.replaceAll(defaultLab.map((r) => ({ ...r })), 'Basic VNet lab', cloneMeta(defaultMeta));
    s.setCost({
      estimate, unpriced: 3,
      fingerprint: costFingerprint(useStore.getState().resources, 'indonesiacentral'),
    });
    s.setLatestLab({
      kind: 'scenario', title: 'x',
      result: { scenario_id: 'x', outcome_key: 'y', log: [], grading: null },
    });
    expect(selectCostStale(useStore.getState())).toBe(false);
    s.setRegion('regionA', 'southeastasia');
    expect(selectCostStale(useStore.getState())).toBe(true);
    s.replaceAll(defaultLab.map((r) => ({ ...r })));
    expect(useStore.getState().cost).toBeNull();
    expect(useStore.getState().latestLab).toBeNull();
  });
});
