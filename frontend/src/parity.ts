import type { LabResource } from './types';
import { costServiceForKind } from './registry';
import {
  cleanGovernance, emptyGovernance, type GovernanceState,
} from './governance';
export type { GovernanceState } from './governance';

// M2.6 parity state: hierarchy setup, regions, cost. Shapes mirror the
// backend contract in app/main.py (clean_hierarchy/clean_setup, region_a/b)
// and app/regions.py / app/pricing.py responses. No Azure rules live here —
// the backend validates hierarchy/setup and computes availability + cost.

export interface ManagementGroup { id: string; name: string; parent_id: string | null }
export interface Subscription { id: string; name: string; management_group_id: string }
export interface ResourceGroup {
  id: string; name: string; subscription_id: string; region_id: string;
}
export interface Hierarchy {
  management_groups: ManagementGroup[];
  subscriptions: Subscription[];
  resource_groups: ResourceGroup[];
}
export type AwafMode = 'Prevention' | 'Detection' | 'Off';
export interface Setup {
  management_group_id: string;
  subscription_id: string;
  resource_group_id: string;
  awaf_mode: AwafMode;
}
/** Everything parity adds to a project document, beyond topology/layout. */
export interface ProjectMeta {
  hierarchy: Hierarchy;
  setup: Setup;
  regionA: string;
  regionB: string;
  /** Schema v4 governance assignments (modelled objects only). */
  governance: GovernanceState;
}

// Mirrors DEFAULT_HIERARCHY in app/main.py (educational model, not real Azure).
export const defaultHierarchy: Hierarchy = {
  management_groups: [
    { id: 'mg-root', name: 'Tenant Root Group', parent_id: null },
    { id: 'mg-platform', name: 'Platform', parent_id: 'mg-root' },
    { id: 'mg-landing-zones', name: 'Landing Zones', parent_id: 'mg-root' },
  ],
  subscriptions: [
    { id: 'sub-platform', name: 'Platform', management_group_id: 'mg-platform' },
    { id: 'sub-production', name: 'Production', management_group_id: 'mg-landing-zones' },
  ],
  resource_groups: [
    { id: 'rg-hub-network', name: 'rg-hub-network', subscription_id: 'sub-platform', region_id: 'indonesiacentral' },
    { id: 'rg-app-prod', name: 'rg-app-prod', subscription_id: 'sub-production', region_id: 'indonesiacentral' },
    { id: 'rg-data-prod', name: 'rg-data-prod', subscription_id: 'sub-production', region_id: 'indonesiacentral' },
  ],
};
export const defaultSetup: Setup = {
  management_group_id: 'mg-landing-zones',
  subscription_id: 'sub-production',
  resource_group_id: 'rg-app-prod',
  awaf_mode: 'Prevention',
};
export const defaultMeta: ProjectMeta = {
  hierarchy: defaultHierarchy,
  setup: defaultSetup,
  regionA: 'indonesiacentral',
  regionB: 'southeastasia',
  governance: emptyGovernance(),
};

export function cloneMeta(m: ProjectMeta): ProjectMeta {
  const out = JSON.parse(JSON.stringify(m)) as ProjectMeta;
  // Old drafts/documents predate governance: default, never crash.
  out.governance = cleanGovernance(out.governance);
  return out;
}

/** Repair a possibly-stale setup chain against the hierarchy (same fallback
 *  preference as backend default_setup: rg-app-prod chain, else first RG).
 *  The backend still re-validates on save; this only keeps the UI coherent. */
export function repairSetup(h: Hierarchy, setup: Setup): Setup {
  const rg = h.resource_groups.find((r) => r.id === setup.resource_group_id)
    ?? h.resource_groups.find((r) => r.id === 'rg-app-prod')
    ?? h.resource_groups[0];
  const sub = h.subscriptions.find((s) => s.id === rg?.subscription_id)
    ?? h.subscriptions[0];
  return {
    management_group_id: sub?.management_group_id ?? setup.management_group_id,
    subscription_id: sub?.id ?? setup.subscription_id,
    resource_group_id: rg?.id ?? setup.resource_group_id,
    awaf_mode: ['Prevention', 'Detection', 'Off'].includes(setup.awaf_mode)
      ? setup.awaf_mode : 'Prevention',
  };
}

/** Parse hierarchy/setup/regions out of a project document; absent or
 *  malformed pieces fall back to defaults (backend validates on save). */
export function metaFromDocument(doc: Record<string, unknown>): ProjectMeta {
  const h = doc.hierarchy as Hierarchy | undefined;
  const hierarchy: Hierarchy =
    h && Array.isArray(h.management_groups) && Array.isArray(h.subscriptions)
      && Array.isArray(h.resource_groups) && h.resource_groups.length
      ? h : cloneMeta(defaultMeta).hierarchy;
  const setup = repairSetup(hierarchy, { ...defaultSetup, ...(doc.setup as Setup | undefined) });
  return {
    hierarchy,
    setup,
    regionA: typeof doc.region_a === 'string' && doc.region_a ? doc.region_a : defaultMeta.regionA,
    regionB: typeof doc.region_b === 'string' && doc.region_b ? doc.region_b : defaultMeta.regionB,
    governance: cleanGovernance(doc.governance),
  };
}

/** Idempotent ALZ template: ensure Platform/Landing Zones structure exists. */
export function withAlzTemplate(h: Hierarchy, regionId: string): Hierarchy {
  const out = cloneMeta({ ...defaultMeta, hierarchy: h }).hierarchy;
  const mg = (id: string, name: string, parent_id: string | null) => {
    if (!out.management_groups.some((m) => m.id === id)) out.management_groups.push({ id, name, parent_id });
  };
  const sub = (id: string, name: string, management_group_id: string) => {
    if (!out.subscriptions.some((s) => s.id === id)) out.subscriptions.push({ id, name, management_group_id });
  };
  const rg = (id: string, name: string, subscription_id: string) => {
    if (!out.resource_groups.some((r) => r.id === id)) {
      out.resource_groups.push({ id, name, subscription_id, region_id: regionId });
    }
  };
  mg('mg-root', 'Tenant Root Group', null);
  mg('mg-platform', 'Platform', 'mg-root');
  mg('mg-landing-zones', 'Landing Zones', 'mg-root');
  sub('sub-platform', 'Platform', 'mg-platform');
  sub('sub-production', 'Production', 'mg-landing-zones');
  rg('rg-hub-network', 'rg-hub-network', 'sub-platform');
  rg('rg-app-prod', 'rg-app-prod', 'sub-production');
  rg('rg-data-prod', 'rg-data-prod', 'sub-production');
  return out;
}

export interface Region {
  id: string; name: string; az_count: number; paired: string | null;
  location: string; geography: string; area: string; flags: string[];
  type_model: string; source_url: string; checked_at: string;
}
export interface RegionAvailability {
  region: Region;
  counts: Record<string, number>;
  model: string;
  exact_url: string;
  checked_at: string;
}
export interface RegionCommunication {
  primary: Region; secondary: Region; same_region: boolean; paired: boolean;
  paths: { id: string; label: string; kind: string }[];
  facts: string[]; source_url: string; checked_at: string;
}
export interface CostLine {
  service: string; name: string; qty: number; status: string;
  monthly: number | null; note?: string; assumption?: string;
  sku?: string; meter?: string; meter_region?: string;
}
export interface CostEstimate {
  label: string; currency: string; region: string; basis: string;
  monthly_total: number; priced_nodes: number; total_nodes: number;
  complete: boolean; lines: CostLine[]; excluded: string;
  source: string; source_url: string; fetched_at: string | null;
  stale_cache: boolean;
}

/** Workspace resource -> catalog service for /api/cost, via the
 *  generated registry pricing mapping (registry.ts costServiceForKind:
 *  baseline/usage-only services are sent, the backend prices or reports
 *  MISSING). Subnet/NSG/peering/route-table have no catalog service in
 *  this mapping, so they are reported as unpriced locally instead of
 *  being sent as a guessed service id. */
export function costNodes(resources: LabResource[]): { nodes: { service: string }[]; unpriced: number } {
  const nodes: { service: string }[] = [];
  let unpriced = 0;
  for (const r of resources) {
    const service = costServiceForKind(r.kind);
    if (service) nodes.push({ service });
    else unpriced += 1;
  }
  return { nodes, unpriced };
}
