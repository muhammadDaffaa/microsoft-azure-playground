import { beforeEach, describe, expect, it } from 'vitest';
import { designToBicep } from './bicepExport';
import { buildEdges } from './edges';
import { costNodes } from './parity';
import { useStore } from './store';
import { designToTerraform } from './terraformExport';
import {
  defaultLab, fromSimcoreTopology, parseProjectDocument, toProjectDocument,
  toSimcoreTopology,
} from './topology';
import type { LabResource } from './types';
import { collectCanvasIssues } from './validation';

const disk: LabResource = {
  id: 'disk-1', kind: 'managedDisk', name: 'data-disk',
  diskType: 'Standard SSD', sizeGb: 256, x: 720, y: 60,
};
const withDisk = (): LabResource[] => [
  ...defaultLab.map((r) => (r.id === 'nic-a'
    ? { ...r, osDiskType: 'Premium SSD', osDiskSizeGb: 30,
        dataDisks: [{ diskId: 'disk-1', lun: 0, hostCaching: 'ReadOnly' }] }
    : { ...r, rules: r.rules?.map((x) => ({ ...x })) })),
  { ...disk },
];

beforeEach(() => {
  useStore.getState().replaceAll(withDisk());
});

describe('managed disk topology + save/import round-trip', () => {
  it('disk resource + VM data_disks attachment travel in topology', () => {
    const t = toSimcoreTopology(withDisk());
    expect(t.resources.find((r) => r.id === 'disk-1')).toEqual({
      id: 'disk-1', type: 'azure.managedDisk',
      config: { disk_type: 'Standard SSD', size_gb: 256 },
    });
    const nic = t.resources.find((r) => r.id === 'nic-a');
    expect(nic?.config).toMatchObject({
      os_disk_type: 'Premium SSD', os_disk_size_gb: 30,
      data_disks: [{ disk_id: 'disk-1', lun: 0, host_caching: 'ReadOnly' }],
    });
  });

  it('project document round-trips disk, attachment and OS disk', () => {
    const back = parseProjectDocument(
      JSON.stringify(toProjectDocument('x', withDisk())));
    expect(back.resources.find((r) => r.id === 'disk-1')).toMatchObject({
      kind: 'managedDisk', name: 'data-disk',
      diskType: 'Standard SSD', sizeGb: 256,
    });
    expect(back.resources.find((r) => r.id === 'nic-a')).toMatchObject({
      osDiskType: 'Premium SSD', osDiskSizeGb: 30,
      dataDisks: [{ diskId: 'disk-1', lun: 0, hostCaching: 'ReadOnly' }],
    });
    const bare = fromSimcoreTopology(toSimcoreTopology(withDisk()));
    expect(bare.find((r) => r.id === 'disk-1')?.kind).toBe('managedDisk');
    expect(bare.find((r) => r.id === 'nic-a')?.dataDisks)
      .toEqual([{ diskId: 'disk-1', lun: 0, hostCaching: 'ReadOnly' }]);
  });
});

describe('attach / detach / move between VMs', () => {
  it('attach assigns lowest free LUN; moving detaches from the old VM', () => {
    const s = useStore.getState();
    s.add('managedDisk');
    const added = useStore.getState().resources
      .find((r) => r.kind === 'managedDisk' && r.id !== 'disk-1')!;
    expect(added).toMatchObject({ diskType: 'Premium SSD', sizeGb: 128 });
    s.attachDataDisk('nic-a', added.id);
    let vm = useStore.getState().resources.find((r) => r.id === 'nic-a')!;
    expect(vm.dataDisks).toContainEqual(
      { diskId: added.id, lun: 1, hostCaching: 'None' });
    // Attach the same disk to the other VM: it moves, never duplicates.
    useStore.getState().attachDataDisk('nic-b', added.id);
    const resources = useStore.getState().resources;
    vm = resources.find((r) => r.id === 'nic-a')!;
    expect(vm.dataDisks?.some((d) => d.diskId === added.id)).toBe(false);
    expect(resources.find((r) => r.id === 'nic-b')?.dataDisks)
      .toEqual([{ diskId: added.id, lun: 0, hostCaching: 'None' }]);
    useStore.getState().updateDataDisk('nic-b', added.id,
      { lun: 3, hostCaching: 'ReadWrite' });
    expect(useStore.getState().resources.find((r) => r.id === 'nic-b')
      ?.dataDisks).toEqual(
      [{ diskId: added.id, lun: 3, hostCaching: 'ReadWrite' }]);
    useStore.getState().detachDataDisk('nic-b', added.id);
    expect(useStore.getState().resources.find((r) => r.id === 'nic-b')
      ?.dataDisks).toEqual([]);
  });

  it('deleting a disk detaches it; deleting a VM leaves the disk', () => {
    useStore.getState().remove('disk-1');
    expect(useStore.getState().resources.find((r) => r.id === 'nic-a')
      ?.dataDisks).toEqual([]);
    useStore.getState().replaceAll(withDisk());
    useStore.getState().remove('nic-a');
    expect(useStore.getState().resources.some((r) => r.id === 'disk-1'))
      .toBe(true);
  });

  it('association edge + unattached warning', () => {
    const edge = buildEdges(withDisk(), null)
      .find((e) => e.id === 'assoc-disk-nic-a-disk-1');
    expect(edge?.data.relationship).toBe('association');
    expect(edge?.label).toBe('Data disk LUN 0');
    expect(collectCanvasIssues(withDisk())
      .some((i) => i.code === 'managed-disk-unattached')).toBe(false);
    const unattached = withDisk().map((r) => (r.id === 'nic-a'
      ? { ...r, dataDisks: [] } : r));
    const issue = collectCanvasIssues(unattached)
      .find((i) => i.code === 'managed-disk-unattached');
    expect(issue?.severity).toBe('warning');
    expect(issue?.message).toContain('not attached to any');
  });
});

describe('exports + cost', () => {
  it('Bicep emits the disk and the exact dataDisks TODO reference', () => {
    const bicep = designToBicep('Lab', withDisk());
    expect(bicep).toContain(
      "resource disk1 'Microsoft.Compute/disks@2022-03-02'");
    expect(bicep).toContain("name: 'StandardSSD_LRS'");
    expect(bicep).toContain("createOption: 'Empty'");
    expect(bicep).toContain('diskSizeGB: 256');
    expect(bicep).toContain('storageProfile.dataDisks');
    expect(bicep).toContain("lun: 0, createOption: 'Attach', caching: 'ReadOnly'");
    expect(bicep).toContain('managedDisk: { id: disk1.id }');
    expect(bicep).not.toContain('not mapped to Bicep');
  });

  it('Terraform emits azurerm_managed_disk + attachment TODO snippet', () => {
    const tf = designToTerraform('Lab', withDisk());
    expect(tf).toContain('resource "azurerm_managed_disk" "disk_1"');
    expect(tf).toContain('storage_account_type = "StandardSSD_LRS"');
    expect(tf).toContain('create_option        = "Empty"');
    expect(tf).toContain('disk_size_gb         = 256');
    expect(tf).toContain('azurerm_virtual_machine_data_disk_attachment');
    expect(tf).toContain('managed_disk_id    = azurerm_managed_disk.disk_1.id');
    expect(tf).toContain('lun                = 0');
    expect(tf).toContain('caching            = "ReadOnly"');
    expect(tf).not.toContain('Unmapped kind "managedDisk"');
  });

  it('cost sends disk-storage (backend reports MISSING, never guessed)', () => {
    const { nodes } = costNodes(withDisk());
    expect(nodes).toContainEqual({ service: 'disk-storage' });
  });
});
