import type { CatalogService, LabResource, SimResult } from './types';
import { toProjectDocument, toSimcoreTopology } from './topology';
import type { ServerFinding } from './validation';
import type {
  CostEstimate, ProjectMeta, Region, RegionAvailability, RegionCommunication,
} from './parity';
import { costNodes } from './parity';
import type {
  MvpLabDetail, MvpLabSummary, MvpValidateResult, NsgAnswer, ReplayResult,
  ScenarioDetail, ScenarioRunResult, ScenarioRunRow, ScenarioSummary,
  SimTopology, SimulationRunRow,
} from './labs';

// Same-origin relative API; session cookie isolation is handled by the
// backend (anonymous pg_session cookie), unchanged from the old UI.
export class SaveConflictError extends Error {
  currentName: string | null;
  currentUpdatedAt: number | null;
  constructor(message: string, currentName: string | null, currentUpdatedAt: number | null) {
    super(message);
    this.name = 'SaveConflictError';
    this.currentName = currentName;
    this.currentUpdatedAt = currentUpdatedAt;
  }
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.text();
    let detail = body.slice(0, 400);
    try {
      const parsed = JSON.parse(body) as { detail?: unknown };
      const d = parsed.detail as {
        findings?: { message: string }[]; code?: string; message?: string;
        current_name?: string; current_updated_at?: number;
      } | string | undefined;
      if (typeof d === 'string') detail = d;
      else if (d?.code === 'save-conflict') {
        throw new SaveConflictError(
          d.message ?? 'This project changed since you opened it.',
          d.current_name ?? null, d.current_updated_at ?? null);
      } else if (d?.findings) detail = d.findings.map((f) => f.message).join('; ');
      else if (d?.message) detail = d.message;
    } catch (e) {
      if (e instanceof SaveConflictError) throw e;
      /* keep raw body */
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

export async function fetchCatalog(q = ''): Promise<CatalogService[]> {
  const data = await json<{ services: CatalogService[] }>(
    await fetch(`/api/catalog?q=${encodeURIComponent(q)}`),
  );
  return data.services;
}

export type DiagnosticKind = 'ping' | 'tcp';

/** Run a server-side diagnostic. All routing/NSG decisions are simcore's. */
export async function runDiagnostic(
  kind: DiagnosticKind,
  resources: LabResource[],
  source: string,
  destination: string,
): Promise<SimResult> {
  return json<SimResult>(
    await fetch(`/api/diagnostics/${kind}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        topology: toSimcoreTopology(resources),
        source,
        destination,
        ...(kind === 'tcp' ? { destination_port: 443 } : {}),
      }),
    }),
  );
}

/** Save as schema_version 3 {name, topology, layout}. Throws with the
 *  backend's message on failure; callers surface it, never swallow it. */
export async function saveProject(name: string, resources: LabResource[], meta?: ProjectMeta) {
  return json<{ id?: number; name?: string; schema_version?: number; updated_at?: number }>(
    await fetch('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(toProjectDocument(name, resources, meta)),
    }),
  );
}

/** Canvas-wide validation summary: server (simcore) findings for the whole
 *  design. Read-only; an invalid design returns findings, not an error. */
export async function fetchValidationFindings(
  resources: LabResource[],
): Promise<ServerFinding[]> {
  const data = await json<{ valid: boolean; issues: ServerFinding[] }>(
    await fetch('/api/validate-topology', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topology: toSimcoreTopology(resources) }),
    }),
  );
  return data.issues;
}

export interface ProjectSummary { id: number; name: string; updated_at?: number }

export async function listProjects(): Promise<ProjectSummary[]> {
  const data = await json<{ projects: ProjectSummary[] }>(
    await fetch('/api/projects'),
  );
  return data.projects;
}

/** Fetch one saved project document (session-scoped; other sessions 404). */
export async function getProject(id: number): Promise<Record<string, unknown>> {
  return json<Record<string, unknown>>(await fetch(`/api/projects/${id}`));
}

/** Update an already-open project in place (PUT), instead of duplicating. */
export async function updateProject(
  id: number, name: string, resources: LabResource[], meta?: ProjectMeta,
  expectedUpdatedAt?: number | null,
) {
  const doc = toProjectDocument(name, resources, meta) as Record<string, unknown>;
  if (expectedUpdatedAt != null) doc.expected_updated_at = expectedUpdatedAt;
  return json<{ id?: number; name?: string; schema_version?: number; updated_at?: number }>(
    await fetch(`/api/projects/${id}`, {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        ...(expectedUpdatedAt != null ? { 'If-Match': `"${expectedUpdatedAt}"` } : {}),
      },
      body: JSON.stringify(doc),
    }),
  );
}

/** One earlier saved version of a project (kept on every save, cap 20). */
export interface ProjectRevision {
  id: number;
  name: string;
  created_at: number;
  resource_count: number;
}

export async function listRevisions(projectId: number): Promise<ProjectRevision[]> {
  const data = await json<{ revisions: ProjectRevision[] }>(
    await fetch(`/api/projects/${projectId}/revisions`),
  );
  return data.revisions;
}

/** Restore an earlier version. The server first snapshots the current
 *  version, so a restore is itself undoable from History. Returns the
 *  new updated_at, which becomes the save-conflict token. */
export async function restoreRevision(projectId: number, revisionId: number) {
  return json<{ id: number; restored_revision: number; name: string; updated_at?: number }>(
    await fetch(`/api/projects/${projectId}/revisions/${revisionId}/restore`, {
      method: 'POST',
    }),
  );
}

export async function duplicateProject(id: number) {
  return json<{ id?: number; name?: string }>(
    await fetch(`/api/projects/${id}/duplicate`, { method: 'POST' }),
  );
}

export async function deleteProject(id: number) {
  return json<{ deleted?: number }>(
    await fetch(`/api/projects/${id}`, { method: 'DELETE' }),
  );
}

// --- Optional account (claim anonymous workspace) + read-only sharing ---
export interface AccountState {
  authenticated: boolean;
  handle: string | null;
  anonymous_workspace: boolean;
  recovery_codes_remaining?: number | null;
}
export async function fetchAccount(): Promise<AccountState> {
  return json<AccountState>(await fetch('/api/account/me'));
}
export async function registerAccount(handle: string, passphrase: string) {
  return json<{ handle: string; authenticated: boolean; recovery_codes?: string[] }>(
    await fetch('/api/account/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ handle, passphrase }),
    }),
  );
}
export async function loginAccount(handle: string, passphrase: string) {
  return json<{ handle: string; authenticated: boolean }>(
    await fetch('/api/account/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ handle, passphrase }),
    }),
  );
}
export async function recoverAccount(
  handle: string, recoveryCode: string, newPassphrase: string,
) {
  return json<{ handle: string; authenticated: boolean }>(
    await fetch('/api/account/recover', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        handle, recovery_code: recoveryCode, new_passphrase: newPassphrase,
      }),
    }),
  );
}
export async function regenerateRecoveryCodes(passphrase: string) {
  return json<{ recovery_codes: string[] }>(
    await fetch('/api/account/recovery-codes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ passphrase }),
    }),
  );
}
export async function logoutAccount() {
  return json<{ authenticated: boolean }>(
    await fetch('/api/account/logout', { method: 'POST' }),
  );
}
export async function createShare(projectId: number, expiresDays = 30) {
  return json<{ id: number; share_path: string; expires_at: number }>(
    await fetch(`/api/projects/${projectId}/share`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ expires_days: expiresDays }),
    }),
  );
}
export interface ProjectShare {
  id: number;
  project_id: number;
  permission: string;
  created_at: number;
  expires_at: number;
  revoked_at: number | null;
}
export async function listShares(projectId: number): Promise<ProjectShare[]> {
  const data = await json<{ shares: ProjectShare[] }>(
    await fetch(`/api/projects/${projectId}/shares`),
  );
  return data.shares;
}
export async function revokeShare(projectId: number, shareId: number) {
  return json<{ revoked: number }>(
    await fetch(`/api/projects/${projectId}/shares/${shareId}`, {
      method: 'DELETE',
    }),
  );
}
export async function getSharedProject(token: string) {
  return json<{ permission: string; project: Record<string, unknown> }>(
    await fetch(`/api/shared/${encodeURIComponent(token)}`),
  );
}
export async function copySharedProject(token: string) {
  return json<{ id: number; name: string }>(
    await fetch(`/api/shared/${encodeURIComponent(token)}/copy`, { method: 'POST' }),
  );
}

// --- Connected read-only Azure snapshot import (no credentials/ARM) ---
export interface ConnectedImportResult {
  name: string;
  resources: LabResource[];
  findings: { severity: string; code: string; msg: string }[];
  unsupported: { type: string; name: string }[];
  summary: { input: number; mapped: number; unsupported: number };
  read_only: boolean;
  credentials_used: boolean;
  azure_mutated: boolean;
}
export async function importAzureSnapshot(
  snapshot: unknown,
): Promise<ConnectedImportResult> {
  return json<ConnectedImportResult>(
    await fetch('/api/connected/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ snapshot }),
    }),
  );
}

// --- M2.6 parity: regions + cost (backend snapshot/model + Retail Prices) ---
export async function fetchRegions(): Promise<Region[]> {
  const data = await json<{ regions: Region[] }>(await fetch('/api/regions'));
  return data.regions;
}
export async function fetchAvailability(regionId: string): Promise<RegionAvailability> {
  return json<RegionAvailability>(
    await fetch(`/api/regions/${encodeURIComponent(regionId)}/availability`),
  );
}
export async function fetchCommunication(a: string, b: string): Promise<RegionCommunication> {
  return json<RegionCommunication>(
    await fetch(`/api/regions/${encodeURIComponent(a)}/communication/${encodeURIComponent(b)}`),
  );
}
/** Baseline ESTIMATE for the workspace resources in Region A (USD).
 *  Subnet/NSG are counted locally as unpriced, never guessed. */
export async function fetchCost(
  resources: LabResource[], region: string,
): Promise<{ estimate: CostEstimate; unpriced: number }> {
  const { nodes, unpriced } = costNodes(resources);
  const estimate = await json<CostEstimate>(
    await fetch('/api/cost', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ nodes, region, currency: 'USD' }),
    }),
  );
  return { estimate, unpriced };
}

// --- M2.6 labs parity: classic predict-reveal scenarios (backend engine) ---
export async function fetchScenarios(): Promise<ScenarioSummary[]> {
  const data = await json<{ scenarios: ScenarioSummary[] }>(await fetch('/api/scenarios'));
  return data.scenarios;
}
/** Public scenario (graded answer stripped server-side). */
export async function fetchScenario(id: string): Promise<ScenarioDetail> {
  return json<ScenarioDetail>(await fetch(`/api/scenarios/${encodeURIComponent(id)}`));
}
/** Predict -> reveal. Grading/log/debrief/facts are the backend's. */
export async function runScenario(
  id: string, prediction: string | null, controls: Record<string, boolean>,
): Promise<ScenarioRunResult> {
  return json<ScenarioRunResult>(
    await fetch(`/api/scenarios/${encodeURIComponent(id)}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prediction, controls }),
    }),
  );
}
/** Session-scoped scenario run history (completion evidence). */
export async function fetchScenarioRuns(): Promise<ScenarioRunRow[]> {
  const data = await json<{ runs: ScenarioRunRow[] }>(await fetch('/api/runs?limit=100'));
  return data.runs;
}

// --- M3 MVP networking labs (validation/simulation are backend simcore's) ---
export async function fetchMvpLabs(): Promise<MvpLabSummary[]> {
  const data = await json<{ labs: MvpLabSummary[] }>(await fetch('/api/mvp-labs'));
  return data.labs;
}
export async function fetchMvpLab(id: string): Promise<MvpLabDetail> {
  return json<MvpLabDetail>(await fetch(`/api/mvp-labs/${encodeURIComponent(id)}`));
}
/** Validate the edited lab topology (+ optional NSG identification answer). */
export async function validateMvpLab(
  id: string, topology: SimTopology, answers?: NsgAnswer,
): Promise<MvpValidateResult> {
  return json<MvpValidateResult>(
    await fetch(`/api/mvp-labs/${encodeURIComponent(id)}/validate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topology, ...(answers ? { answers } : {}) }),
    }),
  );
}

// --- M1.4 simulation-run history (diagnostics + lab validations) ---
export async function fetchSimulationRuns(limit = 20): Promise<SimulationRunRow[]> {
  const data = await json<{ runs: SimulationRunRow[] }>(
    await fetch(`/api/simulation-runs?limit=${limit}`),
  );
  return data.runs;
}
/** Replay a recorded run server-side; result says whether it matches. */
export async function replaySimulationRun(id: number): Promise<ReplayResult> {
  return json<ReplayResult>(
    await fetch(`/api/simulation-runs/${id}/replay`, { method: 'POST' }),
  );
}
