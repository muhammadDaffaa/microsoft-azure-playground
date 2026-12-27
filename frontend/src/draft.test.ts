import { describe, expect, it } from 'vitest';
import { clearDraft, readDraft, writeDraft, type Draft } from './draft';
import { cloneMeta, defaultMeta } from './parity';
import { defaultLab } from './topology';

function fakeStorage() {
  const map = new Map<string, string>();
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => { map.set(k, v); },
    removeItem: (k: string) => { map.delete(k); },
  };
}

const draft: Draft = {
  savedAt: 1766620800000,
  projectId: 7,
  name: 'Draft lab',
  resources: defaultLab,
  meta: cloneMeta(defaultMeta),
};

describe('draft autosave (M1 P0-1)', () => {
  it('round-trips a draft through storage', () => {
    const s = fakeStorage();
    expect(writeDraft(draft, s)).toBe(true);
    const back = readDraft(s);
    expect(back?.name).toBe('Draft lab');
    expect(back?.projectId).toBe(7);
    expect(back?.resources).toHaveLength(defaultLab.length);
    expect(back?.savedAt).toBe(draft.savedAt);
  });

  it('returns null for missing or corrupt drafts', () => {
    const s = fakeStorage();
    expect(readDraft(s)).toBeNull();
    s.setItem('pg-draft-v1', '{not json');
    expect(readDraft(s)).toBeNull();
    s.setItem('pg-draft-v1', JSON.stringify({ name: 3 }));
    expect(readDraft(s)).toBeNull();
  });

  it('clear removes the draft', () => {
    const s = fakeStorage();
    writeDraft(draft, s);
    clearDraft(s);
    expect(readDraft(s)).toBeNull();
  });
});
