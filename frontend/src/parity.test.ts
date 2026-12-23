import { describe, expect, it } from 'vitest';
import {
  costNodes, defaultMeta, metaFromDocument, repairSetup, withAlzTemplate,
} from './parity';
import { defaultLab, parseProjectDocument, toProjectDocument } from './topology';
import { useStore } from './store';

describe('hierarchy setup parity', () => {
  it('project document carries hierarchy/setup/regions and round-trips', () => {
    const meta = JSON.parse(JSON.stringify(defaultMeta));
    meta.regionA = 'southeastasia';
    meta.setup.awaf_mode = 'Detection';
    meta.hierarchy.resource_groups[1].name = 'rg-renamed';
    const doc = toProjectDocument('x', defaultLab, meta);
    expect(doc.region_a).toBe('southeastasia');
    expect(doc.controls).toEqual({ waf: false });
    const back = parseProjectDocument(JSON.stringify(doc));
    expect(back.meta.regionA).toBe('southeastasia');
    expect(back.meta.setup.awaf_mode).toBe('Detection');
    expect(back.meta.hierarchy.resource_groups[1].name).toBe('rg-renamed');
  });

  it('documents without parity fields fall back to defaults', () => {
    const meta = metaFromDocument({ name: 'old' });
    expect(meta.regionA).toBe('indonesiacentral');
    expect(meta.setup.resource_group_id).toBe('rg-app-prod');
  });

  it('repairSetup fixes a broken chain to the workload RG', () => {
    const fixed = repairSetup(defaultMeta.hierarchy, {
      management_group_id: 'gone', subscription_id: 'gone',
      resource_group_id: 'gone', awaf_mode: 'Prevention',
    });
    expect(fixed).toEqual(defaultMeta.setup);
  });

  it('ALZ template is idempotent', () => {
    const once = withAlzTemplate(defaultMeta.hierarchy, 'eastus');
    const twice = withAlzTemplate(once, 'eastus');
    expect(twice).toEqual(once);
    expect(once.resource_groups).toHaveLength(3);
  });

  it('store setup/region/hierarchy edits stay coherent', () => {
    const s = useStore.getState();
    s.replaceAll(defaultLab);
    s.setSetup({ subscription_id: 'sub-platform', resource_group_id: 'rg-hub-network' });
    expect(useStore.getState().meta.setup.management_group_id).toBe('mg-platform');
    s.setRegion('regionA', 'eastus');
    s.addHierarchy('resource_groups', 'rg-new');
    const meta = useStore.getState().meta;
    expect(meta.regionA).toBe('eastus');
    expect(meta.hierarchy.resource_groups.at(-1)?.region_id).toBe('eastus');
    s.renameHierarchy('resource_groups', 'rg-new-x', 'nope'); // unknown id: no-op
    s.applyAlzTemplate();
    expect(useStore.getState().meta.hierarchy.management_groups.length).toBeGreaterThanOrEqual(3);
  });
});

describe('cost mapping', () => {
  it('VMs and VNets map to catalog services; subnet/NSG stay unpriced', () => {
    const { nodes, unpriced } = costNodes(defaultLab);
    expect(nodes).toEqual([
      { service: 'virtual-network' },
      { service: 'virtual-machines' },
      { service: 'virtual-machines' },
    ]);
    expect(unpriced).toBe(3); // 2 subnets + 1 NSG, never guessed
  });
});
