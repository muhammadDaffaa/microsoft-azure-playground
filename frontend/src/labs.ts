// Labs parity (M2.6): classic 5 predict-reveal scenarios in the workspace.
// All simulation/grading is the backend scenario engine's (POST
// /api/scenarios/{id}/run, same as classic UI) — nothing is simulated or
// graded client-side. This module only holds types + pure presentation
// helpers so they can be unit-tested.
import type { LabResource } from './types';

export interface ScenarioSummary {
  id: string; title: string; question: string; objective: string;
  weak_area?: string | null;
}
export interface ScenarioNode { id: string; service: string; tier?: string; zone?: string }
export interface ScenarioEdge { from: string; to: string; kind?: string }
export interface ScenarioDetail {
  id: string; title: string; question: string; objective: string;
  weakArea?: string;
  controlsAvailable?: string[];
  initialState: {
    nodes: ScenarioNode[]; edges?: ScenarioEdge[];
    controls?: Record<string, boolean>;
  };
  injects?: { kind: string; attack?: string; zone?: string }[];
  // public_scenario strips `correct`/`outcomeOptions`; explanation/sourceUrl
  // stay in the payload but the UI must not show them before reveal.
  decisions?: { prompt?: string; options?: string[] }[];
}
export interface ScenarioRunResult {
  scenario_id: string; run_id?: number; outcome_key: string;
  outcome?: Record<string, unknown>;
  log: { step: number; kind?: string; message: string; status?: string }[];
  grading: null | {
    prediction: string; expected: string; correct: boolean;
    explanation?: string; source_url?: string; weak_area?: string | null;
  };
  debrief?: {
    quiz?: { q: string; options: string[]; correct: string }[];
    teachBack?: string;
  };
  facts?: { claim: string; status?: string; sourceUrl?: string; checkedDate?: string }[];
}
export interface ScenarioRunRow {
  id: number; scenario_id: string; correct: number | null; outcome_key?: string;
}

// Control labels copied verbatim from backend app/engine.py CONTROLS.
export const CONTROL_LABELS: Record<string, string> = {
  waf: 'Azure WAF (AWAF) on entry (Prevention mode assumed)',
  private_endpoint: 'Private Endpoint for data',
  private_dns_linked: 'Private DNS zone linked to VNet',
  managed_identity: 'Managed Identity (no secrets in config)',
  ddos: 'DDoS Protection plan',
  backup: 'Backup / soft-delete on data',
};

/** Initial control state for a lab: scenario initialState, restricted to
 *  controlsAvailable (classic behaviour); missing keys default off except
 *  private_dns_linked, which the backend defaults on. */
export function initialControls(d: ScenarioDetail): Record<string, boolean> {
  const out: Record<string, boolean> = {};
  for (const k of d.controlsAvailable ?? Object.keys(CONTROL_LABELS)) {
    out[k] = d.initialState.controls?.[k] ?? k === 'private_dns_linked';
  }
  return out;
}

/** Honest canvas mapping: scenario nodes are catalog services, not simcore
 *  resources. Only virtual-network nodes map to a workspace resource; the
 *  scenario data carries no CIDR, so addressSpace stays empty (MISSING —
 *  user sets it in the Inspector) instead of an invented range. */
export function scenarioCanvasResources(d: ScenarioDetail): LabResource[] {
  return d.initialState.nodes
    .filter((n) => n.service === 'virtual-network')
    .map((n, i) => ({
      id: `lab-${n.id}`, kind: 'vnet' as const, name: n.id,
      addressSpace: '', x: 40 + i * 680, y: 40,
    }));
}

export function unmappedNodeCount(d: ScenarioDetail): number {
  return d.initialState.nodes.filter((n) => n.service !== 'virtual-network').length;
}

/** A lab completes when it has been revealed and every debrief quiz
 *  question is answered correctly (no quiz = reveal alone completes). */
export function labComplete(
  revealed: boolean,
  quiz: { correct: string }[] | undefined,
  answers: Record<number, string>,
): boolean {
  if (!revealed) return false;
  return (quiz ?? []).every((q, i) => answers[i] === q.correct);
}

const DONE_KEY = 'pg-labs-completed';
export function loadCompleted(storage: Pick<Storage, 'getItem'>): string[] {
  try {
    const v = JSON.parse(storage.getItem(DONE_KEY) ?? '[]') as unknown;
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch { return []; }
}
export function saveCompleted(storage: Pick<Storage, 'setItem'>, ids: string[]): void {
  try { storage.setItem(DONE_KEY, JSON.stringify([...new Set(ids)])); } catch { /* private mode */ }
}
