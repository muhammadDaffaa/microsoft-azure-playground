import { create } from 'zustand';
import type { LabResource, NsgRule, ResourceKind, SimResult } from './types';
import { defaultDenyRule, defaultLab, isResultStale, nextId } from './topology';

export type Mode = 'Build' | 'Configure' | 'Simulate' | 'Troubleshoot' | 'Labs';

interface State {
  resources: LabResource[];
  selectedId: string | null;
  mode: Mode;
  projectName: string;
  /** Saved project currently open; Save updates it instead of duplicating. */
  projectId: number | null;
  result: SimResult | null;
  /** Fingerprint of the topology the current result was computed from. */
  runFingerprint: string | null;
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
  replaceAll: (resources: LabResource[], name?: string) => void;
  addRule: (nsgId: string) => void;
  updateRule: (nsgId: string, index: number, patch: Partial<NsgRule>) => void;
  removeRule: (nsgId: string, index: number) => void;
  setResult: (r: SimResult | null, fingerprint?: string | null) => void;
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
  result: null,
  runFingerprint: null,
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
  replaceAll: (resources, name) =>
    set({
      resources,
      ...(name ? { projectName: name } : {}),
      selectedId: resources.find((r) => r.kind === 'vm')?.id ?? resources[0]?.id ?? null,
      result: null, runFingerprint: null, playhead: -1, playing: false, error: null, projectId: null,
    }),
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

/** True when a result exists but the topology changed since it was computed. */
export function selectStale(s: Pick<State, 'resources' | 'result' | 'runFingerprint'>): boolean {
  return !!s.result && isResultStale(s.resources, s.runFingerprint);
}
