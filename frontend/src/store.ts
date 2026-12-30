import { create } from 'zustand';
import type { DataDiskAttachment, LabResource, NsgRule, ResourceKind, RouteEntry, SimResult } from './types';
import {
  defaultDenyRule, defaultLab, isResultStale, nextId, topologyFingerprint,
} from './topology';
import {
  cloneMeta, defaultMeta, repairSetup, withAlzTemplate,
  type CostEstimate, type Hierarchy, type ProjectMeta, type Setup,
} from './parity';
import type { LatestLabResult } from './markdownExport';
import type { AssignmentKind } from './governance';
import { planGroupMove, sameSelection, type NodeMove } from './groupMove';

/** Cost estimate held for display + Markdown export. `fingerprint` is the
 *  topology+Region A it was computed from, so exports can mark it STALE. */
export interface HeldCost {
  estimate: CostEstimate;
  unpriced: number;
  fingerprint: string;
}

export type Mode = 'Learn' | 'Build' | 'Test';

export interface DocSnapshot {
  resources: LabResource[];
  meta: ProjectMeta;
  projectName: string;
}
const HISTORY_CAP = 50;
let lastHistoryKey = '';
let moveSeq = 0;
let lastHistoryAt = 0;
function cloneResources(rs: LabResource[]): LabResource[] {
  return rs.map((r) => ({
    ...r, rules: r.rules?.map((x) => ({ ...x })),
    routes: r.routes?.map((x) => ({ ...x })),
    dataDisks: r.dataDisks?.map((x) => ({ ...x })),
    addressPrefixes: r.addressPrefixes ? [...r.addressPrefixes] : undefined,
    peeringLocal: r.peeringLocal ? { ...r.peeringLocal } : undefined,
    peeringRemote: r.peeringRemote ? { ...r.peeringRemote } : undefined,
  }));
}

interface State {
  resources: LabResource[];
  selectedId: string | null;
  selectedIds: string[];
  past: DocSnapshot[];
  future: DocSnapshot[];
  mode: Mode;
  projectName: string;
  /** Saved project currently open; Save updates it instead of duplicating. */
  projectId: number | null;
  /** updated_at last seen for the open project (save-conflict token). */
  projectUpdatedAt: number | null;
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
  setProjectUpdatedAt: (t: number | null) => void;
  select: (id: string | null, additive?: boolean) => void;
  selectMany: (ids: string[]) => void;
  removeMany: (ids: string[]) => void;
  undo: () => void;
  redo: () => void;
  update: (id: string, patch: Partial<LabResource>) => void;
  move: (id: string, x: number, y: number) => void;
  /** Commit a (group) drag: every moved node lands in one undo step. */
  moveMany: (moves: NodeMove[]) => void;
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
  addAssignment: (kind: AssignmentKind, scopeId: string,
    label: string, principal?: string) => void;
  removeAssignment: (kind: AssignmentKind, id: string) => void;
  addRule: (nsgId: string) => void;
  updateRule: (nsgId: string, index: number, patch: Partial<NsgRule>) => void;
  removeRule: (nsgId: string, index: number) => void;
  addRoute: (routeTableId: string) => void;
  /** Attach a managed disk to a VM (detaches it from any other VM first;
   *  LUN = lowest free on that VM, host caching None). One undo step. */
  attachDataDisk: (vmId: string, diskId: string) => void;
  detachDataDisk: (vmId: string, diskId: string) => void;
  updateDataDisk: (vmId: string, diskId: string,
    patch: Partial<DataDiskAttachment>) => void;
  updateRoute: (routeTableId: string, index: number, patch: Partial<RouteEntry>) => void;
  removeRoute: (routeTableId: string, index: number) => void;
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

export const useStore = create<State>((set, get) => {
  const snapshot = (): DocSnapshot => ({
    resources: cloneResources(get().resources),
    meta: cloneMeta(get().meta),
    projectName: get().projectName,
  });
  /** Record pre-mutation state. Same-key edits within 1s (typing) coalesce
   *  into one undo step. Any new edit clears the redo stack. */
  const pushHistory = (key: string) => {
    const now = Date.now();
    if (key === lastHistoryKey && now - lastHistoryAt < 1000) { lastHistoryAt = now; return; }
    lastHistoryKey = key; lastHistoryAt = now;
    set({ past: [...get().past.slice(-(HISTORY_CAP - 1)), snapshot()], future: [] });
  };
  const applySnapshot = (snap: DocSnapshot) => {
    const ids = get().selectedIds.filter((id) => snap.resources.some((r) => r.id === id));
    set({
      resources: cloneResources(snap.resources), meta: cloneMeta(snap.meta),
      projectName: snap.projectName,
      selectedIds: ids, selectedId: ids[ids.length - 1] ?? null,
    });
  };
  return {
  resources: defaultLab,
  selectedId: 'nic-a',
  selectedIds: ['nic-a'],
  past: [],
  future: [],
  mode: 'Build',
  projectName: 'Basic VNet lab',
  projectId: null,
  projectUpdatedAt: null,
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
  setProjectId: (projectId) => set(projectId == null ? { projectId, projectUpdatedAt: null } : { projectId }),
  setProjectUpdatedAt: (projectUpdatedAt) => set({ projectUpdatedAt }),
  select: (id, additive = false) => {
    if (!additive) {
      // No-op when unchanged: pane clicks and the React Flow selection
      // sync must not churn state (render loop guard).
      if (sameSelection(get().selectedIds, id ? [id] : [])) return;
      set({ selectedId: id, selectedIds: id ? [id] : [] });
      return;
    }
    if (!id) return;
    const cur = get().selectedIds;
    const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id];
    set({ selectedIds: next, selectedId: next[next.length - 1] ?? null });
  },
  selectMany: (ids) => {
    const valid = ids.filter((id) => get().resources.some((r) => r.id === id));
    // React Flow reports selection in node order; an unchanged set is a
    // no-op so the sync cannot loop (nodes effect -> listener -> store).
    if (sameSelection(get().selectedIds, valid)) return;
    set({ selectedIds: valid, selectedId: valid[valid.length - 1] ?? null });
  },
  undo: () => {
    const { past } = get();
    if (!past.length) return;
    const prev = past[past.length - 1];
    lastHistoryKey = '';
    set({ past: past.slice(0, -1), future: [snapshot(), ...get().future].slice(0, HISTORY_CAP) });
    applySnapshot(prev);
  },
  redo: () => {
    const { future } = get();
    if (!future.length) return;
    const next = future[0];
    lastHistoryKey = '';
    set({ future: future.slice(1), past: [...get().past, snapshot()].slice(-HISTORY_CAP) });
    applySnapshot(next);
  },
  update: (id, patch) => {
    pushHistory(`update:${id}:${Object.keys(patch).sort().join(',')}`);
    set({ resources: get().resources.map((r) => (r.id === id ? { ...r, ...patch } : r)) });
  },
  move: (id, x, y) => get().moveMany([{ id, x, y }]),
  moveMany: (dragged) => {
    const moves = planGroupMove(get().resources, dragged);
    if (!moves.length) return;
    // Unique key: each drag is its own undo step, never coalesced with
    // the previous one; all nodes in the group share that one step.
    pushHistory(`move-many:${++moveSeq}`);
    const byId = new Map(moves.map((m) => [m.id, m]));
    set({
      resources: get().resources.map((r) => {
        const m = byId.get(r.id);
        return m ? { ...r, x: m.x, y: m.y } : r;
      }),
    });
  },
  add: (kind) => {
    pushHistory(`add:${kind}:${Date.now()}`);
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
    } else if (kind === 'managedDisk') {
      // Top-level resource (no containment); attach from its inspector
      // or the VM inspector. Defaults match the registry fields.
      extra = { diskType: 'Premium SSD', sizeGb: 128,
                x: 720, y: 60 + (count % 4) * 110 };
    } else if (kind === 'routeTable') {
      // Route table: nest in, and associate to, first subnet without one.
      const subnet =
        resources.find((r) => r.kind === 'subnet' && !r.routeTableId) ??
        resources.find((r) => r.kind === 'subnet');
      parent = subnet?.id;
      extra = { routes: [], x: 150, y: 140 };
      if (subnet && !subnet.routeTableId) set({ resources: get().resources.map((r) => r.id === subnet.id ? { ...r, routeTableId: id } : r) });
    } else if (kind === 'peering') {
      // Peering needs two different VNets; default first -> second.
      const vnets = resources.filter((r) => r.kind === 'vnet');
      extra = {
        localVnetId: vnets[0]?.id, remoteVnetId: vnets[1]?.id ?? vnets[0]?.id,
        x: 700, y: 40 + count * 120,
      };
    } else if (kind === 'vpnGateway') {
      // Lives in a VNet (its GatewaySubnet); validation warns plainly
      // until a subnet named exactly GatewaySubnet exists there.
      parent = resources.find((r) => r.kind === 'vnet')?.id;
      extra = { sku: 'VpnGw1AZ', x: 40, y: 250 };
    } else if (kind === 'localNetworkGateway') {
      // On-premises side: example documentation-range device IP +
      // private prefix + modelled test host, all editable.
      extra = {
        gatewayIp: '203.0.113.1',
        addressPrefixes: ['192.168.10.0/24'],
        testHostIp: '192.168.10.5',
        x: 720, y: 200 + count * 120,
      };
    } else if (kind === 'vpnConnection') {
      extra = {
        vpnGatewayId: resources.find((r) => r.kind === 'vpnGateway')?.id,
        localNetworkGatewayId:
          resources.find((r) => r.kind === 'localNetworkGateway')?.id,
        tunnelState: 'connected',
        x: 720, y: 340 + count * 120,
      };
    } else if (kind === 'nva') {
      parent = resources.find((r) => r.kind === 'subnet')?.id;
      extra = {
        privateIp: `10.0.1.${count + 10}`, forwardingEnabled: true,
        x: 150, y: 60 + (count % 3) * 60,
      };
    } else {
      // NSG: nest in, and associate to, the first subnet without one.
      const subnet =
        resources.find((r) => r.kind === 'subnet' && !r.nsgId) ??
        resources.find((r) => r.kind === 'subnet');
      parent = subnet?.id;
      extra = { rules: [], x: 150, y: 140 };
      if (subnet && !subnet.nsgId) set({ resources: get().resources.map((r) => r.id === subnet.id ? { ...r, nsgId: id } : r) });
    }
    const base: LabResource = { id, kind, name: id, parentId: parent, x: 60, y: 60,
      resourceGroupId: get().meta.setup.resource_group_id, ...extra };
    set({ resources: [...get().resources, base], selectedId: id, selectedIds: [id] });
  },
  remove: (id) => get().removeMany([id]),
  removeMany: (ids) => {
    if (!ids.length) return;
    pushHistory(`remove:${ids.join(',')}:${Date.now()}`);
    // Remove resources, containment descendants, and dangling NSG refs.
    const doomed = new Set(ids);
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
        // A peering/VPN connection whose endpoint is gone is dangling.
        .filter((r) => !(r.kind === 'peering'
          && ((r.localVnetId && doomed.has(r.localVnetId))
            || (r.remoteVnetId && doomed.has(r.remoteVnetId)))))
        .filter((r) => !(r.kind === 'vpnConnection'
          && ((r.vpnGatewayId && doomed.has(r.vpnGatewayId))
            || (r.localNetworkGatewayId
              && doomed.has(r.localNetworkGatewayId)))))
        .map((r) => ({
          ...r,
          ...(r.nsgId && doomed.has(r.nsgId) ? { nsgId: undefined } : {}),
          ...(r.routeTableId && doomed.has(r.routeTableId)
            ? { routeTableId: undefined } : {}),
          // Deleting a disk detaches it everywhere; deleting a VM
          // leaves its disks behind unattached (they are top-level).
          ...(r.dataDisks?.some((d) => doomed.has(d.diskId))
            ? { dataDisks: r.dataDisks.filter((d) => !doomed.has(d.diskId)) }
            : {}),
        })),
      selectedId: null, selectedIds: [],
    });
  },
  restore: (resources) => { pushHistory(`restore:${Date.now()}`); set({ resources }); },
  replaceAll: (resources, name, meta) =>
    set({
      resources,
      ...(name ? { projectName: name } : {}),
      meta: meta ? cloneMeta(meta) : cloneMeta(defaultMeta),
      selectedId: resources.find((r) => r.kind === 'vm')?.id ?? resources[0]?.id ?? null,
      selectedIds: [resources.find((r) => r.kind === 'vm')?.id ?? resources[0]?.id].filter(Boolean) as string[],
      past: [], future: [],
      // A different design invalidates held run/estimate/lab evidence.
      result: null, runFingerprint: null, cost: null, latestLab: null,
      playhead: -1, playing: false, error: null, projectId: null, projectUpdatedAt: null,
    }),
  setSetup: (patch) => {
    pushHistory('setup');
    const meta = cloneMeta(get().meta);
    meta.setup = repairSetup(meta.hierarchy, { ...meta.setup, ...patch });
    set({ meta });
  },
  setRegion: (which, id) => {
    pushHistory(`region:${which}`);
    const meta = cloneMeta(get().meta);
    meta[which] = id;
    set({ meta });
  },
  renameHierarchy: (list, id, name) => {
    pushHistory(`rename-hier:${list}:${id}`);
    const meta = cloneMeta(get().meta);
    const row = meta.hierarchy[list].find((r) => r.id === id);
    if (row) row.name = name.slice(0, 90);
    set({ meta });
  },
  addHierarchy: (list, name) => {
    const clean = name.trim().slice(0, 90);
    if (!clean) return;
    pushHistory(`add-hier:${Date.now()}`);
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
    pushHistory(`rg-region:${rgId}`);
    const meta = cloneMeta(get().meta);
    const rg = meta.hierarchy.resource_groups.find((r) => r.id === rgId);
    if (rg) rg.region_id = regionId;
    set({ meta });
  },
  applyAlzTemplate: () => {
    pushHistory(`alz:${Date.now()}`);
    const meta = cloneMeta(get().meta);
    meta.hierarchy = withAlzTemplate(meta.hierarchy, meta.regionA);
    meta.setup = repairSetup(meta.hierarchy, meta.setup);
    set({ meta, notice: 'ALZ template applied (idempotent)' });
  },
  addAssignment: (kind, scopeId, label, principal) => {
    const clean = label.trim().slice(0, 90);
    if (!clean || !scopeId) return;
    pushHistory(`assignment:${Date.now()}`);
    const meta = cloneMeta(get().meta);
    const stamp = Date.now().toString(36);
    if (kind === 'policy_assignments') {
      meta.governance.policy_assignments.push({
        id: `pol-${stamp}`, scope_id: scopeId, policy: clean });
    } else {
      meta.governance.rbac_assignments.push({
        id: `rbac-${stamp}`, scope_id: scopeId, role: clean,
        principal: (principal ?? '').trim().slice(0, 90) });
    }
    set({ meta });
  },
  removeAssignment: (kind, id) => {
    pushHistory(`assignment-del:${Date.now()}`);
    const meta = cloneMeta(get().meta);
    if (kind === 'policy_assignments') {
      meta.governance.policy_assignments =
        meta.governance.policy_assignments.filter((a) => a.id !== id);
    } else {
      meta.governance.rbac_assignments =
        meta.governance.rbac_assignments.filter((a) => a.id !== id);
    }
    set({ meta });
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
  addRoute: (routeTableId) => {
    const rt = get().resources.find((r) => r.id === routeTableId);
    if (!rt) return;
    const routes = rt.routes ?? [];
    get().update(routeTableId, {
      routes: [...routes, {
        name: `route-${routes.length + 1}`, prefix: '0.0.0.0/0',
        next_hop_type: 'None',
      }],
    });
  },
  updateRoute: (routeTableId, index, patch) => {
    const rt = get().resources.find((r) => r.id === routeTableId);
    if (!rt?.routes) return;
    get().update(routeTableId, {
      routes: rt.routes.map((route, i) => (i === index ? { ...route, ...patch } : route)),
    });
  },
  removeRoute: (routeTableId, index) => {
    const rt = get().resources.find((r) => r.id === routeTableId);
    if (!rt?.routes) return;
    get().update(routeTableId, { routes: rt.routes.filter((_, i) => i !== index) });
  },
  attachDataDisk: (vmId, diskId) => {
    const resources = get().resources;
    const vm = resources.find((r) => r.id === vmId && r.kind === 'vm');
    const disk = resources.find((r) => r.id === diskId && r.kind === 'managedDisk');
    if (!vm || !disk) return;
    if (vm.dataDisks?.some((d) => d.diskId === diskId)) return;
    pushHistory(`attach-disk:${diskId}:${Date.now()}`);
    const usedLuns = new Set((vm.dataDisks ?? []).map((d) => d.lun));
    let lun = 0;
    while (usedLuns.has(lun)) lun += 1;
    set({
      resources: resources.map((r) => {
        if (r.id === vmId) {
          return { ...r, dataDisks: [...(r.dataDisks ?? []),
            { diskId, lun, hostCaching: 'None' }] };
        }
        // One VM per disk: attaching here detaches it from any other VM.
        if (r.dataDisks?.some((d) => d.diskId === diskId)) {
          return { ...r,
            dataDisks: r.dataDisks.filter((d) => d.diskId !== diskId) };
        }
        return r;
      }),
    });
  },
  detachDataDisk: (vmId, diskId) => {
    const vm = get().resources.find((r) => r.id === vmId);
    if (!vm?.dataDisks?.some((d) => d.diskId === diskId)) return;
    pushHistory(`detach-disk:${diskId}:${Date.now()}`);
    set({
      resources: get().resources.map((r) => (r.id === vmId
        ? { ...r, dataDisks: (r.dataDisks ?? []).filter((d) => d.diskId !== diskId) }
        : r)),
    });
  },
  updateDataDisk: (vmId, diskId, patch) => {
    const vm = get().resources.find((r) => r.id === vmId);
    if (!vm?.dataDisks) return;
    get().update(vmId, {
      dataDisks: vm.dataDisks.map((d) =>
        (d.diskId === diskId ? { ...d, ...patch } : d)),
    });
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
  };
});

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
