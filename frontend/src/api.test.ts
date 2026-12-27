import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  createShare, fetchAccount, fetchMvpLab, fetchMvpLabs, fetchSimulationRuns,
  getSharedProject, importAzureSnapshot, listShares, loginAccount,
  registerAccount, revokeShare,
  replaySimulationRun, validateMvpLab,
} from './api';
import type { SimTopology } from './labs';

// Backend may not exist yet: every call is mocked at the fetch boundary.
function mockFetch(payload: unknown) {
  const fn = vi.fn(async (..._args: unknown[]) => ({
    ok: true, status: 200, json: async () => payload, text: async () => '',
  }));
  vi.stubGlobal('fetch', fn);
  return fn;
}
afterEach(() => vi.unstubAllGlobals());

const topo: SimTopology = { resources: [], connections: [] };

describe('M3/M1.4 API client (mocked backend)', () => {
  it('fetches MVP lab list and detail', async () => {
    let fn = mockFetch({ labs: [{ id: 'lab-1', title: 'Basic', objective: 'o', tasks: [], hints: [] }] });
    expect((await fetchMvpLabs())[0].id).toBe('lab-1');
    expect(fn.mock.calls[0][0]).toBe('/api/mvp-labs');

    fn = mockFetch({
      id: 'lab-1', title: 'Basic', objective: 'o', tasks: [], hints: [],
      initial_topology: topo, request: {}, checks: [{ id: 'c1', label: 'ping', points: 10 }],
    });
    expect((await fetchMvpLab('lab-1')).checks[0].points).toBe(10);
    expect(fn.mock.calls[0][0]).toBe('/api/mvp-labs/lab-1');
  });

  it('validates with topology and answers only when present', async () => {
    const result = {
      lab_id: 'lab-2', passed: true, score: 10, max_score: 10, checks: [],
      simulation: { outcome: 'denied', explanation: '', events: [] },
      run_id: 3, snapshot_hash: 'abc', engine_version: 'simcore-0.3.0',
      completion_report: 'done',
    };
    let fn = mockFetch(result);
    const r = await validateMvpLab('lab-2', topo, { rule_name: 'DenyAllInbound', priority: 100 });
    expect(r.passed).toBe(true);
    expect(r.run_id).toBe(3);
    expect(fn.mock.calls[0][0]).toBe('/api/mvp-labs/lab-2/validate');
    expect(JSON.parse((fn.mock.calls[0][1] as RequestInit).body as string)).toEqual({
      topology: topo, answers: { rule_name: 'DenyAllInbound', priority: 100 },
    });

    fn = mockFetch(result);
    await validateMvpLab('lab-2', topo);
    expect(JSON.parse((fn.mock.calls[0][1] as RequestInit).body as string))
      .toEqual({ topology: topo });
  });

  it('lists simulation runs and replays one', async () => {
    let fn = mockFetch({ runs: [{ id: 1, kind: 'ping', outcome: 'delivered' }] });
    expect((await fetchSimulationRuns(5))[0].id).toBe(1);
    expect(fn.mock.calls[0][0]).toBe('/api/simulation-runs?limit=5');

    fn = mockFetch({ replay_of: 1, matches_original: true, run_id: 2, outcome: 'delivered' });
    const replay = await replaySimulationRun(1);
    expect(replay.matches_original).toBe(true);
    expect(fn.mock.calls[0][0]).toBe('/api/simulation-runs/1/replay');
    expect((fn.mock.calls[0][1] as RequestInit).method).toBe('POST');
  });

  it('uses account, share, and connected-import endpoints', async () => {
    let fn = mockFetch({ authenticated: false, handle: null, anonymous_workspace: true });
    expect((await fetchAccount()).anonymous_workspace).toBe(true);
    expect(fn.mock.calls[0][0]).toBe('/api/account/me');

    fn = mockFetch({ handle: 'alex', authenticated: true });
    await registerAccount('alex', 'correct horse battery');
    expect(fn.mock.calls[0][0]).toBe('/api/account/register');
    fn = mockFetch({ handle: 'alex', authenticated: true });
    await loginAccount('alex', 'correct horse battery');
    expect(fn.mock.calls[0][0]).toBe('/api/account/login');

    fn = mockFetch({ id: 4, share_path: '/?share=tok', expires_at: 1 });
    expect((await createShare(9)).share_path).toBe('/?share=tok');
    expect(fn.mock.calls[0][0]).toBe('/api/projects/9/share');
    fn = mockFetch({ shares: [{ id: 4, project_id: 9, permission: 'read', created_at: 1, expires_at: 2, revoked_at: null }] });
    expect((await listShares(9))[0].id).toBe(4);
    expect(fn.mock.calls[0][0]).toBe('/api/projects/9/shares');
    fn = mockFetch({ revoked: 4 });
    expect((await revokeShare(9, 4)).revoked).toBe(4);
    expect(fn.mock.calls[0][0]).toBe('/api/projects/9/shares/4');
    expect((fn.mock.calls[0][1] as RequestInit).method).toBe('DELETE');
    fn = mockFetch({ permission: 'read', project: { name: 'Shared' } });
    expect((await getSharedProject('tok')).permission).toBe('read');
    expect(fn.mock.calls[0][0]).toBe('/api/shared/tok');

    fn = mockFetch({
      name: 'Connected Azure snapshot (read-only)', resources: [], findings: [],
      unsupported: [], summary: { input: 0, mapped: 0, unsupported: 0 },
      read_only: true, credentials_used: false, azure_mutated: false,
    });
    const imported = await importAzureSnapshot({ resources: [] });
    expect(imported.credentials_used).toBe(false);
    expect(fn.mock.calls[0][0]).toBe('/api/connected/import');
  });
});

describe('M2-1 save conflict client', () => {
  it('sends expected_updated_at + If-Match on update', async () => {
    const { updateProject } = await import('./api');
    const fn = mockFetch({ id: 7, updated_at: 123.5 });
    const r = await updateProject(7, 'Lab', [], undefined, 100.25);
    expect(r.updated_at).toBe(123.5);
    const init = fn.mock.calls[0][1] as RequestInit;
    expect(init.method).toBe('PUT');
    expect((init.headers as Record<string, string>)['If-Match']).toBe('"100.25"');
    expect(JSON.parse(init.body as string).expected_updated_at).toBe(100.25);
  });

  it('maps 409 save-conflict to SaveConflictError with current revision', async () => {
    const { updateProject, SaveConflictError } = await import('./api');
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: false, status: 409,
      text: async () => JSON.stringify({ detail: {
        code: 'save-conflict', message: 'changed since you opened it',
        current_name: 'v2', current_updated_at: 200.5 } }),
      json: async () => ({}),
    })));
    await expect(updateProject(7, 'Lab', [], undefined, 100.25))
      .rejects.toBeInstanceOf(SaveConflictError);
    await expect(updateProject(7, 'Lab', [], undefined, 100.25))
      .rejects.toMatchObject({ currentName: 'v2', currentUpdatedAt: 200.5 });
  });
});

describe('M2 revisions client', () => {
  it('lists revisions and restores one, returning the new save token', async () => {
    const { listRevisions, restoreRevision } = await import('./api');
    let fn = mockFetch({ revisions: [
      { id: 5, name: 'v1', created_at: 100, resource_count: 3 }], count: 1 });
    const revs = await listRevisions(9);
    expect(revs[0]).toMatchObject({ id: 5, name: 'v1', resource_count: 3 });
    expect(fn.mock.calls[0][0]).toBe('/api/projects/9/revisions');

    fn = mockFetch({ id: 9, restored_revision: 5, name: 'v1', updated_at: 200.5 });
    const restored = await restoreRevision(9, 5);
    expect(restored.updated_at).toBe(200.5);
    expect(fn.mock.calls[0][0]).toBe('/api/projects/9/revisions/5/restore');
    expect((fn.mock.calls[0][1] as RequestInit).method).toBe('POST');
  });
});
