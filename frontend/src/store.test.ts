import { beforeEach, describe, expect, it } from 'vitest';
import { useStore } from './store';
import { defaultLab } from './topology';

const s = () => useStore.getState();
beforeEach(() => {
  s().replaceAll(defaultLab.map((r) => ({ ...r, rules: r.rules?.map((x) => ({ ...x })) })), 'Basic VNet lab');
});

describe('undo/redo', () => {
  it('add -> undo -> redo', () => {
    const before = s().resources.length;
    s().add('vm');
    expect(s().resources.length).toBe(before + 1);
    s().undo();
    expect(s().resources.length).toBe(before);
    s().redo();
    expect(s().resources.length).toBe(before + 1);
  });
  it('delete with descendants -> undo restores', () => {
    const vnet = s().resources.find((r) => r.kind === 'vnet')!;
    const before = s().resources.length;
    s().remove(vnet.id);
    expect(s().resources.length).toBeLessThan(before);
    s().undo();
    expect(s().resources.length).toBe(before);
  });
  it('new edit clears redo', () => {
    s().add('vm'); s().undo();
    expect(s().future.length).toBe(1);
    s().add('nsg');
    expect(s().future.length).toBe(0);
  });
  it('replaceAll clears history', () => {
    s().add('vm');
    s().replaceAll([], 'Blank');
    expect(s().past).toEqual([]);
    expect(s().future).toEqual([]);
  });
});

describe('multi-select', () => {
  it('additive select toggles, primary is last', () => {
    const [a, b] = s().resources.filter((r) => r.kind === 'vm');
    s().select(a.id);
    s().select(b.id, true);
    expect(s().selectedIds).toEqual([a.id, b.id]);
    expect(s().selectedId).toBe(b.id);
    s().select(b.id, true);
    expect(s().selectedIds).toEqual([a.id]);
  });
  it('removeMany removes all + descendants in one undo step', () => {
    const vms = s().resources.filter((r) => r.kind === 'vm').map((r) => r.id);
    const before = s().resources.length;
    s().removeMany(vms);
    expect(s().resources.some((r) => vms.includes(r.id))).toBe(false);
    s().undo();
    expect(s().resources.length).toBe(before);
  });
});
