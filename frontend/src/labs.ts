// Labs parity (M2.6): classic 5 predict-reveal scenarios in the workspace.
// All simulation/grading is the backend scenario engine's (POST
// /api/scenarios/{id}/run, same as classic UI) — nothing is simulated or
// graded client-side. This module only holds types + pure presentation
// helpers so they can be unit-tested.
import type { LabResource, SimEvent } from './types';
import { fromSimcoreTopology, toSimcoreTopology } from './topology';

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
/** M3 MVP labs keep their own completed set, separate from classic labs. */
export const MVP_DONE_KEY = 'pg-mvp-labs-completed';
function loadIds(storage: Pick<Storage, 'getItem'>, key: string): string[] {
  try {
    const v = JSON.parse(storage.getItem(key) ?? '[]') as unknown;
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch { return []; }
}
function saveIds(storage: Pick<Storage, 'setItem'>, key: string, ids: string[]): void {
  try { storage.setItem(key, JSON.stringify([...new Set(ids)])); } catch { /* private mode */ }
}
export function loadCompleted(storage: Pick<Storage, 'getItem'>): string[] {
  return loadIds(storage, DONE_KEY);
}
export function saveCompleted(storage: Pick<Storage, 'setItem'>, ids: string[]): void {
  saveIds(storage, DONE_KEY, ids);
}
export function loadMvpCompleted(storage: Pick<Storage, 'getItem'>): string[] {
  return loadIds(storage, MVP_DONE_KEY);
}
export function saveMvpCompleted(storage: Pick<Storage, 'setItem'>, ids: string[]): void {
  saveIds(storage, MVP_DONE_KEY, ids);
}

// --- M3 MVP networking labs + M1.4 simulation-run history ------------------
// Backend contract (validation/simulation/grading are server-side only):
//   GET  /api/mvp-labs                 -> { labs: MvpLabSummary[] }
//   GET  /api/mvp-labs/{id}            -> MvpLabDetail
//   POST /api/mvp-labs/{id}/validate   -> MvpValidateResult
//   GET  /api/simulation-runs?limit=   -> { runs: SimulationRunRow[] }
//   POST /api/simulation-runs/{id}/replay -> ReplayResult
// Helpers below only edit topology configuration (associations, routes,
// prefixes, tunnel state) — no routing/NSG logic is computed client-side.

/** One simcore topology resource; unknown config keys are preserved as-is. */
export interface SimResource {
  id: string;
  type: string;
  parent_id?: string;
  config: Record<string, unknown>;
  [key: string]: unknown;
}
export interface SimTopology {
  resources: SimResource[];
  connections: unknown[];
}

export interface MvpLabSummary {
  track?: string; level?: number;
  id: string; title: string; objective: string;
  tasks: string[]; hints: string[];
}
export interface MvpLabCheck { id: string; label: string; points: number }
export interface MvpLabDetail extends MvpLabSummary {
  initial_topology: SimTopology;
  request?: Record<string, unknown> | null;
  checks: MvpLabCheck[];
}
export interface MvpCheckResult extends MvpLabCheck {
  passed: boolean; detail?: string;
}
export interface MvpValidateResult {
  lab_id: string; passed: boolean; score: number; max_score: number;
  checks: MvpCheckResult[];
  simulation: { outcome: string; explanation: string; events: SimEvent[] };
  run_id?: number; snapshot_hash?: string; engine_version?: string;
  completion_report?: string | Record<string, unknown> | null;
}
/** NSG-blocking lab answer: which rule blocked the traffic. */
export interface NsgAnswer { rule_name?: string; priority?: number; scope?: string }

export interface SimulationRunRow {
  id: number; kind: string; outcome: string;
  snapshot_hash?: string; engine_version?: string;
  created_at?: string | number; lab_id?: string | null;
}
export interface ReplayResult {
  replay_of: number; matches_original: boolean; run_id?: number;
  outcome?: string; explanation?: string; events?: SimEvent[];
  snapshot_hash?: string; engine_version?: string;
  [key: string]: unknown;
}

/** Resource types the canvas can edit (vnet/subnet/vm/nsg). Everything else
 *  (route table, peering, gateways, on-prem…) stays in the lab topology and
 *  is edited through the guided configuration controls. */
export const CANVAS_TYPES = new Set([
  'azure.virtualNetwork', 'azure.subnet',
  'azure.networkInterface', 'azure.networkSecurityGroup',
]);

export function cloneTopology(t: SimTopology): SimTopology {
  return JSON.parse(JSON.stringify(t)) as SimTopology;
}

export function resourcesOfType(t: SimTopology, ...types: string[]): SimResource[] {
  return t.resources.filter((r) => types.includes(r.type));
}
export function unsupportedResources(t: SimTopology): SimResource[] {
  return t.resources.filter((r) => !CANVAS_TYPES.has(r.type));
}

/** Supported lab resources as canvas resources (existing conversion). */
export function labCanvasResources(t: SimTopology): LabResource[] {
  return fromSimcoreTopology({
    resources: t.resources.filter((r) => CANVAS_TYPES.has(r.type)),
    connections: [],
  });
}

// Config keys the canvas conversion owns per type: when the canvas value is
// absent (e.g. NSG association removed), the lab value must not survive.
const CANVAS_OWNED_KEYS: Record<string, string[]> = {
  'azure.virtualNetwork': ['address_spaces'],
  'azure.subnet': ['prefix', 'nsg_id'],
  'azure.networkInterface': ['private_ip', 'nsg_id'],
  'azure.networkSecurityGroup': ['rules'],
};

/** Merge the current canvas into the lab topology: supported resources are
 *  replaced by their canvas versions (same id keeps extra lab config keys
 *  such as route_table_id), unsupported resources and all connections from
 *  the lab topology are preserved untouched. Supported lab resources that
 *  are no longer on the canvas are dropped (canvas is the edited truth). */
export function mergeCanvasIntoLabTopology(
  lab: SimTopology, canvas: LabResource[],
): SimTopology {
  const converted = toSimcoreTopology(canvas).resources as SimResource[];
  const byId = new Map(converted.map((r) => [r.id, r]));
  const out: SimResource[] = [];
  for (const r of lab.resources) {
    if (!CANVAS_TYPES.has(r.type)) { out.push(cloneTopology({ resources: [r], connections: [] }).resources[0]); continue; }
    const c = byId.get(r.id);
    if (!c) continue; // deleted on canvas
    byId.delete(r.id);
    const config: Record<string, unknown> = { ...r.config, ...c.config };
    for (const k of CANVAS_OWNED_KEYS[r.type] ?? []) {
      if (!(k in c.config)) delete config[k];
    }
    out.push({
      ...r, ...c, config,
      ...(c.parent_id ? { parent_id: c.parent_id } : {}),
    });
  }
  for (const c of byId.values()) out.push(c); // added on canvas
  return { resources: out, connections: cloneTopology(lab).connections };
}

/** Short human detail for one resource, from its config (display only). */
export function resourceDetail(r: SimResource): string {
  const c = r.config ?? {};
  const parts: string[] = [];
  const list = (v: unknown) => (Array.isArray(v) ? v.join(', ') : '');
  if (list(c.address_spaces)) parts.push(list(c.address_spaces));
  if (typeof c.prefix === 'string' && c.prefix) parts.push(c.prefix);
  if (typeof c.private_ip === 'string' && c.private_ip) parts.push(c.private_ip);
  if (list(c.address_prefixes)) parts.push(`prefixes ${list(c.address_prefixes)}`);
  if (Array.isArray(c.rules)) parts.push(`${c.rules.length} custom rule(s)`);
  if (Array.isArray(c.routes)) parts.push(`${c.routes.length} route(s)`);
  if (typeof c.nsg_id === 'string') parts.push(`NSG ${c.nsg_id}`);
  if (list(c.asg_ids)) parts.push(`ASG ${list(c.asg_ids)}`);
  if (typeof c.route_table_id === 'string') parts.push(`route table ${c.route_table_id}`);
  const tunnel = c.tunnel_state ?? c.state ?? c.status;
  if (typeof tunnel === 'string' && tunnel) parts.push(`tunnel ${tunnel}`);
  if (r.parent_id) parts.push(`in ${r.parent_id}`);
  return parts.join(' · ');
}

export interface TopologySummaryRow { id: string; type: string; detail: string; canvas: boolean }
export function topologySummary(t: SimTopology): TopologySummaryRow[] {
  return t.resources.map((r) => ({
    id: r.id, type: r.type, detail: resourceDetail(r), canvas: CANVAS_TYPES.has(r.type),
  }));
}

function withResource(
  t: SimTopology, id: string, patch: (r: SimResource) => SimResource,
): SimTopology {
  const next = cloneTopology(t);
  next.resources = next.resources.map((r) => (r.id === id ? patch(r) : r));
  return next;
}

/** Configuration action: add a NIC to an application security group
 *  (NIC config `asg_ids[]`). Immutable, deduped (existing order kept, new
 *  id appended), all other config preserved. Unknown NIC / empty ids are
 *  a no-op (still returns a fresh topology). */
export function addNicToAsg(
  t: SimTopology, nicId: string, asgId: string,
): SimTopology {
  if (!nicId || !asgId) return cloneTopology(t);
  return withResource(t, nicId, (r) => {
    const existing = Array.isArray(r.config.asg_ids)
      ? r.config.asg_ids.filter((x): x is string => typeof x === 'string')
      : [];
    const asgIds = [...new Set([...existing, asgId])];
    return { ...r, config: { ...r.config, asg_ids: asgIds } };
  });
}

/** Configuration action: associate a route table to a subnet. */
export function associateRouteTable(
  t: SimTopology, subnetId: string, routeTableId: string,
): SimTopology {
  return withResource(t, subnetId, (r) => ({
    ...r, config: { ...r.config, route_table_id: routeTableId },
  }));
}

export interface UdrRoute {
  name: string; address_prefix: string;
  next_hop_type: string; next_hop_ip_address?: string;
}
/** Configuration action: add (or replace by name) a UDR route row. Key names
 *  follow existing route rows when present, else the simcore convention. */
export function addUdrRoute(t: SimTopology, routeTableId: string, route: UdrRoute): SimTopology {
  return withResource(t, routeTableId, (r) => {
    const routes = Array.isArray(r.config.routes)
      ? [...(r.config.routes as Record<string, unknown>[])] : [];
    const sample = routes[0] ?? {};
    const prefixKey = 'address_prefix' in sample && !('prefix' in sample) ? 'address_prefix' : 'prefix';
    const row: Record<string, unknown> = {
      name: route.name,
      [prefixKey]: route.address_prefix,
      next_hop_type: route.next_hop_type,
      ...(route.next_hop_ip_address ? { next_hop_ip: route.next_hop_ip_address } : {}),
    };
    const i = routes.findIndex((x) => x.name === route.name);
    if (i >= 0) routes[i] = { ...routes[i], ...row }; else routes.push(row);
    return { ...r, config: { ...r.config, routes } };
  });
}

/** Current primary CIDR of a resource (display/prefill only). */
export function resourceCidr(r: SimResource): string {
  const c = r.config ?? {};
  if (Array.isArray(c.address_spaces)) return String(c.address_spaces[0] ?? '');
  if (typeof c.prefix === 'string') return c.prefix;
  if (Array.isArray(c.address_prefixes)) return String(c.address_prefixes[0] ?? '');
  return '';
}

/** Configuration action: fix a resource CIDR (VNet address space, subnet
 *  prefix, or first local-network-gateway prefix — whichever key exists). */
export function setResourceCidr(t: SimTopology, resourceId: string, cidr: string): SimTopology {
  return withResource(t, resourceId, (r) => {
    const c = { ...r.config };
    if (Array.isArray(c.address_spaces)) c.address_spaces = [cidr, ...c.address_spaces.slice(1)];
    else if (typeof c.prefix === 'string' || r.type === 'azure.subnet') c.prefix = cidr;
    else if (Array.isArray(c.address_prefixes)) c.address_prefixes = [cidr, ...c.address_prefixes.slice(1)];
    else c.address_spaces = [cidr];
    return { ...r, config: c };
  });
}

/** Configuration action: set local network gateway address prefixes. */
export function setLocalNetworkPrefixes(
  t: SimTopology, lngId: string, prefixes: string[],
): SimTopology {
  return withResource(t, lngId, (r) => {
    const c = { ...r.config };
    if (Array.isArray(c.prefixes) && !Array.isArray(c.address_prefixes)) c.prefixes = prefixes;
    else c.address_prefixes = prefixes;
    return { ...r, config: c };
  });
}

/** Configuration action: set VPN tunnel state (key follows existing config). */
export function setTunnelState(t: SimTopology, connectionId: string, state: string): SimTopology {
  return withResource(t, connectionId, (r) => {
    const c = { ...r.config };
    const key = 'tunnel_state' in c ? 'tunnel_state'
      : 'state' in c ? 'state' : 'status' in c ? 'status' : 'state';
    c[key] = state.toLowerCase();
    return { ...r, config: c };
  });
}
export function tunnelState(r: SimResource): string {
  const v = r.config?.tunnel_state ?? r.config?.state ?? r.config?.status;
  return typeof v === 'string' ? v : '';
}

/** Build validate `answers` from the NSG identification inputs; empty
 *  fields are omitted, all-empty returns undefined (no answers sent). */
export function buildNsgAnswers(input: {
  ruleName: string; priority: string; scope: string;
}): NsgAnswer | undefined {
  const out: NsgAnswer = {};
  if (input.ruleName.trim()) out.rule_name = input.ruleName.trim();
  const p = Number(input.priority);
  if (input.priority.trim() && Number.isFinite(p)) out.priority = p;
  if (input.scope.trim()) out.scope = input.scope.trim();
  return Object.keys(out).length ? out : undefined;
}

/** Compact one-line label for a simulation-run history row. */
export function runLabel(run: SimulationRunRow): string {
  const when = run.created_at == null ? ''
    : typeof run.created_at === 'number'
      ? new Date(run.created_at * (run.created_at < 1e12 ? 1000 : 1)).toLocaleString()
      : String(run.created_at);
  return [
    `#${run.id}`, run.kind, run.outcome,
    run.lab_id ? `lab ${run.lab_id}` : '',
    run.snapshot_hash ? `hash ${run.snapshot_hash.slice(0, 8)}` : '',
    run.engine_version ?? '', when,
  ].filter(Boolean).join(' · ');
}
