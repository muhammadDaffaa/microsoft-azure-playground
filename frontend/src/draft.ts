import type { LabResource } from './types';
import type { ProjectMeta } from './parity';

/** M1 P0-1: local draft autosave. Unsaved work survives refresh/close;
 *  restore is always an explicit prompt, never a silent overwrite. */
export const DRAFT_KEY = 'pg-draft-v1';

export interface Draft {
  savedAt: number;
  projectId: number | null;
  name: string;
  resources: LabResource[];
  meta: ProjectMeta;
}

type StorageLike = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

function store(storage?: StorageLike): StorageLike | null {
  if (storage) return storage;
  try { return window.localStorage; } catch { return null; }
}

export function writeDraft(draft: Draft, storage?: StorageLike): boolean {
  try {
    store(storage)?.setItem(DRAFT_KEY, JSON.stringify(draft));
    return true;
  } catch { return false; } // quota / private mode: autosave is best-effort
}

export function readDraft(storage?: StorageLike): Draft | null {
  try {
    const raw = store(storage)?.getItem(DRAFT_KEY);
    if (!raw) return null;
    const d = JSON.parse(raw) as Partial<Draft>;
    if (typeof d.savedAt !== 'number' || typeof d.name !== 'string'
      || !Array.isArray(d.resources) || !d.meta || typeof d.meta !== 'object') {
      return null;
    }
    return {
      savedAt: d.savedAt,
      projectId: typeof d.projectId === 'number' ? d.projectId : null,
      name: d.name,
      resources: d.resources as LabResource[],
      meta: d.meta as ProjectMeta,
    };
  } catch { return null; }
}

export function clearDraft(storage?: StorageLike): void {
  try { store(storage)?.removeItem(DRAFT_KEY); } catch { /* ignore */ }
}
