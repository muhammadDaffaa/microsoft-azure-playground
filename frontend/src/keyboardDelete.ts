import type { LabResource } from './types';

/** Keyboard Delete/Backspace for canvas selection (M2).
 *
 * Policy, consistent with the existing Delete buttons + Undo:
 * - Single resource with nothing inside/connected: delete immediately,
 *   no confirm — Ctrl+Z / Undo restores it (one history step).
 * - Multi-select, or a delete that also removes descendants (anything
 *   inside) or a dangling peering: same confirm wording as the buttons.
 * - Never fires while typing (input/textarea/select/contentEditable)
 *   or inside / behind a dialog.
 */

export interface DeleteKeyEvent {
  key: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
}

/** Plain Delete/Backspace only; modified combos keep their native meaning
 *  (e.g. Ctrl+Backspace deletes a word while typing). */
export function isDeleteKey(e: DeleteKeyEvent): boolean {
  return (e.key === 'Delete' || e.key === 'Backspace')
    && !e.ctrlKey && !e.metaKey && !e.altKey;
}

interface TargetLike {
  tagName?: string;
  isContentEditable?: boolean;
  closest?: (selector: string) => unknown;
}

function closestMatches(target: unknown, selector: string): boolean {
  if (!target || typeof target !== 'object') return false;
  const t = target as TargetLike;
  if (typeof t.closest !== 'function') return false;
  try {
    return !!t.closest(selector);
  } catch {
    return false;
  }
}

/** True when the keystroke belongs to text editing, not the canvas. */
export function isEditableTarget(target: unknown): boolean {
  if (!target || typeof target !== 'object') return false;
  const t = target as TargetLike;
  if (t.tagName && ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName)) return true;
  if (t.isContentEditable) return true;
  return closestMatches(
    target,
    'input, textarea, select, [contenteditable]:not([contenteditable="false"])',
  );
}

/** True when focus is inside a dialog (welcome / save-conflict / native). */
export function isInDialogTarget(target: unknown): boolean {
  return closestMatches(target, '[role="dialog"], [role="alertdialog"], dialog');
}

/** True when a modal dialog is open anywhere, even if focus sits on the
 *  body behind it (e.g. the welcome dialog on first load). The inline
 *  save-conflict alertdialog is not modal: it only blocks via
 *  isInDialogTarget when focus is inside it. */
export function hasOpenModalDialog(
  doc: { querySelector: (selector: string) => unknown },
): boolean {
  try {
    return !!doc.querySelector('[role="dialog"], dialog[open]');
  } catch {
    return false;
  }
}

export interface DeletePlan {
  /** Selected resource ids that still exist, in selection order. */
  ids: string[];
  names: string[];
  /** Extra resources the delete also removes: containment descendants
   *  plus peerings left dangling (mirrors store.removeMany). */
  extraCount: number;
  needsConfirm: boolean;
  confirmMessage: string;
}

/** Plan a keyboard delete for the current selection; null = nothing to do. */
export function planKeyboardDelete(
  resources: LabResource[],
  selectedIds: string[],
): DeletePlan | null {
  const byId = new Map(resources.map((r) => [r.id, r]));
  const ids = selectedIds.filter((id) => byId.has(id));
  if (!ids.length) return null;
  const names = ids.map((id) => byId.get(id)!.name);

  const doomed = new Set(ids);
  let grew = true;
  while (grew) {
    grew = false;
    for (const r of resources) {
      if (r.parentId && doomed.has(r.parentId) && !doomed.has(r.id)) {
        doomed.add(r.id);
        grew = true;
      }
    }
  }
  for (const r of resources) {
    if (r.kind === 'peering' && !doomed.has(r.id)
      && ((r.localVnetId && doomed.has(r.localVnetId))
        || (r.remoteVnetId && doomed.has(r.remoteVnetId)))) {
      doomed.add(r.id);
    }
  }
  const extraCount = doomed.size - ids.length;
  const needsConfirm = ids.length > 1 || extraCount > 0;
  const confirmMessage = ids.length > 1
    ? `Delete ${ids.length} selected resources (and anything inside them)? You can undo right after.`
    : extraCount > 0
      ? `Delete ${names[0]} and ${extraCount} resource${extraCount === 1 ? '' : 's'} inside or connected to it? You can undo right after.`
      : `Delete ${names[0]}? You can undo right after.`;
  return { ids, names, extraCount, needsConfirm, confirmMessage };
}
