import { describe, expect, it } from 'vitest';
import {
  breadcrumbChain, cleanGovernance, effectiveAssignments, resourceRgId,
  rgCounts, scopeChain, setupForRg, type GovernanceState,
} from './governance';
import { defaultMeta } from './parity';
import { defaultLab, parseProjectDocument, toProjectDocument,
  toSimcoreTopology, topologyFingerprint } from './topology';
import { collectCanvasIssues } from './validation';

const h = defaultMeta.hierarchy;
const setup = defaultMeta.setup;

describe('landing zone scope chain', () => {
  it('root -> MG -> subscription -> RG; unknown scope = []', () => {
    expect(scopeChain(h, 'rg-app-prod').map((s) => s.id)).toEqual([
      'mg-root', 'mg-landing-zones', 'sub-production', 'rg-app-prod']);
    expect(scopeChain(h, 'gone')).toEqual([]);
    expect(breadcrumbChain(h, setup).map((s) => s.kind)).toEqual([
      'tenantRoot', 'managementGroup', 'subscription', 'resourceGroup']);
  });

  it('setupForRg derives the coherent chain', () => {
    expect(setupForRg(h, 'rg-hub-network', 'Detection')).toEqual({
      management_group_id: 'mg-platform',
      subscription_id: 'sub-platform',
      resource_group_id: 'rg-hub-network',
      awaf_mode: 'Detection',
    });
    expect(setupForRg(h, 'gone', 'Off')).toBeNull();
  });

  it('resource RG fallback + counts', () => {
    const unbound = { ...defaultLab[3], resourceGroupId: undefined };
    const missing = { ...defaultLab[4], resourceGroupId: 'rg-gone' };
    expect(resourceRgId(unbound, h, setup)).toBe('rg-app-prod');
    expect(resourceRgId(missing, h, setup)).toBe('rg-app-prod');
    const counts = rgCounts(
      [...defaultLab, { ...defaultLab[4], id: 'x', resourceGroupId: 'rg-data-prod' }],
      h, setup);
    expect(counts.get('rg-app-prod')).toBe(6);
    expect(counts.get('rg-data-prod')).toBe(1);
    expect(counts.get('rg-hub-network')).toBe(0);
  });

  it('missing RG is a visible validation issue, unbound is not', () => {
    const issues = collectCanvasIssues(
      [{ ...defaultLab[4], resourceGroupId: 'rg-gone' },
       { ...defaultLab[3], resourceGroupId: undefined }], h);
    const rg = issues.filter((i) => i.code === 'resource-group-missing');
    expect(rg).toHaveLength(1);
    expect(rg[0].resourceId).toBe('nic-b');
  });
});

describe('governance inheritance', () => {
  const gov: GovernanceState = {
    policy_assignments: [
      { id: 'p1', scope_id: 'mg-landing-zones', policy: 'Deny public IP' },
      { id: 'p2', scope_id: 'rg-app-prod', policy: 'Require tag' },
      { id: 'p3', scope_id: 'mg-platform', policy: 'Platform only' },
    ],
    rbac_assignments: [
      { id: 'r1', scope_id: 'mg-root', role: 'Reader', principal: 'ops' },
      { id: 'r2', scope_id: 'sub-production', role: 'Contributor', principal: 'dev' },
    ],
  };

  it('policy/RBAC chains separate, inherited flagged with scope name', () => {
    const eff = effectiveAssignments(gov, h, 'rg-app-prod');
    expect(eff.policy.map((a) => [a.label, a.inherited])).toEqual([
      ['Deny public IP', true], ['Require tag', false]]);
    expect(eff.policy[0].scopeName).toBe('Landing Zones');
    expect(eff.rbac.map((a) => [a.label, a.principal, a.inherited]))
      .toEqual([['Reader', 'ops', true], ['Contributor', 'dev', true]]);
    // Platform policy does not leak into the landing-zone chain.
    expect(eff.policy.some((a) => a.label === 'Platform only')).toBe(false);
  });

  it('cleanGovernance: malformed dropped, unknown scope kept, dupes dropped', () => {
    const cleaned = cleanGovernance({
      policy_assignments: [
        { id: 'p1', scope_id: 'gone', policy: 'Kept for 422 surface' },
        { id: 'p1', scope_id: 'mg-root', policy: 'Dupe' },
        { id: '', scope_id: 'mg-root', policy: 'No id' },
        'junk',
      ],
      rbac_assignments: 'junk',
    });
    expect(cleaned.policy_assignments).toHaveLength(1);
    expect(cleaned.policy_assignments[0].scope_id).toBe('gone');
    expect(cleaned.rbac_assignments).toEqual([]);
    expect(cleanGovernance(undefined)).toEqual({
      rbac_assignments: [], policy_assignments: [] });
  });
});

describe('schema v4 document', () => {
  it('RG binding + assignments round-trip; v3 doc loads empty governance', () => {
    const meta = JSON.parse(JSON.stringify(defaultMeta));
    meta.governance.policy_assignments.push({
      id: 'p1', scope_id: 'mg-landing-zones', policy: 'Deny public IP' });
    const resources = defaultLab.map((r) => (r.id === 'nic-b'
      ? { ...r, resourceGroupId: 'rg-data-prod' } : r));
    const doc = toProjectDocument('x', resources, meta);
    expect(doc.schema_version).toBe(4);
    expect(doc.topology.resources.find((r) => r.id === 'nic-b')
      ?.resource_group_id).toBe('rg-data-prod');
    const back = parseProjectDocument(JSON.stringify(doc));
    expect(back.resources.find((r) => r.id === 'nic-b')?.resourceGroupId)
      .toBe('rg-data-prod');
    expect(back.meta.governance.policy_assignments).toHaveLength(1);

    const v3 = parseProjectDocument(JSON.stringify({
      name: 'old', schema_version: 3,
      topology: toSimcoreTopology(defaultLab),
      hierarchy: h, setup,
    }));
    expect(v3.meta.governance).toEqual({
      rbac_assignments: [], policy_assignments: [] });
  });

  it('RG move does not change topology fingerprint (never stale)', () => {
    const moved = defaultLab.map((r) => (r.id === 'nic-b'
      ? { ...r, resourceGroupId: 'rg-data-prod' } : r));
    expect(topologyFingerprint(moved)).toBe(topologyFingerprint(defaultLab));
  });
});
