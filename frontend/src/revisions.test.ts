import { describe, expect, it } from 'vitest';
import { restoreConfirmText, revisionSummary } from './revisions';
import type { ProjectRevision } from './api';

const rev: ProjectRevision = {
  id: 3, name: 'Basic VNet lab', created_at: 1_700_000_000, resource_count: 1,
};

describe('revisions labels', () => {
  it('summarises date, name and resource count (singular/plural)', () => {
    expect(revisionSummary(rev)).toContain('“Basic VNet lab” · 1 resource');
    expect(revisionSummary({ ...rev, resource_count: 7 }))
      .toContain('· 7 resources');
    expect(revisionSummary({ ...rev, resource_count: 0 }))
      .toContain('· 0 resources');
  });

  it('confirm text says restore is undoable and warns only when dirty', () => {
    expect(restoreConfirmText(rev, false)).toContain('undo this restore');
    expect(restoreConfirmText(rev, false)).not.toContain('unsaved changes');
    expect(restoreConfirmText(rev, true)).toContain('unsaved changes');
  });
});
