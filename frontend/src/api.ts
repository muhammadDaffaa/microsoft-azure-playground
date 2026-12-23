import type { CatalogService, LabResource, SimResult } from './types';
import { toProjectDocument, toSimcoreTopology } from './topology';

// Same-origin relative API; session cookie isolation is handled by the
// backend (anonymous pg_session cookie), unchanged from the old UI.
async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.text();
    let detail = body.slice(0, 400);
    try {
      const parsed = JSON.parse(body) as { detail?: unknown };
      const d = parsed.detail as { findings?: { message: string }[] } | string | undefined;
      if (typeof d === 'string') detail = d;
      else if (d?.findings) detail = d.findings.map((f) => f.message).join('; ');
    } catch { /* keep raw body */ }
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
export async function saveProject(name: string, resources: LabResource[]) {
  return json<{ id?: number; name?: string; schema_version?: number }>(
    await fetch('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(toProjectDocument(name, resources)),
    }),
  );
}

export async function listProjects(): Promise<{ id: number; name: string }[]> {
  const data = await json<{ projects: { id: number; name: string }[] }>(
    await fetch('/api/projects'),
  );
  return data.projects;
}
