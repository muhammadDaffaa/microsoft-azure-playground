import { beforeEach, describe, expect, it } from 'vitest';
import {
  hasOpenModalDialog, isDeleteKey, isEditableTarget, isInDialogTarget,
  planKeyboardDelete,
} from './keyboardDelete';
import { useStore } from './store';
import { defaultLab } from './topology';

const s = () => useStore.getState();
beforeEach(() => {
  s().replaceAll(
    defaultLab.map((r) => ({ ...r, rules: r.rules?.map((x) => ({ ...x })) })),
    'Basic VNet lab',
  );
});

/** Fake event target: closest() matches when the selector mentions a
 *  marker in `inside` (e.g. 'contenteditable', 'role="dialog"'). */
function fakeTarget(tagName: string, inside: string[] = [], isContentEditable = false) {
  return {
    tagName,
    isContentEditable,
    closest: (selector: string) =>
      inside.some((m) => selector.includes(m)) ? {} : null,
  };
}

describe('isDeleteKey', () => {
  it('accepts plain Delete and Backspace', () => {
    expect(isDeleteKey({ key: 'Delete' })).toBe(true);
    expect(isDeleteKey({ key: 'Backspace' })).toBe(true);
  });
  it('rejects modified combos and other keys', () => {
    expect(isDeleteKey({ key: 'Backspace', ctrlKey: true })).toBe(false);
    expect(isDeleteKey({ key: 'Delete', metaKey: true })).toBe(false);
    expect(isDeleteKey({ key: 'Delete', altKey: true })).toBe(false);
    expect(isDeleteKey({ key: 'd' })).toBe(false);
    expect(isDeleteKey({ key: 'Escape' })).toBe(false);
  });
});

describe('editable / dialog guards', () => {
  it('blocks input, textarea, select', () => {
    for (const tag of ['INPUT', 'TEXTAREA', 'SELECT']) {
      expect(isEditableTarget(fakeTarget(tag))).toBe(true);
    }
  });
  it('blocks contentEditable, including nested children', () => {
    expect(isEditableTarget(fakeTarget('DIV', [], true))).toBe(true);
    expect(isEditableTarget(fakeTarget('SPAN', ['contenteditable']))).toBe(true);
  });
  it('allows canvas/body/button targets', () => {
    expect(isEditableTarget(fakeTarget('BODY'))).toBe(false);
    expect(isEditableTarget(fakeTarget('BUTTON'))).toBe(false);
    expect(isEditableTarget(fakeTarget('DIV'))).toBe(false);
    expect(isEditableTarget(null)).toBe(false);
    expect(isEditableTarget(undefined)).toBe(false);
  });
  it('blocks focus inside dialog / alertdialog / native dialog', () => {
    expect(isInDialogTarget(fakeTarget('BUTTON', ['role="dialog"']))).toBe(true);
    expect(isInDialogTarget(fakeTarget('BUTTON', ['role="alertdialog"']))).toBe(true);
    expect(isInDialogTarget(fakeTarget('BUTTON', ['dialog']))).toBe(true);
    expect(isInDialogTarget(fakeTarget('BODY'))).toBe(false);
  });
  it('detects an open modal dialog anywhere in the document', () => {
    expect(hasOpenModalDialog({ querySelector: () => ({}) })).toBe(true);
    expect(hasOpenModalDialog({ querySelector: () => null })).toBe(false);
  });
});

describe('planKeyboardDelete', () => {
  it('single leaf: no confirm, undoable via existing undo', () => {
    const plan = planKeyboardDelete(s().resources, ['nic-a'])!;
    expect(plan.ids).toEqual(['nic-a']);
    expect(plan.extraCount).toBe(0);
    expect(plan.needsConfirm).toBe(false);
    const before = s().resources.length;
    s().removeMany(plan.ids);
    expect(s().resources.some((r) => r.id === 'nic-a')).toBe(false);
    s().undo();
    expect(s().resources.length).toBe(before);
    expect(s().resources.some((r) => r.id === 'nic-a')).toBe(true);
  });
  it('multi-select: confirm with existing button wording, one undo step', () => {
    const plan = planKeyboardDelete(s().resources, ['nic-a', 'nic-b'])!;
    expect(plan.needsConfirm).toBe(true);
    expect(plan.confirmMessage).toBe(
      'Delete 2 selected resources (and anything inside them)? You can undo right after.',
    );
    const before = s().resources.length;
    s().removeMany(plan.ids);
    expect(s().resources.length).toBe(before - 2);
    s().undo();
    expect(s().resources.length).toBe(before);
  });
  it('parent with descendants: confirm counts everything inside', () => {
    // vnet-a contains 2 subnets, 2 VMs, 1 NSG.
    const plan = planKeyboardDelete(s().resources, ['vnet-a'])!;
    expect(plan.extraCount).toBe(5);
    expect(plan.needsConfirm).toBe(true);
    expect(plan.confirmMessage).toContain('vnet-a');
    expect(plan.confirmMessage).toContain('5 resources');
    expect(plan.confirmMessage).toContain('undo');
    const before = s().resources.length;
    s().removeMany(plan.ids);
    expect(s().resources.length).toBe(0);
    s().undo();
    expect(s().resources.length).toBe(before);
  });
  it('subnet delete counts its VM/NSG descendants', () => {
    const plan = planKeyboardDelete(s().resources, ['sn-app'])!;
    expect(plan.extraCount).toBe(2); // nic-b + nsg-app
    expect(plan.needsConfirm).toBe(true);
  });
  it('dangling peering counts as extra and forces confirm', () => {
    s().add('vnet');
    const vnet2 = s().resources.filter((r) => r.kind === 'vnet')[1];
    s().add('peering');
    const plan = planKeyboardDelete(s().resources, [vnet2.id])!;
    expect(plan.extraCount).toBe(1); // the peering
    expect(plan.needsConfirm).toBe(true);
  });
  it('nothing selected / stale ids: no plan', () => {
    expect(planKeyboardDelete(s().resources, [])).toBeNull();
    expect(planKeyboardDelete(s().resources, ['gone'])).toBeNull();
  });
});
