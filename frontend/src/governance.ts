import type { LabResource } from './types';
import type { Hierarchy, Setup } from './parity';

// Landing Zone scope helpers (30 Dec 2026). Mirror of backend
// app/governance.py semantics: tenant root -> management group ->
// subscription -> resource group; RBAC and Policy are separate
// inheritance chains; assignments are modelled objects only (policy
// evaluation is out of scope, never invented here). Pure functions.

export interface RbacAssignment {
  id: string; scope_id: string; role: string; principal: string;
}
export interface PolicyAssignment {
  id: string; scope_id: string; policy: string;
}
export interface GovernanceState {
  rbac_assignments: RbacAssignment[];
  policy_assignments: PolicyAssignment[];
}
export type AssignmentKind = 'rbac_assignments' | 'policy_assignments';

export const emptyGovernance = (): GovernanceState => ({
  rbac_assignments: [], policy_assignments: [],
});

export type ScopeKind =
  | 'tenantRoot' | 'managementGroup' | 'subscription' | 'resourceGroup';
export interface Scope {
  id: string; kind: ScopeKind; name: string; parentId: string | null;
}

/** All governance scopes derived from the hierarchy (backend shape). */
export function allScopes(h: Hierarchy): Scope[] {
  const root = h.management_groups.find((m) => !m.parent_id)
    ?? h.management_groups[0];
  if (!root) return [];
  return [
    { id: root.id, kind: 'tenantRoot', name: root.name, parentId: null },
    ...h.management_groups.filter((m) => m.id !== root.id).map((m) => ({
      id: m.id, kind: 'managementGroup' as const, name: m.name,
      parentId: m.parent_id ?? root.id,
    })),
    ...h.subscriptions.map((s) => ({
      id: s.id, kind: 'subscription' as const, name: s.name,
      parentId: s.management_group_id,
    })),
    ...h.resource_groups.map((r) => ({
      id: r.id, kind: 'resourceGroup' as const, name: r.name,
      parentId: r.subscription_id,
    })),
  ];
}

export function scopeName(h: Hierarchy, scopeId: string): string {
  return allScopes(h).find((s) => s.id === scopeId)?.name ?? scopeId;
}

/** Root -> ... -> scopeId inheritance path. Unknown scope = []. */
export function scopeChain(h: Hierarchy, scopeId: string): Scope[] {
  const byId = new Map(allScopes(h).map((s) => [s.id, s]));
  const chain: Scope[] = [];
  const seen = new Set<string>();
  let cur: string | null = scopeId;
  while (cur && byId.has(cur) && !seen.has(cur)) {
    seen.add(cur);
    chain.push(byId.get(cur) as Scope);
    cur = (byId.get(cur) as Scope).parentId;
  }
  return chain.length && chain[chain.length - 1].parentId === null
    ? chain.reverse() : [];
}

/** Breadcrumb chain for the active setup (root -> MG -> sub -> RG). */
export function breadcrumbChain(h: Hierarchy, setup: Setup): Scope[] {
  return scopeChain(h, setup.resource_group_id);
}

/** Coherent setup chain for an RG (repairSetup semantics, from the RG up). */
export function setupForRg(
  h: Hierarchy, rgId: string, awaf: Setup['awaf_mode'],
): Setup | null {
  const rg = h.resource_groups.find((r) => r.id === rgId);
  const sub = h.subscriptions.find((s) => s.id === rg?.subscription_id);
  if (!rg || !sub) return null;
  return {
    management_group_id: sub.management_group_id,
    subscription_id: sub.id,
    resource_group_id: rg.id,
    awaf_mode: awaf,
  };
}

/** Effective RG of a resource: its binding when valid, else the active
 *  setup RG (legacy/unbound resources display + save under the setup RG;
 *  an explicitly missing RG stays visible as a validation issue). */
export function resourceRgId(
  r: LabResource, h: Hierarchy, setup: Setup,
): string {
  return r.resourceGroupId
    && h.resource_groups.some((g) => g.id === r.resourceGroupId)
    ? r.resourceGroupId : setup.resource_group_id;
}

/** Resource count per RG id (effective binding, fallback included). */
export function rgCounts(
  resources: LabResource[], h: Hierarchy, setup: Setup,
): Map<string, number> {
  const counts = new Map<string, number>(
    h.resource_groups.map((g) => [g.id, 0]));
  for (const r of resources) {
    const id = resourceRgId(r, h, setup);
    counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  return counts;
}

export interface EffectiveAssignment {
  id: string;
  scopeId: string;
  scopeName: string;
  label: string;
  principal?: string;
  inherited: boolean;
}

/** Assignments applying at an RG: own + inherited, chains separate. */
export function effectiveAssignments(
  gov: GovernanceState, h: Hierarchy, rgId: string,
): { policy: EffectiveAssignment[]; rbac: EffectiveAssignment[] } {
  const chainIds = new Set(scopeChain(h, rgId).map((s) => s.id));
  const name = (id: string) => scopeName(h, id);
  return {
    policy: gov.policy_assignments
      .filter((a) => chainIds.has(a.scope_id))
      .map((a) => ({
        id: a.id, scopeId: a.scope_id, scopeName: name(a.scope_id),
        label: a.policy, inherited: a.scope_id !== rgId,
      })),
    rbac: gov.rbac_assignments
      .filter((a) => chainIds.has(a.scope_id))
      .map((a) => ({
        id: a.id, scopeId: a.scope_id, scopeName: name(a.scope_id),
        label: a.role, principal: a.principal,
        inherited: a.scope_id !== rgId,
      })),
  };
}

function cleanRows<T extends { id: string }>(
  raw: unknown, make: (r: Record<string, unknown>) => T | null,
): T[] {
  if (!Array.isArray(raw)) return [];
  const out: T[] = [];
  const seen = new Set<string>();
  for (const entry of raw.slice(0, 100)) {
    if (!entry || typeof entry !== 'object') continue;
    const row = make(entry as Record<string, unknown>);
    if (!row || seen.has(row.id)) continue;
    seen.add(row.id);
    out.push(row);
  }
  return out;
}

const str = (v: unknown, max: number) =>
  (typeof v === 'string' ? v.trim().slice(0, max) : '');

/** Parse governance from a project document (v4; v3/absent = empty).
 *  Well-formed assignments to unknown scopes are kept: the UI lists
 *  them and the backend 422 surfaces on save — never a crash, never
 *  silently dropped. */
export function cleanGovernance(raw: unknown): GovernanceState {
  const g = (raw && typeof raw === 'object' ? raw : {}) as
    Record<string, unknown>;
  return {
    rbac_assignments: cleanRows<RbacAssignment>(g.rbac_assignments, (r) => {
      const id = str(r.id, 64); const scope = str(r.scope_id, 128);
      const role = str(r.role, 90);
      return id && scope && role
        ? { id, scope_id: scope, role, principal: str(r.principal, 90) }
        : null;
    }),
    policy_assignments: cleanRows<PolicyAssignment>(
      g.policy_assignments, (r) => {
        const id = str(r.id, 64); const scope = str(r.scope_id, 128);
        const policy = str(r.policy, 90);
        return id && scope && policy ? { id, scope_id: scope, policy } : null;
      }),
  };
}
