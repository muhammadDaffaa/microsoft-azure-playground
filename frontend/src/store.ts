import { create } from 'zustand';
import type { LabResource, NsgRule, ResourceKind, SimResult } from './types';
import {
  defaultDenyRule, defaultLab, isResultStale, nextId, topologyFingerprint,
} from './topology';
import {
  cloneMeta, defaultMeta, repairSetup, withAlzTemplate,
  type CostEstimate, type Hierarchy, type ProjectMeta, type Setup,
} from './parity';
import type { LatestLabResult } from './markdownExport';

/** Cost estimate held for display + Markdown export. `fingerprint` is the
 *  topology+Region A it was computed from, so exports can mark it STALE. */
export interface HeldCost {
  estimate: CostEstimate;
  unpriced: number;
  fingerprint: string;
}

export type Mode = 'Learn' | 'Build' | 'Test';

interface State {
  resources: LabResource[];
  selectedId: string | null;
  mode: Mode;
  projectName: string;
  /** Saved project currently open; Save updates it instead of duplicating. */
  projectId: number | null;
  /** M2.6 parity: hierarchy setup + Region A/B (persisted in the project). */
  meta: ProjectMeta;
  result: SimResult | null;
  /** Fingerprint of the topology the current result was computed from. */
  runFingerprint: string | null;
  /** Latest cost estimate run this session (Markdown export source). */
  cost: HeldCost | null;
  /** Latest lab result run this session (Markdown export source). */
  latestLab: LatestLabResult | null;
  playhead: number; // index of current event, -1 = none
  playing: boolean;
  speed: number; // events per second
  error: string | null;
  notice: string | null;
  setMode: (m: Mode) => void;
  setProjectName: (n: string) => void;
  setProjectId: (id: number | null) => void;
  select: (id: string | null) => void;
  update: (id: string, patch: Partial<LabResource>) => void;
  move: (id: string, x: number, y: number) => void;
  add: (kind: ResourceKind) => void;
  remove: (id: string) => void;
  restore: (resources: LabResource[]) => void;
  replaceAll: (resources: LabResource[], name?: string, meta?: ProjectMeta) => void;
  setSetup: (patch: Partial<Setup>) => void;
  setRegion: (which: 'regionA' | 'regionB', id: string) => void;
  renameHierarchy: (list: keyof Hierarchy, id: string, name: string) => void;
  addHierarchy: (list: keyof Hierarchy, name: string) => void;
  setRgRegion: (rgId: string, regionId: string) => void;
  applyAlzTemplate: () => void;
  addRule: (nsgId: string) => void;
  updateRule: (nsgId: string, index: number, patch: Partial<NsgRule>) => void;
  removeRule: (nsgId: string, index: number) => void;
  setResult: (r: SimResult | null, fingerprint?: string | null) => void;
  setCost: (c: HeldCost | null) => void;
  setLatestLab: (l: LatestLabResult | null) => void;
  setPlayhead: (i: number) => void;
  step: () => void;
  setPlaying: (p: boolean) => void;
  setSpeed: (s: number) => void;
  resetSim: () => void;
  setError: (e: string | null) => void;
  setNotice: (n: string | null) => void;
}

export const useStore = create<State>((set, get) => ({
  resources: defaultLab,
  selectedId: 'nic-a',
  mode: 'Build',
  projectName: 'Basic VNet lab',
  projectId: null,
  meta: cloneMeta(defaultMeta),
  result: null,
  runFingerprint: null,
  cost: null,
  latestLab: null,
  playhead: -1,
  playing: false,
  speed: 1,
  error: null,
  notice: null,
  setMode: (mode) => set({ mode }),
  setProjectName: (projectName) => set({ projectName }),
  setProjectId: (projectId) => set({ projectId }),
  select: (selectedId) => set({ selectedId }),
  update: (id, patch) =>
    set({ resources: get().resources.map((r) => (r.id === id ? { ...r, ...patch } : r)) }),
  move: (id, x, y) => get().update(id, { x, y }),
  add: (kind) => {
    const resources = get().resources;
    const id = nextId(kind, resources);
    const count = resources.filter((r) => r.kind === kind).length;
    let parent: string | undefined;
    let extra: Partial<LabResource> = {};
    if (kind === 'vnet') {
      extra = { addressSpace: `10.${count}.0.0/16`, x: 40, y: 40 + count * 340 };
    } else if (kind === 'subnet') {
      parent = resources.find((r) => r.kind === 'vnet')?.id;
      extra = { prefix: `10.0.${count + 1}.0/24`, x: 30 + (count % 2) * 300, y: 60 };
    } else if (kind === 'vm') {
      parent = resources.find((r) => r.kind === 'subnet')?.id;
      extra = { privateIp: `10.0.1.${count + 4}`, x: 40, y: 60 + (count % 3) * 60 };
    } else {
      // NSG: nest in, and associate to, the first subnet without one.
      const subnet =
        resources.find((r) => r.kind === 'subnet' && !r.nsgId) ??
        resources.find((r) => r.kind === 'subnet');
      parent = subnet?.id;
      extra = { rules: [], x: 150, y: 140 };
      if (subnet && !subnet.nsgId) get().update(subnet.id, { nsgId: id });
    }
    const base: LabResource = { id, kind, name: id, parentId: parent, x: 60, y: 60, ...extra };
    set({ resources: [...get().resources, base], selectedId: id });
  },
  remove: (id) => {
    // Remove the resource, its containment descendants, and dangling NSG refs.
    const doomed = new Set([id]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const r of get().resources) {
        if (r.parentId && doomed.has(r.parentId) && !doomed.has(r.id)) {
          doomed.add(r.id); grew = true;
        }
      }
    }
    set({
      resources: get().resources
        .filter((r) => !doomed.has(r.id))
        .map((r) => (r.nsgId && doomed.has(r.nsgId) ? { ...r, nsgId: undefined } : r)),
      selectedId: null,
    });
  },
  restore: (resources) => set({ resources }),
  replaceAll: (resources, name, meta) =>
    set({
      resources,
      ...(name ? { projectName: name } : {}),
      meta: meta ? cloneMeta(meta) : cloneMeta(defaultMeta),
      selectedId: resources.find((r) => r.kind === 'vm')?.id ?? resources[0]?.id ?? null,
      // A different design invalidates held run/estimate/lab evidence.
      result: null, runFingerprint: null, cost: null, latestLab: null,
      playhead: -1, playing: false, error: null, projectId: null,
    }),
  setSetup: (patch) => {
    const meta = cloneMeta(get().meta);
    meta.setup = repairSetup(meta.hierarchy, { ...meta.setup, ...patch });
    set({ meta });
  },
  setRegion: (which, id) => {
    const meta = cloneMeta(get().meta);
    meta[which] = id;
    set({ meta });
  },
  renameHierarchy: (list, id, name) => {
    const meta = cloneMeta(get().meta);
    const row = meta.hierarchy[list].find((r) => r.id === id);
    if (row) row.name = name.slice(0, 90);
    set({ meta });
  },
  addHierarchy: (list, name) => {
    const clean = name.trim().slice(0, 90);
    if (!clean) return;
    const meta = cloneMeta(get().meta);
    const stamp = Date.now().toString(36);
    if (list === 'management_groups') {
      meta.hierarchy.management_groups.push({ id: `mg-${stamp}`, name: clean, parent_id: 'mg-root' });
    } else if (list === 'subscriptions') {
      meta.hierarchy.subscriptions.push({
        id: `sub-${stamp}`, name: clean,
        management_group_id: meta.setup.management_group_id,
      });
    } else {
      meta.hierarchy.resource_groups.push({
        id: `rg-${stamp}`, name: clean,
        subscription_id: meta.setup.subscription_id, region_id: meta.regionA,
      });
    }
    set({ meta });
  },
  setRgRegion: (rgId, regionId) => {
    const meta = cloneMeta(get().meta);
    const rg = meta.hierarchy.resource_groups.find((r) => r.id === rgId);
    if (rg) rg.region_id = regionId;
    set({ meta });
  },
  applyAlzTemplate: () => {
    const meta = cloneMeta(get().meta);
    meta.hierarchy = withAlzTemplate(meta.hierarchy, meta.regionA);
    meta.setup = repairSetup(meta.hierarchy, meta.setup);
    set({ meta, notice: 'ALZ template applied (idempotent)' });
  },
  addRule: (nsgId) => {
    const nsg = get().resources.find((r) => r.id === nsgId);
    if (!nsg) return;
    get().update(nsgId, { rules: [...(nsg.rules ?? []), defaultDenyRule(nsg.rules ?? [])] });
  },
  updateRule: (nsgId, index, patch) => {
    const nsg = get().resources.find((r) => r.id === nsgId);
    if (!nsg?.rules) return;
    get().update(nsgId, {
      rules: nsg.rules.map((rule, i) => (i === index ? { ...rule, ...patch } : rule)),
    });
  },
  removeRule: (nsgId, index) => {
    const nsg = get().resources.find((r) => r.id === nsgId);
    if (!nsg?.rules) return;
    get().update(nsgId, { rules: nsg.rules.filter((_, i) => i !== index) });
  },
  setResult: (result, fingerprint = null) =>
    set({ result, runFingerprint: result ? fingerprint : null, playhead: result ? 0 : -1, playing: !!result }),
  setCost: (cost) => set({ cost }),
  setLatestLab: (latestLab) => set({ latestLab }),
  setPlayhead: (playhead) => set({ playhead }),
  step: () => {
    const { result, playhead } = get();
    if (!result) return;
    set({ playhead: Math.min(playhead + 1, result.events.length - 1), playing: false });
  },
  setPlaying: (playing) => set({ playing }),
  setSpeed: (speed) => set({ speed }),
  resetSim: () => set({ result: null, runFingerprint: null, playhead: -1, playing: false }),
  setError: (error) => set({ error }),
  setNotice: (notice) => set({ notice }),
}));

/** Fingerprint a cost estimate is computed from (topology + Region A). */
export function costFingerprint(resources: LabResource[], regionA: string): string {
  return `${topologyFingerprint(resources)}|${regionA}`;
}

/** True when a held cost estimate no longer matches design/Region A. */
export function selectCostStale(
  s: Pick<State, 'resources' | 'meta' | 'cost'>,
): boolean {
  return !!s.cost && s.cost.fingerprint !== costFingerprint(s.resources, s.meta.regionA);
}

/** True when a result exists but the topology changed since it was computed. */
export function selectStale(s: Pick<State, 'resources' | 'result' | 'runFingerprint'>): boolean {
  return !!s.result && isResultStale(s.resources, s.runFingerprint);
}
