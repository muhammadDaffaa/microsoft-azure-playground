import { describe, expect, it } from 'vitest';
import { planGroupMove, sameSelection } from './groupMove';
import { defaultLab } from './topology';

const res = () => defaultLab.map((r) => ({ ...r }));
const pos = (id: string) => {
  const r = defaultLab.find((x) => x.id === id)!;
  return { id, x: r.x, y: r.y };
};

describe('sameSelection', () => {
  it('set equality, order-insensitive', () => {
    expect(sameSelection(['a', 'b'], ['b', 'a'])).toBe(true);
    expect(sameSelection([], [])).toBe(true);
    expect(sameSelection(['a'], ['a', 'b'])).toBe(false);
    expect(sameSelection(['a', 'b'], ['a', 'c'])).toBe(false);
  });
});

describe('planGroupMove', () => {
  it('keeps every dragged node at its dropped position (offsets preserved)', () => {
    const a = pos('nic-a'); const b = pos('nic-b');
    const moves = planGroupMove(res(), [
      { id: 'nic-a', x: a.x + 30, y: a.y + 20 },
      { id: 'nic-b', x: b.x + 30, y: b.y + 20 },
    ]);
    expect(moves).toEqual([
      { id: 'nic-a', x: a.x + 30, y: a.y + 20 },
      { id: 'nic-b', x: b.x + 30, y: b.y + 20 },
    ]);
  });

  it('nested parent+child: child is not double-moved', () => {
    // Dragging sn-web (parent) with vm-web (child) also selected: the
    // child rides inside the subnet; only the subnet position is written,
    // even if the drag report carries a shifted child position.
    const sn = pos('sn-web'); const vm = pos('nic-a');
    const moves = planGroupMove(res(), [
      { id: 'sn-web', x: sn.x + 40, y: sn.y + 10 },
      { id: 'nic-a', x: vm.x + 40, y: vm.y + 10 },
    ]);
    expect(moves).toEqual([{ id: 'sn-web', x: sn.x + 40, y: sn.y + 10 }]);
  });

  it('grandchild of a dragged ancestor is dropped too', () => {
    const vnet = pos('vnet-a');
    const moves = planGroupMove(res(), [
      { id: 'vnet-a', x: vnet.x + 50, y: vnet.y },
      { id: 'sn-web', x: 999, y: 999 },
      { id: 'nic-a', x: 999, y: 999 },
      { id: 'nsg-app', x: 999, y: 999 },
    ]);
    expect(moves).toEqual([{ id: 'vnet-a', x: vnet.x + 50, y: vnet.y }]);
  });

  it('unchanged, unknown and duplicate entries record nothing', () => {
    const a = pos('nic-a');
    expect(planGroupMove(res(), [a])).toEqual([]);
    expect(planGroupMove(res(), [{ id: 'nope', x: 1, y: 1 }])).toEqual([]);
    expect(planGroupMove(res(), [
      { id: 'nic-a', x: a.x + 5, y: a.y },
      { id: 'nic-a', x: a.x + 9, y: a.y },
    ])).toEqual([{ id: 'nic-a', x: a.x + 5, y: a.y }]);
  });
});
