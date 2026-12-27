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
  it('selectMany with the same set is a no-op (selection sync loop guard)', () => {
    const [a, b] = s().resources.filter((r) => r.kind === 'vm');
    s().selectMany([a.id, b.id]);
    const before = s().selectedIds;
    s().selectMany([b.id, a.id]); // React Flow node order vs click order
    expect(s().selectedIds).toBe(before);
    expect(s().selectedId).toBe(b.id);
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

describe('group move', () => {
  const at = (id: string) => {
    const r = s().resources.find((x) => x.id === id)!;
    return { x: r.x, y: r.y };
  };
  it('moveMany moves the whole selection, offsets preserved, one undo step', () => {
    const a0 = at('nic-a'); const b0 = at('nic-b');
    const past0 = s().past.length;
    s().moveMany([
      { id: 'nic-a', x: a0.x + 30, y: a0.y + 20 },
      { id: 'nic-b', x: b0.x + 30, y: b0.y + 20 },
    ]);
    expect(at('nic-a')).toEqual({ x: a0.x + 30, y: a0.y + 20 });
    expect(at('nic-b')).toEqual({ x: b0.x + 30, y: b0.y + 20 });
    expect(s().past.length).toBe(past0 + 1);
    s().undo();
    expect(at('nic-a')).toEqual(a0);
    expect(at('nic-b')).toEqual(b0);
    s().redo();
    expect(at('nic-a')).toEqual({ x: a0.x + 30, y: a0.y + 20 });
    expect(at('nic-b')).toEqual({ x: b0.x + 30, y: b0.y + 20 });
  });
  it('nested parent+child selection does not double-move the child', () => {
    const sn0 = at('sn-web'); const vm0 = at('nic-a');
    s().moveMany([
      { id: 'sn-web', x: sn0.x + 40, y: sn0.y + 10 },
      { id: 'nic-a', x: vm0.x + 40, y: vm0.y + 10 },
    ]);
    expect(at('sn-web')).toEqual({ x: sn0.x + 40, y: sn0.y + 10 });
    // Child position is parent-relative: unchanged, so it rides along once.
    expect(at('nic-a')).toEqual(vm0);
    s().undo();
    expect(at('sn-web')).toEqual(sn0);
  });
  it('a no-change drag records no undo step; separate drags stay separate', () => {
    const a0 = at('nic-a');
    const past0 = s().past.length;
    s().moveMany([{ id: 'nic-a', x: a0.x, y: a0.y }]);
    expect(s().past.length).toBe(past0);
    s().move('nic-a', a0.x + 10, a0.y);
    s().move('nic-a', a0.x + 20, a0.y);
    expect(s().past.length).toBe(past0 + 2);
    s().undo();
    expect(at('nic-a')).toEqual({ x: a0.x + 10, y: a0.y });
  });
});
