import { describe, expect, it } from 'vitest';
import { defaultLab } from './topology';
import type { LabResource } from './types';
import { collectCanvasIssues, mergeIssues, plainServerMessage } from './validation';

const clone = (): LabResource[] =>
  defaultLab.map((r) => ({ ...r, rules: r.rules?.map((x) => ({ ...x })) }));

describe('collectCanvasIssues', () => {
  it('default lab has no canvas issues and is not mutated', () => {
    const resources = clone();
    const before = JSON.stringify(resources);
    expect(collectCanvasIssues(resources)).toEqual([]);
    expect(JSON.stringify(resources)).toBe(before);
  });

  it('flags missing/wrong parents, missing VM IP, unassociated NSG/route table', () => {
    const resources = clone();
    resources.find((r) => r.id === 'sn-web')!.parentId = undefined;
    resources.find((r) => r.id === 'nic-a')!.parentId = 'vnet-a'; // wrong kind
    resources.find((r) => r.id === 'nic-b')!.privateIp = '';
    resources.find((r) => r.id === 'sn-app')!.nsgId = undefined; // orphan NSG
    resources.push({
      id: 'rt-1', kind: 'routeTable', name: 'rt-1', routes: [], x: 0, y: 0,
    });
    const codes = collectCanvasIssues(resources).map((i) => i.code);
    expect(codes).toContain('parent-missing');
    expect(codes).toContain('parent-wrong-kind');
    expect(codes).toContain('private-ip-missing');
    expect(codes).toContain('nsg-unassociated');
    expect(codes).toContain('route-table-unassociated');
  });

  it('flags peering with a missing endpoint and duplicate ids/names', () => {
    const resources = clone();
    resources.push({
      id: 'peer-1', kind: 'peering', name: 'peer-1',
      localVnetId: 'vnet-a', x: 0, y: 0,
    });
    resources.push({ ...resources[0] }); // duplicate id vnet-a
    resources.push({
      id: 'vnet-b', kind: 'vnet', name: 'vnet-a',
      addressSpace: '10.1.0.0/16', x: 0, y: 0,
    });
    const issues = collectCanvasIssues(resources);
    expect(issues.find((i) => i.code === 'peering-endpoint-missing')
      ?.message).toContain('no remote virtual network');
    expect(issues.map((i) => i.code)).toContain('duplicate-id');
    expect(issues.map((i) => i.code)).toContain('duplicate-name');
  });

  it('flags an association pointing at the wrong kind', () => {
    const resources = clone();
    resources.find((r) => r.id === 'sn-web')!.nsgId = 'nic-a';
    const issue = collectCanvasIssues(resources)
      .find((i) => i.code === 'association-wrong-kind');
    expect(issue?.severity).toBe('error');
    expect(issue?.message).toContain('not a network security group');
  });
});

describe('mergeIssues', () => {
  it('plain-English server messages: names, not ids; MISSING spelled out', () => {
    const resources = clone();
    resources.find((r) => r.id === 'nic-a')!.name = 'web server';
    expect(plainServerMessage(
      { code: 'parent-missing', message: "nic-a: parent 'gone' MISSING" },
      resources,
    )).toBe("web server: parent 'gone' does not exist");
  });

  it('dedupes canvas+server duplicates, keeps each NSG rule issue, sorts errors first', () => {
    const resources = clone();
    const merged = mergeIssues(
      [
        { code: 'parent-missing', severity: 'error', resourceId: 'sn-web', message: 'canvas wording' },
        { code: 'nsg-unassociated', severity: 'warning', resourceId: 'nsg-app', message: 'orphan' },
      ],
      [
        { code: 'parent-missing', severity: 'error', resource_id: 'sn-web', message: 'server wording' },
        { code: 'nsg-rule-invalid', severity: 'error', resource_id: 'nsg-app', message: 'nsg-app: rule a bad' },
        { code: 'nsg-rule-invalid', severity: 'error', resource_id: 'nsg-app', message: 'nsg-app: rule b bad' },
        { code: 'ip-conflict', severity: 'error', resource_id: 'nic-b', message: 'nic-b: private IP 10.0.1.4 already used by nic-a' },
      ],
      resources,
    );
    expect(merged.filter((i) => i.code === 'parent-missing')).toHaveLength(1);
    expect(merged.filter((i) => i.code === 'nsg-rule-invalid')).toHaveLength(2);
    expect(merged[merged.length - 1].severity).toBe('warning');
    expect(merged.find((i) => i.code === 'ip-conflict')?.resourceId).toBe('nic-b');
  });

  it('empty in, empty out (panel shows "No issues found")', () => {
    expect(mergeIssues([], [], clone())).toEqual([]);
  });
});
