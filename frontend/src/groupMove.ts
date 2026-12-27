import type { LabResource } from './types';

/** One node's final canvas position after a drag (parent-relative, as
 *  stored on the resource and as React Flow reports it). */
export interface NodeMove {
  id: string;
  x: number;
  y: number;
}

/** True when two id lists hold the same set (order-insensitive). Guards
 *  the React Flow onSelectionChange -> store sync: React Flow reports
 *  selection in node order, the store keeps click order, and syncing an
 *  unchanged set must be a no-op or the nodes effect re-renders and the
 *  selection listener fires again (the blank-page loop). */
export function sameSelection(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const set = new Set(a);
  return b.every((id) => set.has(id));
}

/** Plan a (group) drag commit from the positions React Flow reports at
 *  drag-stop. Keeps only real changes:
 *  - unknown / duplicate ids are dropped;
 *  - a node whose ancestor is also in the drag set is dropped: it rides
 *    along inside its parent, so writing its position too would
 *    double-move it (React Flow already excludes such children from the
 *    drag items; this is defence in depth);
 *  - unchanged positions are dropped, so a click that never moved
 *    anything records no undo step.
 *  Offsets are preserved by construction: every kept node lands exactly
 *  where the drag left it. */
export function planGroupMove(
  resources: LabResource[],
  dragged: NodeMove[],
): NodeMove[] {
  const byId = new Map(resources.map((r) => [r.id, r]));
  const draggedIds = new Set(dragged.map((d) => d.id).filter((id) => byId.has(id)));
  const hasDraggedAncestor = (r: LabResource): boolean => {
    let parentId = r.parentId;
    const seen = new Set<string>();
    while (parentId && !seen.has(parentId)) {
      if (draggedIds.has(parentId)) return true;
      seen.add(parentId);
      parentId = byId.get(parentId)?.parentId;
    }
    return false;
  };
  const seen = new Set<string>();
  const moves: NodeMove[] = [];
  for (const d of dragged) {
    const r = byId.get(d.id);
    if (!r || seen.has(d.id)) continue;
    seen.add(d.id);
    if (hasDraggedAncestor(r)) continue;
    if (r.x === d.x && r.y === d.y) continue;
    moves.push({ id: d.id, x: d.x, y: d.y });
  }
  return moves;
}
