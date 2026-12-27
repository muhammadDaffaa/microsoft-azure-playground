import type { ProjectRevision } from './api';

/** Plain-English labels for the project history (revisions) panel. */

export function revisionDate(createdAt: number): string {
  return new Date(createdAt * 1000).toLocaleString();
}

export function revisionSummary(rev: ProjectRevision): string {
  const n = rev.resource_count ?? 0;
  return `${revisionDate(rev.created_at)} · “${rev.name}” · ${n} resource${n === 1 ? '' : 's'}`;
}

export function restoreConfirmText(rev: ProjectRevision, dirty: boolean): string {
  return (
    `Restore the version from ${revisionDate(rev.created_at)} (“${rev.name}”)?\n\n` +
    'The version saved now is kept in History, so you can undo this restore.' +
    (dirty
      ? '\n\nYou have unsaved changes on the canvas. Restoring replaces them.'
      : '')
  );
}
