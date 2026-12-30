import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ReactFlow, ReactFlowProvider, Background, Controls, Handle, Position, SelectionMode,
  useNodesState,
  type Node, type Edge, type Connection, type ReactFlowInstance,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { selectCostStale, selectStale, useStore, type Mode } from './store';
import { ICON_ATTRIBUTION, catalogIconUrl, kindIcon } from './icons';
import {
  copySharedProject, createShare, deleteProject, duplicateProject,
  fetchAccount, fetchCatalog, getProject, getSharedProject,
  importAzureSnapshot, listProjects, listShares, loginAccount, logoutAccount,
  listRevisions, registerAccount, restoreRevision, revokeShare, runDiagnostic, saveProject,
  SaveConflictError, updateProject,
  fetchValidationFindings,
  type AccountState, type DiagnosticKind, type ProjectRevision, type ProjectShare,
  type ProjectSummary,
} from './api';
import { defaultLab, parseProjectDocument, peeringFlags, toProjectDocument, topologyFingerprint } from './topology';
import type { CatalogService, LabResource, NsgRule, PeeringFlags, ResourceKind, SimEvent } from './types';
import { buildEdges } from './edges';
import { catalogCopy, configField, kindAnalogy, paletteItems } from './registry';
import { clearDraft, readDraft, writeDraft, type Draft } from './draft';
import {
  collectCanvasIssues, mergeIssues, type ServerFinding,
} from './validation';
import {
  hasOpenModalDialog, isDeleteKey, isEditableTarget, isInDialogTarget,
  planKeyboardDelete,
} from './keyboardDelete';
import { restoreConfirmText, revisionSummary } from './revisions';
import {
  NSG_AUGMENTED_HINT, NSG_SERVICE_TAG_SUGGESTIONS, nsgRuleErrors,
} from './nsgRule';
import { PacketFlowPanel } from './PacketFlowPanel';
import {
  breadcrumbChain, effectiveAssignments, resourceRgId, rgCounts,
  setupForRg,
} from './governance';
import type { Hierarchy, Setup } from './parity';
import { stepLabel } from './packetFlow';

// Lazy surfaces (M2 bundle code-split): labs (Learn mode only, incl. MVP
// labs + run history) and the setup/regions/cost panel load as separate
// chunks; export generators load on click via dynamic import below.
const LabsPanel = lazy(() =>
  import('./LabsPanel').then((m) => ({ default: m.LabsPanel })));
const ParityPanel = lazy(() =>
  import('./ParityPanel').then((m) => ({ default: m.ParityPanel })));

const MODES: Mode[] = ['Learn', 'Build', 'Test'];
// Palette label + analogy come from the generated registry module
// (backend app/registry.py is the single source; see registry.ts).
const MVP = paletteItems();
const RANK: Record<ResourceKind, number> = {
  vnet: 0, subnet: 1, vm: 2, managedDisk: 2, nsg: 2, routeTable: 2,
  peering: 2, vpnGateway: 2, localNetworkGateway: 2, vpnConnection: 2,
  nva: 2,
};

interface NodeData extends Record<string, unknown> {
  label: string; sub: string; kind: ResourceKind; active: boolean;
  productName: string; iconUrl: string | null;
  /** RG name chip, only when outside the active scope. */
  rgChip: string | null;
  /** Outside active RG: dimmed, never hidden, still testable. */
  dimmed: boolean;
}

/** Official Azure service icon (unmodified V25 SVG) with the product name
 *  rendered beside it by the caller; generic glyph when the pack has no
 *  icon for the service/kind. Decorative: the name text carries meaning. */
const KIND_GLYPH: Record<string, string> = {
  subnet: '▦', nsg: '⛨', routeTable: '➤', peering: '⇄',
  localNetworkGateway: '⌂', vpnConnection: '⛓', nva: '⛉',
};
function ServiceIcon({ url, kind }: { url: string | null; kind?: string }) {
  return url
    ? <img className="service-icon" src={url} alt="" aria-hidden="true" width={22} height={22} />
    : <span className="service-icon glyph" aria-hidden="true">{(kind && KIND_GLYPH[kind]) || '◆'}</span>;
}

function ResourceNode({ data }: { data: NodeData }) {
  return (
    <div className={`rf-node kind-${data.kind} ${data.active ? 'active' : ''}${data.dimmed ? ' dimmed' : ''}`}>
      {data.kind === 'vm' && <Handle type="target" id="traffic-in" position={Position.Left} />}
      {data.kind === 'managedDisk' && <Handle type="target" id="data-disk-in" position={Position.Left} />}
      {(data.kind === 'nsg' || data.kind === 'routeTable') && <Handle type="target" id="associated-subnet" position={Position.Top} />}
      {data.kind === 'peering' && <Handle type="target" id="peering-in" position={Position.Left} />}
      {(data.kind === 'vpnConnection' || data.kind === 'localNetworkGateway') && <Handle type="target" id="vpn-in" position={Position.Left} />}
      {data.kind === 'nva' && <Handle type="target" id="traffic-in" position={Position.Left} />}
      <span className="node-head">
        <ServiceIcon url={data.iconUrl} kind={data.kind} />
        <strong>{data.label}</strong>
      </span>
      <span className="product-name">{data.productName}</span>
      <span>{data.sub}</span>
      {data.rgChip && <span className="rg-chip" title="Resource group">{data.rgChip}</span>}
      {data.kind === 'vm' && <Handle type="source" id="traffic-out" position={Position.Right} />}
      {data.kind === 'vm' && <Handle type="source" id="data-disk-out" position={Position.Bottom} />}
      {data.kind === 'peering' && <Handle type="source" id="peering-out" position={Position.Right} />}
      {(data.kind === 'vpnConnection' || data.kind === 'vpnGateway') && <Handle type="source" id="vpn-out" position={Position.Right} />}
      {data.kind === 'nva' && <Handle type="source" id="traffic-out" position={Position.Right} />}
    </div>
  );
}
function GroupNode({ data }: { data: NodeData }) {
  return (
    <div className={`group-label ${data.active ? 'active' : ''}${data.dimmed ? ' dimmed' : ''}`}>
      <ServiceIcon url={data.iconUrl} kind={data.kind} />
      {data.label} · {data.productName} · {data.sub}
      {data.rgChip && <span className="rg-chip" title="Resource group">{data.rgChip}</span>}
      {data.kind === 'subnet' && (
        <>
          <Handle type="source" id="associate-nsg" position={Position.Bottom} />
          <Handle type="source" id="associate-route-table" position={Position.Bottom} />
        </>
      )}
      {data.kind === 'vnet' && (
        <>
          <Handle type="source" id="peering-out" position={Position.Right} />
          <Handle type="target" id="peering-in" position={Position.Left} />
        </>
      )}
    </div>
  );
}
const nodeTypes = { resource: ResourceNode, group: GroupNode };

/** Store resources -> React Flow nodes (containment via parentId/extent,
 *  selection mirrored from the store). Used for the initial nodes too,
 *  so React Flow's first selection report already matches the store. */
function buildFlowNodes(
  resources: LabResource[], selectedIds: string[], activeIds: Set<unknown>,
  scope?: { hierarchy: Hierarchy; setup: Setup },
): Node<NodeData>[] {
  return [...resources]
    .sort((a, b) => RANK[a.kind] - RANK[b.kind])
    .map((r) => ({
      id: r.id,
      type: r.kind === 'vnet' || r.kind === 'subnet' ? 'group' : 'resource',
      position: { x: r.x, y: r.y },
      ...(r.parentId ? { parentId: r.parentId, extent: 'parent' as const } : {}),
      style:
        r.kind === 'vnet' ? { width: 640, height: 330 }
        : r.kind === 'subnet' ? { width: 270, height: 230 }
        : undefined,
      data: {
        label: r.name,
        sub:
          r.kind === 'nsg'
            ? `${r.rules?.length ?? 0} rules + defaults`
            : r.kind === 'routeTable'
              ? `${r.routes?.length ?? 0} user-defined route(s)`
              : r.kind === 'managedDisk'
                ? `${r.diskType ?? 'Managed Disk'} · ${r.sizeGb ?? '?'} GB${resources.some((x) => x.dataDisks?.some((d) => d.diskId === r.id)) ? '' : ' · unattached'}`
              : r.kind === 'peering'
                ? `${resources.find((x) => x.id === r.localVnetId)?.name ?? '?'} ⇄ ${resources.find((x) => x.id === r.remoteVnetId)?.name ?? '?'}`
                : r.kind === 'vpnGateway'
                  ? `${r.sku ?? 'SKU MISSING'}${resources.some((x) => x.kind === 'subnet' && x.parentId === r.parentId && x.name === 'GatewaySubnet') ? '' : ' · ⚠ no GatewaySubnet'}`
                  : r.kind === 'localNetworkGateway'
                    ? `${(r.addressPrefixes ?? []).join(', ') || 'no on-premises prefixes'}`
                    : r.kind === 'vpnConnection'
                      ? `tunnel ${r.tunnelState ?? 'connected'}${r.bgp ? ' · BGP' : ''}`
                      : r.kind === 'nva'
                        ? `${r.privateIp ?? ''} · forwarding ${r.forwardingEnabled === false ? 'OFF' : 'on'}`
                : r.kind === 'subnet' && (r.nsgId || r.routeTableId)
                  ? `${r.prefix ?? ''}${r.nsgId ? ` · ⛨ ${resources.find((x) => x.id === r.nsgId)?.name ?? 'NSG'}` : ''}${r.routeTableId ? ` · ➤ ${resources.find((x) => x.id === r.routeTableId)?.name ?? 'Route table'}` : ''}`
                  : r.kind === 'vm'
                    ? `${r.privateIp ?? ''}${r.dataDisks?.length ? ` · ${r.dataDisks.length} data disk(s)` : ''}`
                    : r.addressSpace ?? r.prefix ?? r.privateIp ?? '',
        kind: r.kind,
        productName: kindIcon(r.kind).productName,
        iconUrl: kindIcon(r.kind).url,
        active: activeIds.has(r.id),
        ...(() => {
          if (!scope) return { rgChip: null, dimmed: false };
          const rgId = resourceRgId(r, scope.hierarchy, scope.setup);
          const dimmed = rgId !== scope.setup.resource_group_id;
          return {
            dimmed,
            rgChip: dimmed
              ? scope.hierarchy.resource_groups
                  .find((g) => g.id === rgId)?.name ?? rgId
              : null,
          };
        })(),
      },
      selected: selectedIds.includes(r.id),
    }));
}

function EvaluatedView({ event }: { event: SimEvent }) {
  const ev = event.evaluated;
  if (!ev) return null;
  const trace = Array.isArray(ev.trace) ? (ev.trace as Record<string, unknown>[]) : null;
  const route = (ev.route ?? null) as Record<string, unknown> | null;
  return (
    <div className="evaluated">
      {trace && (
        <ul className="trace">
          {trace.map((t, i) => {
            const rule = (t.rule ?? null) as Record<string, unknown> | null;
            return (
              <li key={i}>
                <strong>{String(t.scope)}</strong> NSG: {String(t.decision)}
                {rule ? <> by rule <strong>{String(rule.name)}</strong> (priority {String(rule.priority)})</> : ' (no NSG)'}
                <div className="muted">{String(t.explanation ?? '')}</div>
              </li>
            );
          })}
        </ul>
      )}
      {route && (
        <p className="route">
          Route: <strong>{String(route.prefix ?? '')}</strong> → next hop{' '}
          <strong>{String(route.next_hop_type ?? '')}</strong>
          {route.next_hop_ip ? <> ({String(route.next_hop_ip)})</> : null}
          {route.source ? <> · source {String(route.source)}</> : null}
        </p>
      )}
      <details>
        <summary>Raw evaluated data</summary>
        <pre>{JSON.stringify(ev, null, 1).slice(0, 2000)}</pre>
      </details>
    </div>
  );
}

function Workspace() {
  const s = useStore();
  const stale = useStore(selectStale);
  const [catalog, setCatalog] = useState<CatalogService[]>([]);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [accountError, setAccountError] = useState<string | null>(null);
  const [draftOffer, setDraftOffer] = useState<Draft | null>(null);
  const [saveConflict, setSaveConflict] = useState<SaveConflictError | null>(null);
  const draftResolved = useRef(false);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('All');
  const [showDiagramOnly, setShowDiagramOnly] = useState(false);
  const [src, setSrc] = useState('nic-a');
  const [dst, setDst] = useState('nic-b');
  const [diag, setDiag] = useState<DiagnosticKind>('ping');
  const [running, setRunning] = useState(false);
  const [leftOpen, setLeftOpen] = useState(() => window.innerWidth > 760);
  const [rightOpen, setRightOpen] = useState(() => window.innerWidth > 760);
  // Comfy relayout: right rail is a fixed slot with Properties/Trace tabs;
  // Health jumps to the validation summary kept under Properties so issues
  // stay visible while editing (existing journey/e2e contract).
  const [rightTab, setRightTab] = useState<'properties' | 'trace'>('properties');
  const [projectsOpen, setProjectsOpen] = useState(false);
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [account, setAccount] = useState<AccountState | null>(null);
  const [accountOpen, setAccountOpen] = useState(false);
  const [handle, setHandle] = useState('');
  const [passphrase, setPassphrase] = useState('');
  const [sharedToken, setSharedToken] = useState<string | null>(null);
  const [sharesOpen, setSharesOpen] = useState(false);
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [revisions, setRevisions] = useState<ProjectRevision[] | null>(null);
  // History belongs to the open project only: switching projects reloads it.
  useEffect(() => {
    if (revisionsOpen) { setRevisions(null); void refreshRevisions(s.projectId); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.projectId]);
  const [shares, setShares] = useState<ProjectShare[] | null>(null);
  const [welcome, setWelcome] = useState(() => {
    try { return !localStorage.getItem('pg-welcomed'); } catch { return false; }
  });
  function dismissWelcome() {
    setWelcome(false);
    try { localStorage.setItem('pg-welcomed', '1'); } catch { /* private mode */ }
  }
  const [savedKey, setSavedKey] = useState<string | null>(null);
  const pendingBaseline = useRef(false);
  const docKey = `${topologyFingerprint(s.resources)}|${s.projectName}|${JSON.stringify(s.meta)}|${s.resources.map((r) => `${r.id}:${r.resourceGroupId ?? ''}`).join(',')}`;
  const isSaved = savedKey !== null && savedKey === docKey;
  useEffect(() => {
    if (pendingBaseline.current) { pendingBaseline.current = false; setSavedKey(docKey); }
  }, [docKey]);
  // M1 P0-1 draft autosave: offer restore once on load (never silent),
  // then autosave unsaved edits locally; clear on save / back-to-initial.
  const initialDocKey = useRef(docKey);
  const isDirty = !isSaved && docKey !== initialDocKey.current;
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('share')) {
      draftResolved.current = true; return;
    }
    const draft = readDraft();
    if (draft) setDraftOffer(draft); else draftResolved.current = true;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (!draftResolved.current) return;
    if (isSaved || docKey === initialDocKey.current) { clearDraft(); return; }
    const t = setTimeout(() => writeDraft({
      savedAt: Date.now(), projectId: s.projectId, name: s.projectName,
      resources: s.resources, meta: s.meta,
    }), 500);
    return () => clearTimeout(t);
  }, [docKey, isSaved]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!isDirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [isDirty]);
  function resolveDraft(restore: boolean) {
    const draft = draftOffer;
    setDraftOffer(null);
    draftResolved.current = true;
    if (!draft) return;
    if (restore) {
      s.replaceAll(draft.resources, draft.name, draft.meta);
      s.setProjectId(draft.projectId);
      setSavedKey(null);
      s.setNotice(`Restored unsaved draft “${draft.name}” from ${new Date(draft.savedAt).toLocaleString()}`);
    } else {
      clearDraft();
    }
  }
  const flowRef = useRef<ReactFlowInstance<Node<NodeData>, Edge> | null>(null);
  // M2 validation summary: canvas-only issues are computed locally, the
  // rest come from simcore (debounced). Read-only; never repairs silently.
  const [serverFindings, setServerFindings] = useState<ServerFinding[] | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [validationRetry, setValidationRetry] = useState(0);
  const validationSeq = useRef(0);
  const validationKey = topologyFingerprint(s.resources);
  useEffect(() => {
    const seq = ++validationSeq.current;
    const timer = setTimeout(() => {
      fetchValidationFindings(s.resources)
        .then((findings) => {
          if (validationSeq.current !== seq) return;
          setServerFindings(findings); setValidationError(null);
        })
        .catch((e) => {
          if (validationSeq.current !== seq) return;
          setValidationError(e instanceof Error ? e.message : String(e));
        });
    }, 400);
    return () => clearTimeout(timer);
    // validationKey fingerprints the semantic topology; layout moves skip.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [validationKey, validationRetry]);
  const issues = useMemo(
    () => mergeIssues(
      collectCanvasIssues(s.resources, s.meta.hierarchy), serverFindings ?? [], s.resources),
    [s.resources, serverFindings, s.meta.hierarchy],
  );
  function focusIssue(resourceId: string | null) {
    if (!resourceId || !s.resources.some((r) => r.id === resourceId)) return;
    s.select(resourceId);
    setRightOpen(true); setRightTab('properties');
    flowRef.current?.fitView({
      nodes: [{ id: resourceId }], padding: 0.4, duration: 300, maxZoom: 1.2,
    });
  }
  useEffect(() => {
    if (!welcome) flowRef.current?.fitView({ padding: 0.12 });
  }, [welcome, s.mode]);
  const fileRef = useRef<HTMLInputElement>(null);
  const connectedRef = useRef<HTMLInputElement>(null);

  function loadCatalog() {
    fetchCatalog()
      .then((c) => { setCatalog(c); setCatalogError(null); })
      .catch((e) => setCatalogError(e instanceof Error ? e.message : String(e)));
  }
  function loadAccount() {
    fetchAccount()
      .then((a) => { setAccount(a); setAccountError(null); })
      .catch((e) => setAccountError(e instanceof Error ? e.message : String(e)));
  }
  useEffect(loadCatalog, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(loadAccount, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get('share');
    if (!token) return;
    getSharedProject(token)
      .then(({ project }) => {
        const { name, resources, meta } = parseProjectDocument(JSON.stringify(project));
        s.replaceAll(resources, name, meta);
        setSharedToken(token);
        s.setNotice(`Viewing shared project “${name}” (read-only link)`);
      })
      .catch((e) => s.setError(`Shared link failed — ${e instanceof Error ? e.message : String(e)}`));
    // Load once on mount; store actions are stable enough for this shell.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Playback: advance playhead at chosen speed; events are server-computed.
  useEffect(() => {
    if (!s.playing || !s.result) return;
    if (s.playhead >= s.result.events.length - 1) { s.setPlaying(false); return; }
    const t = setTimeout(() => s.setPlayhead(s.playhead + 1), 1000 / s.speed);
    return () => clearTimeout(t);
  }, [s.playing, s.playhead, s.result, s.speed]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Delete/Backspace deletes the canvas selection (M2): single leaf
      // immediately, multi/descendants after the usual confirm; always
      // one undo step. Never while typing or in/behind a dialog.
      if (isDeleteKey(e)) {
        if (isEditableTarget(e.target) || isInDialogTarget(e.target)
          || hasOpenModalDialog(document)) return;
        const st = useStore.getState();
        const plan = planKeyboardDelete(st.resources, st.selectedIds);
        if (!plan) return;
        e.preventDefault();
        if (plan.needsConfirm && !window.confirm(plan.confirmMessage)) return;
        st.removeMany(plan.ids);
        st.setNotice(plan.ids.length === 1
          ? `Deleted ${plan.names[0]} — Undo (Ctrl+Z) restores it`
          : `Deleted ${plan.ids.length} resources — Undo (Ctrl+Z) restores them`);
        return;
      }
      if (!(e.ctrlKey || e.metaKey)) return;
      if (isEditableTarget(e.target)) return;
      const key = e.key.toLowerCase();
      if (key === 'z' && !e.shiftKey) { e.preventDefault(); s.undo(); }
      else if ((key === 'z' && e.shiftKey) || key === 'y') { e.preventDefault(); s.redo(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const vms = s.resources.filter((r) => r.kind === 'vm');
  // Test endpoints: VMs, NVAs, and each LNG's modelled on-premises
  // test host (by IP, so the hybrid tunnel path is runnable).
  const endpoints = [
    ...s.resources.filter((r) => r.kind === 'vm' || r.kind === 'nva')
      .map((r) => ({ id: r.id, label: r.name })),
    ...s.resources.filter((r) => r.kind === 'localNetworkGateway'
      && r.testHostIp)
      .map((r) => ({ id: r.testHostIp as string,
                     label: `${r.name} host ${r.testHostIp} (on-premises)` })),
  ];
  const endpointLabel = (id: string) =>
    endpoints.find((e) => e.id === id)?.label ?? id;
  useEffect(() => {
    if (endpoints.length && !endpoints.some((v) => v.id === src)) {
      setSrc(endpoints[0].id);
    }
    if (endpoints.length > 1 && !endpoints.some((v) => v.id === dst)) {
      setDst(endpoints[1].id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.resources, src, dst]);

  const current = s.result && s.playhead >= 0 ? s.result.events[s.playhead] : null;
  const activeIds = new Set([current?.from_resource, current?.to_resource].filter(Boolean));

  const [initialNodes] = useState(() =>
    buildFlowNodes(s.resources, s.selectedIds, new Set(),
      { hierarchy: s.meta.hierarchy, setup: s.meta.setup }));
  const [nodes, setNodes, onNodesChange] =
    useNodesState<Node<NodeData>>(initialNodes);
  // Group move + box selection (M2): React Flow owns transient selection
  // (shift-click, Shift-drag box); the store mirrors it for the
  // inspector/delete. The sync handler MUST keep a stable identity and
  // the store ignores unchanged sets — an inline handler re-fires the
  // selection listener on every render and loops to a blank page.
  const lastDragStopAtRef = useRef(0);
  const onSelectionChange = useCallback(
    ({ nodes: selected }: { nodes: Node<NodeData>[] }) => {
      useStore.getState().selectMany(selected.map((n) => n.id));
    },
    [],
  );
  useEffect(() => {
    setNodes(buildFlowNodes(s.resources, s.selectedIds, activeIds,
      { hierarchy: s.meta.hierarchy, setup: s.meta.setup }));
    // activeIds derives from playhead/result; listed explicitly below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.resources, s.selectedIds, s.playhead, s.result, s.meta]);

  const edges: Edge[] = useMemo(
    () => buildEdges(s.resources,
      s.result && s.resources.some((v) => v.id === src)
        && s.resources.some((v) => v.id === dst)
        ? { src, dst, outcome: s.result.outcome, label: s.result.outcome === 'delivered' ? (current ? stepLabel(current) : 'test path') : `⛔ ${s.result.outcome}` } : null),
    [s.resources, src, dst, current, s.result],
  );

  const selected = s.resources.find((r) => r.id === s.selectedId) ?? null;
  const categories = useMemo(
    () => ['All', ...Array.from(new Set(catalog.map((c) => c.category))).sort()],
    [catalog],
  );
  const diagramOnlyCount = catalog.filter((c) => c.depth !== 'playable').length;
  const visibleCatalog = catalog.filter(
    (c) =>
      (showDiagramOnly || c.depth === 'playable') &&
      (category === 'All' || c.category === category) &&
      (c.name + c.category).toLowerCase().includes(query.toLowerCase()),
  );

  function validConnection(c: Connection | Edge): boolean {
    const a = s.resources.find((r) => r.id === c.source);
    const b = s.resources.find((r) => r.id === c.target);
    if (!a || !b || a.id === b.id) return false;
    return (a.kind === 'subnet' && (b.kind === 'nsg' || b.kind === 'routeTable'))
      || (a.kind === 'vm' && b.kind === 'managedDisk')
      || ((a.kind === 'vm' || a.kind === 'nva')
        && (b.kind === 'vm' || b.kind === 'nva'));
  }
  function onConnect(c: Connection) {
    const a = s.resources.find((r) => r.id === c.source);
    const b = s.resources.find((r) => r.id === c.target);
    if (!a || !b) return;
    if (a.kind === 'subnet' && b.kind === 'nsg') {
      s.update(a.id, { nsgId: b.id });
      s.update(b.id, { parentId: a.id });
      s.setNotice(`${b.name} associated to subnet ${a.name}`);
    } else if (a.kind === 'subnet' && b.kind === 'routeTable') {
      s.update(a.id, { routeTableId: b.id });
      s.update(b.id, { parentId: a.id });
      s.setNotice(`${b.name} associated to subnet ${a.name}`);
    } else if (a.kind === 'vm' && b.kind === 'managedDisk') {
      s.attachDataDisk(a.id, b.id);
      s.setNotice(`${b.name} attached to ${a.name} as a data disk`);
    } else if ((a.kind === 'vm' || a.kind === 'nva')
      && (b.kind === 'vm' || b.kind === 'nva')) {
      setSrc(a.id); setDst(b.id);
    }
  }

  async function run() {
    s.setError(null); setRunning(true);
    const fingerprint = topologyFingerprint(s.resources);
    try {
      s.setResult(await runDiagnostic(diag, s.resources, src, dst), fingerprint);
      s.setMode('Test'); setRightOpen(true); setRightTab('trace');
    } catch (e) {
      s.setError(e instanceof Error ? e.message : String(e));
    } finally { setRunning(false); }
  }

  async function refreshProjects() {
    try { setProjects(await listProjects()); }
    catch (e) { s.setError(`Project list failed — ${e instanceof Error ? e.message : String(e)}`); }
  }

  async function onSave(asNew = false) {
    s.setError(null); s.setNotice(null);
    const name = s.projectName.trim() || 'Basic VNet lab';
    try {
      const p = !asNew && s.projectId != null
        ? await updateProject(s.projectId, name, s.resources, s.meta, s.projectUpdatedAt)
        : await saveProject(name, s.resources, s.meta);
      if (p.id != null) s.setProjectId(p.id);
      if (p.updated_at != null) s.setProjectUpdatedAt(p.updated_at);
      setSaveConflict(null);
      setSavedKey(docKey);
      let count = '';
      try {
        const list = await listProjects();
        setProjects(list);
        count = ` · ${list.length} project(s) in your session`;
      } catch { /* list is best-effort */ }
      s.setNotice(`${!asNew && s.projectId != null ? 'Updated' : 'Saved'} project${p.id != null ? ` #${p.id}` : ''} (schema v4)${count}`);
      if (revisionsOpen && p.id != null) void refreshRevisions(p.id);
    } catch (e) {
      if (e instanceof SaveConflictError) {
        // Never silent-overwrite: the user picks reload or save-as-copy.
        setSaveConflict(e);
      } else {
        s.setError(`Save failed — ${e instanceof Error ? e.message : String(e)}`);
      }
    }
  }

  async function onOpenProject(id: number) {
    s.setError(null); s.setNotice(null);
    try {
      const doc = await getProject(id);
      if (Number(doc.schema_version ?? 1) < 3) {
        s.setError('That is a legacy (schema v2) project — the legacy format is unsupported and it has no simcore topology, so the workspace cannot open it. Export it from the old version and re-create it here.');
        return;
      }
      const { name, resources, meta } = parseProjectDocument(JSON.stringify(doc));
      s.replaceAll(resources, name, meta);
      pendingBaseline.current = true;
      s.setProjectId(id);
      s.setProjectUpdatedAt(typeof doc.updated_at === 'number' ? doc.updated_at : null);
      setSaveConflict(null);
      const vms2 = resources.filter((r) => r.kind === 'vm');
      if (vms2[0]) setSrc(vms2[0].id);
      if (vms2[1]) setDst(vms2[1].id);
      setProjectsOpen(false);
      s.setNotice(`Opened project #${id} “${name}” (${resources.length} resources)`);
    } catch (e) {
      s.setError(`Open failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onDuplicateProject(id: number) {
    s.setError(null); s.setNotice(null);
    try {
      const p = await duplicateProject(id);
      await refreshProjects();
      s.setNotice(`Duplicated as project${p.id != null ? ` #${p.id}` : ''} “${p.name ?? ''}”`);
    } catch (e) {
      s.setError(`Duplicate failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onDeleteProject(id: number, name: string) {
    if (!window.confirm(`Delete project #${id} “${name}”? This cannot be undone.`)) return;
    s.setError(null); s.setNotice(null);
    try {
      await deleteProject(id);
      if (s.projectId === id) s.setProjectId(null);
      await refreshProjects();
      s.setNotice(`Deleted project #${id} “${name}”`);
    } catch (e) {
      s.setError(`Delete failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function refreshRevisions(projectId = s.projectId) {
    if (projectId == null) { setRevisions([]); return; }
    try { setRevisions(await listRevisions(projectId)); }
    catch (e) {
      setRevisions([]);
      s.setError(`History failed to load — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onRestoreRevision(rev: ProjectRevision) {
    const projectId = s.projectId;
    if (projectId == null) return;
    if (!window.confirm(restoreConfirmText(rev, isDirty))) return;
    s.setError(null); s.setNotice(null);
    try {
      const restored = await restoreRevision(projectId, rev.id);
      // Re-read the restored project: canvas, name and the save-conflict
      // token all come from the server's current version, never stale.
      const doc = await getProject(projectId);
      if (Number(doc.schema_version ?? 1) < 3) {
        s.setProjectId(projectId);
        s.setProjectUpdatedAt(
          typeof doc.updated_at === 'number' ? doc.updated_at
            : restored.updated_at ?? null);
        s.setError('That earlier version was restored, but it is a legacy (schema v2) project the workspace cannot open. Your previous version is in History — restore it to go back.');
        await refreshRevisions(projectId);
        return;
      }
      const { name, resources, meta } = parseProjectDocument(JSON.stringify(doc));
      s.replaceAll(resources, name, meta);
      pendingBaseline.current = true;
      s.setProjectId(projectId);
      s.setProjectUpdatedAt(
        typeof doc.updated_at === 'number' ? doc.updated_at
          : restored.updated_at ?? null);
      setSaveConflict(null);
      const vms2 = resources.filter((r) => r.kind === 'vm');
      if (vms2[0]) setSrc(vms2[0].id);
      if (vms2[1]) setDst(vms2[1].id);
      await refreshRevisions(projectId);
      s.setNotice(
        `Restored “${name}” (${resources.length} resources). ` +
        'The version you had before is now at the top of History, so you can undo this restore.');
    } catch (e) {
      s.setError(`Restore failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  function download(filename: string, content: string | Blob, type?: string) {
    const url = URL.createObjectURL(
      content instanceof Blob ? content : new Blob([content], { type }));
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  function onExport() {
    const doc = toProjectDocument(s.projectName.trim() || 'Basic VNet lab', s.resources, s.meta);
    download(
      `${doc.name.replace(/[^\w-]+/g, '-').toLowerCase()}.json`,
      JSON.stringify(doc, null, 2), 'application/json',
    );
    s.setNotice('Exported project JSON (schema v4)');
  }

  async function onExportMarkdown() {
    const generatedAt = new Date();
    const name = s.projectName.trim() || 'Basic VNet lab';
    try {
      const { designToMarkdown, markdownFilename } = await import('./markdownExport');
      const markdown = designToMarkdown({
        projectName: name,
        projectId: s.projectId,
        resources: s.resources,
        meta: s.meta,
        generatedAt,
        cost: s.cost ? { ...s.cost, stale: selectCostStale(s) } : null,
        simulation: s.result ? { result: s.result, stale } : null,
        lab: s.latestLab,
      });
      download(markdownFilename(name, generatedAt), markdown, 'text/markdown');
      s.setNotice('Exported design summary (Markdown)');
    } catch (e) {
      s.setError(`Markdown export failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onExportBicep() {
    const name = s.projectName.trim() || 'Basic VNet lab';
    try {
      const { bicepFilename, designToBicep } = await import('./bicepExport');
      download(bicepFilename(name), designToBicep(name, s.resources), 'text/plain');
      s.setNotice('Exported Bicep (design topology; TODO comments where the design is silent)');
    } catch (e) {
      s.setError(`Bicep export failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onExportTerraform() {
    const name = s.projectName || 'azure-playground';
    try {
      const { designToTerraform, terraformFilename } = await import('./terraformExport');
      download(terraformFilename(name), designToTerraform(name, s.resources), 'text/plain');
      s.setNotice('Exported Terraform (design topology; TODO comments where the design is silent)');
    } catch (e) {
      s.setError(`Terraform export failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }
  async function onExportPng() {
    s.setError(null);
    const name = s.projectName.trim() || 'Basic VNet lab';
    try {
      const { pngFilename, renderPngBlob } = await import('./pngExport');
      download(pngFilename(name), await renderPngBlob(name, s.resources));
      s.setNotice('Exported canvas diagram (PNG)');
    } catch (e) {
      s.setError(`PNG export failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onImport(file: File) {
    s.setError(null); s.setNotice(null);
    try {
      const { name, resources, meta } = parseProjectDocument(await file.text());
      s.replaceAll(resources, name, meta);
      s.setNotice(`Imported “${name}” (${resources.length} resources)`);
    } catch (e) {
      s.setError(`Import failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onAccount(action: 'register' | 'login' | 'logout') {
    s.setError(null); s.setNotice(null);
    try {
      if (action === 'logout') {
        await logoutAccount();
        setAccount({ authenticated: false, handle: null, anonymous_workspace: true });
        setProjects(null);
        s.setNotice('Logged out — back to anonymous workspace');
        return;
      }
      const result = action === 'register'
        ? await registerAccount(handle.trim(), passphrase)
        : await loginAccount(handle.trim(), passphrase);
      setPassphrase('');
      setAccount({ authenticated: true, handle: result.handle, anonymous_workspace: false });
      await refreshProjects();
      s.setNotice(action === 'register'
        ? `Account @${result.handle} created — this workspace is claimed`
        : `Logged in as @${result.handle}`);
    } catch (e) {
      s.setError(`Account failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onShare() {
    if (s.projectId == null) {
      s.setError('Save the project first, then create a share link.');
      return;
    }
    s.setError(null); s.setNotice(null);
    try {
      const share = await createShare(s.projectId, 30);
      const url = `${window.location.origin}${share.share_path}`;
      try { await navigator.clipboard.writeText(url); } catch { /* link shown below */ }
      s.setNotice(`Read-only share link (30 days, copied if clipboard allowed): ${url}`);
      if (sharesOpen) await refreshShares();
    } catch (e) {
      s.setError(`Share failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function refreshShares() {
    if (s.projectId == null) { setShares([]); return; }
    try { setShares(await listShares(s.projectId)); }
    catch (e) {
      setShares([]);
      s.setError(`Share list failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onRevokeShare(shareId: number) {
    if (s.projectId == null) return;
    if (!window.confirm(`Revoke share link #${shareId}? Anyone holding it loses access immediately.`)) return;
    s.setError(null); s.setNotice(null);
    try {
      await revokeShare(s.projectId, shareId);
      await refreshShares();
      s.setNotice(`Share link #${shareId} revoked`);
    } catch (e) {
      s.setError(`Revoke failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onCopyShared() {
    if (!sharedToken) return;
    s.setError(null); s.setNotice(null);
    try {
      const copied = await copySharedProject(sharedToken);
      s.setProjectId(copied.id);
      setSharedToken(null);
      window.history.replaceState(null, '', '/');
      await refreshProjects();
      s.setNotice(`Copied to your workspace as project #${copied.id}`);
    } catch (e) {
      s.setError(`Copy failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function onImportAzureSnapshot(file: File) {
    s.setError(null); s.setNotice(null);
    try {
      const result = await importAzureSnapshot(JSON.parse(await file.text()));
      if (!result.resources.length) {
        throw new Error(
          `no mappable networking resources (${result.summary.unsupported} unsupported)`);
      }
      s.replaceAll(result.resources, result.name);
      const vms2 = result.resources.filter((r) => r.kind === 'vm');
      if (vms2[0]) setSrc(vms2[0].id);
      if (vms2[1]) setDst(vms2[1].id);
      s.setNotice(
        `Connected snapshot imported read-only: ${result.summary.mapped} mapped, ` +
        `${result.summary.unsupported} unsupported, ${result.findings.length} finding(s). ` +
        'No Azure credentials used; Azure was not mutated.');
    } catch (e) {
      s.setError(`Azure snapshot import failed — ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  return (
    <div className="shell">
      {welcome && (
        <div className="welcome-backdrop">
          <section className="welcome" role="dialog" aria-label="Welcome">
            <h2>Learn Azure networking by doing</h2>
            <p>Draw. Test. See why. No Azure account needed.</p>
            <button className="primary" onClick={() => {
              dismissWelcome(); s.setMode('Learn'); setLeftOpen(true);
            }}>Start guided lab (5 min)</button>
            <button onClick={() => { dismissWelcome(); s.setMode('Build'); }}>
              Open example network
            </button>
            <button onClick={() => {
              dismissWelcome(); s.setMode('Build');
              s.replaceAll([], 'Untitled network'); setSavedKey(null);
            }}>Blank canvas</button>
          </section>
        </div>
      )}
      <header>
        <h1 className="brand">Azure Playground</h1>
        <span className="project-title">
          <input className="project-name" aria-label="Project name" value={s.projectName}
            onChange={(e) => s.setProjectName(e.target.value)} />
          <span aria-hidden="true">✎</span>
          <span className={isSaved ? 'saved ok' : 'saved muted'} role="status">
            {isSaved ? 'Saved ✓' : 'Unsaved'}
          </span>
        </span>
        <nav aria-label="Mode" className="mode-tabs">
          {MODES.map((m) => (
            <button key={m} className={s.mode === m ? 'on' : ''} aria-pressed={s.mode === m}
              onClick={() => { s.setMode(m); if (m === 'Learn') setLeftOpen(true); if (m === 'Test' && s.result) { setRightOpen(true); setRightTab('trace'); } }}>{m}</button>
          ))}
        </nav>
        <span className="header-actions">
          <button onClick={() => s.undo()} disabled={!s.past.length}
            aria-label="Undo" title={s.past.length ? 'Undo last change (Ctrl+Z)' : 'Nothing to undo yet'}>↩</button>
          <button onClick={() => s.redo()} disabled={!s.future.length}
            aria-label="Redo" title={s.future.length ? 'Redo (Ctrl+Shift+Z)' : 'Nothing to redo'}>↪</button>
          <button onClick={() => void onShare()} disabled={s.projectId == null}
            title={s.projectId == null ? 'Save the project to share it' : 'Create a revocable read-only share link'}>
            Share
          </button>
          <details className="menu">
            <summary>File ▾</summary>
            <div className="menu-panel" onClick={(e) => e.currentTarget.closest('details')?.removeAttribute('open')}>
              <button onClick={() => void onSave()}>{s.projectId != null ? `Save #${s.projectId}` : 'Save'}</button>
              {s.projectId != null && <button onClick={() => void onSave(true)}>Save as new</button>}
              <button aria-expanded={projectsOpen} onClick={() => {
                setProjectsOpen(!projectsOpen);
                if (!projectsOpen) void refreshProjects();
              }}>Open…</button>
              <button onClick={() => {
                s.replaceAll(defaultLab.map((r) => ({ ...r, rules: r.rules?.map((x) => ({ ...x })) })), 'Basic VNet lab');
                setSavedKey(null);
                setSrc('nic-a'); setDst('nic-b'); s.setNotice('New lab (unsaved)');
              }}>New</button>
              <button onClick={() => fileRef.current?.click()}>Import</button>
              <button onClick={() => connectedRef.current?.click()}
                title="Import an exported Azure snapshot JSON read-only; no credentials, no ARM calls">
                Import Azure snapshot
              </button>
              <button aria-expanded={sharesOpen} disabled={s.projectId == null}
                title={s.projectId == null ? 'Save the project to manage share links' : 'List and revoke read-only share links'}
                onClick={() => {
                  setSharesOpen(!sharesOpen);
                  if (!sharesOpen) void refreshShares();
                }}>
                Manage shares
              </button>
              <button aria-expanded={revisionsOpen} disabled={s.projectId == null}
                title={s.projectId == null
                  ? 'Save and open a project to see its earlier versions'
                  : 'Earlier saved versions of this project — restore any of them'}
                onClick={() => {
                  setRevisionsOpen(!revisionsOpen);
                  if (!revisionsOpen) { setRevisions(null); void refreshRevisions(); }
                }}>
                History…
              </button>
            </div>
          </details>
          <details className="menu">
            <summary>Export ▾</summary>
            <div className="menu-panel" onClick={(e) => e.currentTarget.closest('details')?.removeAttribute('open')}>
              <button onClick={onExport}>Export JSON</button>
              <button onClick={() => void onExportMarkdown()}>Export Markdown</button>
              <button onClick={() => void onExportBicep()}>Export Bicep</button>
              <button onClick={() => void onExportTerraform()}>Export Terraform</button>
              <button onClick={() => void onExportPng()}>Export PNG</button>
            </div>
          </details>
          <button aria-expanded={accountOpen} onClick={() => setAccountOpen(!accountOpen)}>
            {account?.handle ? `@${account.handle}` : 'Account'}
          </button>
        </span>
        <input ref={fileRef} type="file" accept="application/json,.json" hidden aria-label="Import JSON file"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) void onImport(f); e.target.value = ''; }} />
        <input ref={connectedRef} type="file" accept="application/json,.json" hidden
          aria-label="Import Azure snapshot JSON file"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) void onImportAzureSnapshot(f); e.target.value = ''; }} />
      </header>

      {draftOffer && (
        <section className="projects" aria-label="Unsaved draft">
          <strong>Unsaved draft found</strong>
          <span className="muted">
            “{draftOffer.name}” ({draftOffer.resources.length} resources), autosaved{' '}
            {new Date(draftOffer.savedAt).toLocaleString()} in this browser.
            Restore it, or discard it and keep the current canvas.
          </span>
          <button className="primary-inline" onClick={() => resolveDraft(true)}>Restore draft</button>
          <button onClick={() => resolveDraft(false)}>Discard draft</button>
        </section>
      )}

      {saveConflict && s.projectId != null && (
        <section className="projects" role="alertdialog" aria-label="Save conflict">
          <strong>This project changed since you opened it</strong>
          <span className="muted">
            {saveConflict.currentName ? `“${saveConflict.currentName}”` : 'The saved version'}
            {saveConflict.currentUpdatedAt != null
              ? ` was saved ${new Date(saveConflict.currentUpdatedAt * 1000).toLocaleString()}`
              : ' was saved'} in another tab or device. Your changes here were
            not saved, and nothing was overwritten. Reload the latest version
            (your changes here are discarded), or save your work as a copy.
          </span>
          <button className="primary-inline" onClick={() => void onOpenProject(s.projectId!)}>
            Reload latest
          </button>
          <button onClick={() => void onSave(true)}>Save as copy</button>
          <button onClick={() => setSaveConflict(null)}>Keep editing</button>
        </section>
      )}

      {(accountOpen || sharedToken) && (
        <section className="projects" aria-label="Account and sharing">
          {sharedToken && (
            <>
              <strong>Shared project (read-only)</strong>
              <span className="muted">Save creates your own copy; the original is never overwritten.</span>
              <button onClick={() => void onCopyShared()}>Copy to my workspace</button>
            </>
          )}
          {accountOpen && accountError && (
            <>
              <span className="err" role="alert">Account status failed to load — {accountError}</span>
              <button onClick={loadAccount}>Retry account</button>
            </>
          )}
          {accountOpen && !accountError && (account?.authenticated ? (
            <>
              <strong>Account @{account.handle}</strong>
              <span className="muted">Projects in this workspace follow your account across devices.</span>
              <button onClick={() => void onAccount('logout')}>Log out</button>
            </>
          ) : (
            <>
              <strong>Optional account</strong>
              <span className="muted">
                Create an account to claim this anonymous workspace, or log in on
                another device. Login switches workspace; anonymous projects are
                not merged automatically.
              </span>
              <input aria-label="Account handle" placeholder="handle" value={handle}
                onChange={(e) => setHandle(e.target.value)} autoComplete="username" />
              <input aria-label="Account passphrase" placeholder="passphrase (12+ chars)"
                type="password" value={passphrase}
                onChange={(e) => setPassphrase(e.target.value)}
                autoComplete="current-password" />
              <button onClick={() => void onAccount('register')}>Create account</button>
              <button onClick={() => void onAccount('login')}>Log in</button>
            </>
          ))}
        </section>
      )}

      {sharesOpen && (
        <section className="projects" aria-label="Share links">
          <strong>Read-only share links</strong>
          <span className="muted">
            {s.projectId == null
              ? 'Save the project first.'
              : `Project #${s.projectId}. Revoking takes effect immediately; the original link text is not stored.`}
          </span>
          <button disabled={s.projectId == null} onClick={() => void refreshShares()}>Refresh shares</button>
          {shares === null ? <p className="muted">Loading…</p>
            : shares.length === 0 ? <p className="muted">No share links yet — press Share.</p>
            : (
              <ul>
                {shares.map((share) => {
                  const expired = share.expires_at * 1000 <= Date.now();
                  const status = share.revoked_at ? 'revoked' : expired ? 'expired' : 'active';
                  return (
                    <li key={share.id}>
                      <span>
                        #{share.id} · {status} · created{' '}
                        {new Date(share.created_at * 1000).toLocaleString()} · expires{' '}
                        {new Date(share.expires_at * 1000).toLocaleString()}
                      </span>
                      {status === 'active' && (
                        <button className="danger-inline"
                          onClick={() => void onRevokeShare(share.id)}>
                          Revoke #{share.id}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
        </section>
      )}

      {revisionsOpen && (
        <section className="projects" aria-label="Project history">
          <strong>Earlier versions of this project</strong>
          <span className="muted">
            {s.projectId == null
              ? 'Save and open a project first — its earlier versions will appear here.'
              : 'Every save keeps the version before it (the latest 20). ' +
                'Restoring brings that version back, and the version you have ' +
                'now is kept too, so a restore can be undone.'}
          </span>
          <button disabled={s.projectId == null}
            onClick={() => { setRevisions(null); void refreshRevisions(); }}>
            Refresh history
          </button>
          {s.projectId != null && (revisions === null
            ? <p className="muted">Loading…</p>
            : revisions.length === 0
              ? <p className="muted">No earlier versions yet — save a change and the version before it will appear here.</p>
              : (
                <ul>
                  {revisions.map((rev) => (
                    <li key={rev.id}>
                      <span>{revisionSummary(rev)}</span>
                      <button onClick={() => void onRestoreRevision(rev)}>
                        Restore
                      </button>
                    </li>
                  ))}
                </ul>
              ))}
        </section>
      )}

      {projectsOpen && (
        <section className="projects" aria-label="Saved projects">
          <strong>Your saved projects</strong>
          <span className="muted">
            {account?.handle
              ? `Account @${account.handle} workspace.`
              : 'Anonymous session-scoped — only this browser session sees them.'}
          </span>
          <button onClick={() => void refreshProjects()}>Refresh</button>
          {projects === null ? <p className="muted">Loading…</p>
            : projects.length === 0 ? <p className="muted">No saved projects yet — press Save.</p>
            : (
              <ul>
                {projects.map((p) => (
                  <li key={p.id} className={s.projectId === p.id ? 'on' : ''}>
                    <span>#{p.id} {p.name}{s.projectId === p.id ? ' · open' : ''}</span>
                    <button onClick={() => void onOpenProject(p.id)}>Open #{p.id}</button>
                    <button onClick={() => void onDuplicateProject(p.id)}>Duplicate #{p.id}</button>
                    <button className="danger-inline" onClick={() => void onDeleteProject(p.id, p.name)}>Delete #{p.id}</button>
                  </li>
                ))}
              </ul>
            )}
        </section>
      )}

      <aside className="left" aria-label="Catalog and labs">
        <h3>
          Catalog
          <button className="collapse" aria-expanded={leftOpen} aria-label={leftOpen ? 'Collapse panel' : 'Expand panel'} title={leftOpen ? 'Collapse' : 'Expand'} onClick={() => setLeftOpen(!leftOpen)}>
            {leftOpen ? '‹' : '›'}
          </button>
        </h3>
        {leftOpen && (
          <>
            {s.mode === 'Learn' ? (
              <Suspense fallback={<p className="muted">Loading labs…</p>}>
                <LabsPanel />
              </Suspense>
            ) : s.mode === 'Test' ? (
              <p className="muted">Pick two VMs → ▶ Run</p>
            ) : (
              <>
                <p className="muted" title="Shift-click / Shift-drag: select several. Drag moves the selection. Delete removes it (Undo restores).">Click or drag to add.</p>
                {catalogError && (
                  <p className="err" role="alert">
                    Service catalog failed to load — {catalogError}. The canvas
                    resources above still work.{' '}
                    <button onClick={loadCatalog}>Retry catalog</button>
                  </p>
                )}
                <div className="mvp">
                  {MVP.map((m) => (
                    <button key={m.kind} draggable title={m.analogy}
                      aria-label={`Add ${m.label} — ${m.analogy}`}
                      onDragStart={(e) => e.dataTransfer.setData('text/kind', m.kind)}
                      onClick={() => s.add(m.kind)}>
                      <ServiceIcon url={kindIcon(m.kind).url} kind={m.kind} />
                      <span>+ {m.label}</span>
                    </button>
                  ))}
                </div>
                <input placeholder="Search…" value={query}
                  onChange={(e) => setQuery(e.target.value)} aria-label="Search catalog" />
                <div className="chips" role="group" aria-label="Catalog categories">
                  {categories.map((c) => (
                    <button key={c} className={category === c ? 'on' : ''} onClick={() => setCategory(c)}>{c}</button>
                  ))}
                </div>
                <label className="inline diagram-toggle">
                  <input type="checkbox" checked={showDiagramOnly}
                    onChange={(e) => setShowDiagramOnly(e.target.checked)} />
                  Diagram-only ({diagramOnlyCount})
                </label>
                <p className="muted" title="Diagram-only services can be drawn for reference; they do not run in the test yet.">{visibleCatalog.length} shown</p>
                <ul className="catalog">
                  {visibleCatalog.slice(0, 80).map((c) => (
                    <li key={c.id} title={`${catalogCopy(c.id)?.purpose ?? c.purpose ?? c.category}${catalogCopy(c.id)?.analogy ? ` — ${catalogCopy(c.id)?.analogy}` : ''}`}>
                      <ServiceIcon url={catalogIconUrl(c.id)} />
                      <span>
                        {c.name}
                        {c.depth !== 'playable' && <span className="badge">Diagram</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}
            {s.mode === 'Build' && (
              <Suspense fallback={<p className="muted">Loading setup &amp; cost panel…</p>}>
                <ParityPanel />
              </Suspense>
            )}
          </>
        )}
      </aside>

      <main aria-label="Canvas"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          const kind = e.dataTransfer.getData('text/kind') as ResourceKind;
          if (MVP.some((m) => m.kind === kind)) s.add(kind);
        }}
      >
        <ReactFlow
          nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.12 }} minZoom={0.2}
          onInit={(inst) => { flowRef.current = inst; }}
          onNodesChange={onNodesChange}
          deleteKeyCode={null}
          multiSelectionKeyCode={['Shift', 'Meta', 'Control']}
          selectionKeyCode="Shift"
          selectionMode={SelectionMode.Full}
          onSelectionChange={onSelectionChange}
          onNodeClick={(e, n) => {
            // Modifier clicks toggle in React Flow and sync via
            // onSelectionChange; a plain click collapses to one node,
            // except the click that trails a group drag.
            if (!e.shiftKey && !e.metaKey && !e.ctrlKey
              && Date.now() - lastDragStopAtRef.current > 300) {
              s.select(n.id);
            }
            setRightTab('properties');
            if (window.innerWidth <= 760) setRightOpen(true);
          }}
          onPaneClick={() => s.select(null)}
          onNodeDragStop={(_, n, dragged) => {
            lastDragStopAtRef.current = Date.now();
            // `dragged` holds every node the drag moved (the whole
            // selection, offsets intact; children of a dragged parent
            // ride along and are excluded). One commit, one undo step.
            s.moveMany((dragged?.length ? dragged : [n]).map((d) => ({
              id: d.id, x: d.position.x, y: d.position.y,
            })));
          }}
          onConnect={onConnect}
          isValidConnection={validConnection}
        >
          <Background color="#22365a" gap={22} size={1} />
          <Controls position="bottom-right" />
        </ReactFlow>
        <nav className="canvas-toolbar scope-crumb" aria-label="Scope"
          title={`${s.mode} · ${s.resources.length} resources`}>
          {breadcrumbChain(s.meta.hierarchy, s.meta.setup)
            .filter((sc) => sc.kind !== 'resourceGroup')
            .map((sc, i) => (
              <span key={sc.id} className={i > 0 ? 'crumb-mid' : ''}>
                {i > 0 && <span className="crumb-sep">›</span>}
                <span className="crumb-name">{sc.name}</span>
              </span>
            ))}
          <span className="crumb-sep">›</span>
          <select aria-label="Active resource group"
            value={s.meta.setup.resource_group_id}
            onChange={(e) => {
              const next = setupForRg(s.meta.hierarchy, e.target.value,
                s.meta.setup.awaf_mode);
              if (next) s.setSetup(next);
            }}>
            {s.meta.hierarchy.resource_groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name} · {rgCounts(s.resources, s.meta.hierarchy,
                  s.meta.setup).get(g.id) ?? 0}
              </option>
            ))}
          </select>
        </nav>
        <div className="canvas-legend" aria-hidden="true">
          <span><span className="sw assoc" />Setting</span>
          <span><span className="sw conn" />Peering / VPN</span>
          <span><span className="sw test" />Test path</span>
        </div>
      </main>

      <aside className={`right ${rightOpen ? 'open' : ''}`} aria-label="Inspector">
        <div className="rail-head">
          <div className="rail-tabs" role="group" aria-label="Inspector panels">
            <button type="button" aria-pressed={rightTab === 'properties'}
              className={rightTab === 'properties' ? 'on' : ''}
              onClick={() => { setRightTab('properties'); setRightOpen(true); }}>Properties</button>
            <button type="button" aria-pressed={rightTab === 'trace'}
              className={rightTab === 'trace' ? 'on' : ''}
              onClick={() => { setRightTab('trace'); setRightOpen(true); }}>Trace</button>
            <button type="button"
              title="Jump to the validation summary"
              onClick={() => {
                setRightTab('properties'); setRightOpen(true);
                requestAnimationFrame(() => document
                  .querySelector('[aria-label="Validation summary"]')
                  ?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }));
              }}>Health{issues.length ? ` (${issues.length})` : ''}</button>
          </div>
          <button className="collapse" aria-expanded={rightOpen} aria-label={rightOpen ? 'Collapse panel' : 'Expand panel'} title={rightOpen ? 'Collapse' : 'Expand'} onClick={() => setRightOpen(!rightOpen)}>
            {rightOpen ? '›' : '‹'}
          </button>
        </div>
        {rightOpen && rightTab === 'trace' && (s.result ? (
          <PacketFlowPanel
            result={s.result}
            playhead={s.playhead}
            stale={stale}
            running={running}
            resourceName={(id) => s.resources.find((r) => r.id === id)?.name ?? null}
            onSeek={(i) => { s.setPlayhead(i); s.setPlaying(false); }}
            onRerun={() => void run()}
            onFix={(id) => focusIssue(id)}
          />
        ) : (
          <p className="muted">No test yet — press ▶ Run.</p>
        ))}
        {rightOpen && rightTab === 'properties' && (s.selectedIds.length > 1 ? (
          <div className="inspector">
            <p><strong>{s.selectedIds.length} resources selected</strong></p>
            <ul className="lab-nodes">
              {s.resources.filter((r) => s.selectedIds.includes(r.id)).map((r) => (
                <li key={r.id}>{kindIcon(r.kind).productName} · {r.name}</li>
              ))}
            </ul>
            <button className="danger" onClick={() => {
              if (window.confirm(`Delete ${s.selectedIds.length} selected resources (and anything inside them)? You can undo right after.`)) {
                s.removeMany([...s.selectedIds]);
              }
            }}>Delete selected ({s.selectedIds.length})</button>
            <button onClick={() => s.select(null)}>Clear selection</button>
          </div>
        ) : selected ? (
          <Inspector key={selected.id} resource={selected} />
        ) : <p className="muted" title="Shift-click / Shift-drag: select several. Drag moves them together. Delete removes the selection.">Select a resource.</p>)}
        {s.error && <p className="err" role="alert">{s.error}</p>}
        {rightOpen && rightTab === 'properties' && (
          <section className="validation" aria-label="Validation summary">
            <h4>Validation{issues.length ? ` (${issues.length} issue${issues.length === 1 ? '' : 's'})` : ''}</h4>
            {validationError ? (
              <p className="err" role="alert">
                Validation could not run — {validationError}. The design was
                not changed.{' '}
                <button onClick={() => setValidationRetry((n) => n + 1)}>
                  Retry validation
                </button>
              </p>
            ) : serverFindings === null && issues.length === 0 ? (
              <p className="muted" role="status">Checking the design…</p>
            ) : issues.length === 0 ? (
              <p className="ok" role="status">✓ No issues</p>
            ) : (
              <ul>
                {issues.map((issue, i) => (
                  <li key={`${issue.code}-${issue.resourceId ?? ''}-${i}`}>
                    <button className="issue"
                      disabled={!issue.resourceId
                        || !s.resources.some((r) => r.id === issue.resourceId)}
                      title="Select and focus this resource"
                      onClick={() => focusIssue(issue.resourceId)}>
                      <span className={`sev sev-${issue.severity}`}>
                        {issue.severity}
                      </span>
                      <span>{issue.message}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </aside>

      {s.mode === 'Test' && (
      <section className="bottom">
        <div className="controls">
          <select value={diag} onChange={(e) => setDiag(e.target.value as DiagnosticKind)} aria-label="Protocol">
            <option value="ping">Ping (ICMP)</option>
            <option value="tcp">TCP 443</option>
          </select>
          <select value={src} onChange={(e) => setSrc(e.target.value)} aria-label="Source">
            {endpoints.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </select>
          <span>→</span>
          <select value={dst} onChange={(e) => setDst(e.target.value)} aria-label="Destination">
            {endpoints.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </select>
          <button onClick={run} disabled={running || endpoints.length < 2}>{running ? 'Running…' : '▶ Run'}</button>
          <button onClick={() => s.setPlaying(!s.playing)} disabled={!s.result}>
            {s.playing ? 'Pause' : 'Resume'}
          </button>
          <button onClick={s.step} disabled={!s.result}>Step</button>
          <button onClick={s.resetSim} disabled={!s.result}>Reset</button>
          <label className="inline">Speed
            <select value={s.speed} onChange={(e) => s.setSpeed(Number(e.target.value))} aria-label="Speed">
              <option value={0.5}>0.5×</option><option value={1}>1×</option>
              <option value={2}>2×</option><option value={4}>4×</option>
            </select>
          </label>
          {s.result && (
            <>
              <strong className={s.result.outcome === 'delivered' ? 'ok' : 'err'}>
                {s.result.outcome}
              </strong>
              {stale && <span className="stale" title="Topology changed since this run — re-run to refresh">STALE</span>}
              <span className="muted mono" title={`engine ${s.result.engine_version ?? '—'} · snapshot_hash ${s.result.snapshot_hash ?? ''}`}>
                #{s.result.snapshot_hash?.slice(0, 8) ?? '—'}
              </span>
            </>
          )}
        </div>
      </section>
      )}

      <div className={`status-strip${stale ? ' is-stale' : ''}`} role="status">
        <span className="strip-text">
          {s.error
            ? s.error
            : s.notice
              ?? (stale
                ? 'Result out of date — re-run.'
                : s.result
                  ? `${s.result.outcome} · ${endpointLabel(src)} → ${endpointLabel(dst)}`
                  : 'Ready.')}
        </span>
        {stale && s.mode === 'Test' && (
          <button type="button" onClick={() => void run()} disabled={running}>
            {running ? 'Running…' : 'Re-run test'}
          </button>
        )}
      </div>

      <footer>
        <span className="muted" title={ICON_ATTRIBUTION}>Azure icons © Microsoft · Independent lab — not endorsed</span>
        <span className="muted build-id" title={`${__BUILD_DATE__} · ${import.meta.env.MODE}`}>build {__BUILD_HASH__}</span>
      </footer>
    </div>
  );
}

function IpHint({ ip, prefix }: { ip: string; prefix?: string }) {
  const toNum = (v: string) => {
    const parts = v.split('.').map(Number);
    return parts.length === 4 && parts.every((n) => Number.isInteger(n) && n >= 0 && n <= 255)
      ? parts.reduce((a, n) => a * 256 + n, 0) : null;
  };
  let msg = prefix
    ? `Inside ${prefix} · 5 IPs reserved by Azure`
    : 'Pick a subnet first.';
  let bad = false;
  const ipNum = toNum(ip);
  if (ip && ipNum === null) { msg = 'Not a valid IPv4 address (e.g. 10.0.1.4).'; bad = true; }
  else if (ipNum !== null && prefix) {
    const [base, bitsRaw] = prefix.split('/');
    const baseNum = toNum(base); const bits = Number(bitsRaw);
    if (baseNum !== null && Number.isInteger(bits) && bits >= 0 && bits <= 32) {
      const size = 2 ** (32 - bits);
      const network = Math.floor(baseNum / size) * size;
      if (ipNum < network || ipNum >= network + size) {
        msg = `${ip} is outside ${prefix} — no connection.`; bad = true;
      } else if (ipNum - network <= 3 || ipNum === network + size - 1) {
        msg = `${ip} is reserved by Azure in ${prefix}.`; bad = true;
      } else {
        msg = `Inside ${prefix} ✓`;
      }
    }
  }
  return <p className={bad ? 'err' : 'muted'} role={bad ? 'alert' : undefined}>{msg}</p>;
}

function Inspector({ resource: r }: { resource: LabResource }) {
  const s = useStore();
  // Inspector options/defaults/labels: generated from the backend
  // registry (app/registry.py), never hand-copied here.
  const allocField = configField('azure.networkInterface', 'private_ip_allocation');
  const osField = configField('azure.virtualMachine', 'os');
  const sizeField = configField('azure.virtualMachine', 'size');
  const powerField = configField('azure.virtualMachine', 'power_state');
  const diskTypeField = configField('azure.virtualMachine', 'os_disk_type');
  const diskSizeField = configField('azure.virtualMachine', 'os_disk_size_gb');
  const mdTypeField = configField('azure.managedDisk', 'disk_type');
  const mdSizeField = configField('azure.managedDisk', 'size_gb');
  const mdCachingField = configField('azure.managedDisk', 'host_caching');
  const managedDisks = s.resources.filter((x) => x.kind === 'managedDisk');
  const vms = s.resources.filter((x) => x.kind === 'vm');
  const diskOwner = (diskId: string) =>
    vms.find((x) => x.dataDisks?.some((d) => d.diskId === diskId));
  const unattachedDisks = managedDisks.filter((d) => !diskOwner(d.id));
  const propagateField = configField('azure.routeTable', 'propagate_gateway_routes');
  const peeringFields = {
    access: configField('azure.virtualNetworkPeering', 'allow_virtual_network_access'),
    forwarded: configField('azure.virtualNetworkPeering', 'allow_forwarded_traffic'),
    transit: configField('azure.virtualNetworkPeering', 'allow_gateway_transit'),
    remote: configField('azure.virtualNetworkPeering', 'use_remote_gateways'),
  };
  const vnets = s.resources.filter((x) => x.kind === 'vnet');
  const subnets = s.resources.filter((x) => x.kind === 'subnet');
  const nsgs = s.resources.filter((x) => x.kind === 'nsg');
  const routeTables = s.resources.filter((x) => x.kind === 'routeTable');
  const nvas = s.resources.filter((x) => x.kind === 'nva');
  const vpnGateways = s.resources.filter((x) => x.kind === 'vpnGateway');
  const lngs = s.resources.filter((x) => x.kind === 'localNetworkGateway');
  const skuField = configField('azure.vpnGateway', 'sku');
  const tunnelField = configField('azure.vpnConnection', 'state');
  const bgpField = configField('azure.vpnConnection', 'bgp');
  const forwardingField = configField('azure.virtualAppliance', 'forwarding');
  const ruleField = (
    index: number, label: string, key: keyof NsgRule, type = 'text',
    list?: string,
  ) => (
    <label key={key}>{label}
      <input type={type} list={list} aria-label={`Rule ${index + 1} ${label}`}
        value={String((r.rules ?? [])[index]?.[key] ?? '')}
        onChange={(e) =>
          s.updateRule(r.id, index, {
            [key]: key === 'priority' ? Number(e.target.value) : e.target.value,
          } as Partial<NsgRule>)} />
    </label>
  );
  return (
    <div className="inspector">
      <p className="inspector-head">
        <ServiceIcon url={kindIcon(r.kind).url} kind={r.kind} />
        <strong>{kindIcon(r.kind).productName} · {r.name}</strong>
      </p>
      <details className="advanced"><summary>Advanced</summary>
        <p className="muted">{kindAnalogy(r.kind)}</p>
        <p className="muted">Internal id: {r.id}</p>
      </details>
      <label>Name<input value={r.name} aria-label="Name"
        onChange={(e) => s.update(r.id, { name: e.target.value })} /></label>
      <label>Resource group
        <select aria-label="Resource group"
          value={resourceRgId(r, s.meta.hierarchy, s.meta.setup)}
          onChange={(e) => s.update(r.id,
            { resourceGroupId: e.target.value })}>
          {s.meta.hierarchy.resource_groups.map((g) => (
            <option key={g.id} value={g.id}>{g.name}</option>
          ))}
        </select></label>
      {(() => {
        const eff = effectiveAssignments(s.meta.governance,
          s.meta.hierarchy,
          resourceRgId(r, s.meta.hierarchy, s.meta.setup));
        const chips = [
          ...eff.policy.map((a) => ({ ...a, kind: 'Policy' })),
          ...eff.rbac.map((a) => ({ ...a, kind: 'RBAC' })),
        ];
        return (
          <div className="inherited"
            title="Modelled assignments only — not evaluated.">
            <span className="inherited-label">Inherited</span>
            {chips.length === 0
              ? <span className="muted">None</span>
              : chips.map((a) => (
                <span key={`${a.kind}-${a.id}`} className="gov-chip"
                  title={`${a.inherited ? 'Inherited from' : 'Assigned at'} ${a.scopeName}`}>
                  {a.kind}: {a.label}
                  {a.principal ? ` · ${a.principal}` : ''}
                </span>
              ))}
          </div>
        );
      })()}
      {r.kind === 'vnet' && (
        <label>Address space<input value={r.addressSpace ?? ''} aria-label="Address space"
          onChange={(e) => s.update(r.id, { addressSpace: e.target.value })} /></label>
      )}
      {r.kind === 'subnet' && (
        <>
          <label>Prefix<input value={r.prefix ?? ''} aria-label="Prefix"
            onChange={(e) => s.update(r.id, { prefix: e.target.value })} /></label>
          <label>Parent VNet
            <select value={r.parentId ?? ''} aria-label="Parent VNet"
              onChange={(e) => s.update(r.id, { parentId: e.target.value })}>
              {vnets.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select></label>
          <label>Associated NSG
            <select value={r.nsgId ?? ''} aria-label="Associated NSG"
              onChange={(e) => {
                const nsgId = e.target.value || undefined;
                s.update(r.id, { nsgId });
                if (nsgId) s.update(nsgId, { parentId: r.id });
              }}>
              <option value="">(none)</option>
              {nsgs.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}
            </select></label>
          <label>Associated route table
            <select value={r.routeTableId ?? ''} aria-label="Associated route table"
              onChange={(e) => {
                const routeTableId = e.target.value || undefined;
                s.update(r.id, { routeTableId });
                if (routeTableId) s.update(routeTableId, { parentId: r.id });
              }}>
              <option value="">(none)</option>
              {routeTables.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}
            </select></label>
        </>
      )}
      {r.kind === 'vm' && (
        <>
          <label>Private IP<input value={r.privateIp ?? ''} aria-label="Private IP"
            onChange={(e) => s.update(r.id, { privateIp: e.target.value })} /></label>
          <IpHint ip={r.privateIp ?? ''} prefix={subnets.find((sn) => sn.id === r.parentId)?.prefix} />
          <label>Subnet
            <select value={r.parentId ?? ''} aria-label="Subnet"
              onChange={(e) => s.update(r.id, { parentId: e.target.value })}>
              {subnets.map((sn) => <option key={sn.id} value={sn.id}>{sn.name}</option>)}
            </select></label>
          <label>{allocField.label}
            <select value={r.privateIpAllocation ?? String(allocField.default)} aria-label="Private IP allocation"
              onChange={(e) => s.update(r.id, { privateIpAllocation: e.target.value })}>
              {(allocField.options ?? []).map((v) => <option key={v} value={v}>{v}</option>)}
            </select></label>
          <label title="In addition to the subnet NSG">NIC NSG
            <select value={r.nsgId ?? ''} aria-label="NIC NSG"
              onChange={(e) => s.update(r.id, { nsgId: e.target.value || undefined })}>
              <option value="">(none)</option>
              {nsgs.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}
            </select></label>
          <label>{osField.label}
            <select value={r.os ?? String(osField.default)} aria-label="Operating system"
              onChange={(e) => s.update(r.id, { os: e.target.value })}>
              {(osField.options ?? []).map((v) => <option key={v} value={v}>{v}</option>)}
            </select></label>
          <label>{sizeField.label}
            <select value={r.size ?? String(sizeField.default)} aria-label="VM size"
              onChange={(e) => s.update(r.id, { size: e.target.value })}>
              {(sizeField.options ?? []).map((v) => <option key={v} value={v}>{v}</option>)}
            </select></label>
          <label>{powerField.label}
            <select value={r.powerState ?? String(powerField.default)} aria-label="Power state"
              onChange={(e) => s.update(r.id, { powerState: e.target.value })}>
              {(powerField.options ?? []).map((v) => (
                <option key={v} value={v}>{v.charAt(0).toUpperCase() + v.slice(1)}</option>
              ))}
            </select></label>
          <label>{diskTypeField.label}
            <select value={r.osDiskType ?? String(diskTypeField.default)} aria-label="OS disk type"
              onChange={(e) => s.update(r.id, { osDiskType: e.target.value })}>
              {(diskTypeField.options ?? []).map((v) => <option key={v} value={v}>{v}</option>)}
            </select></label>
          <label>{diskSizeField.label}
            <input type="number" min={diskSizeField.min} max={diskSizeField.max} aria-label="OS disk size GB"
              value={r.osDiskSizeGb ?? Number(diskSizeField.default)}
              onChange={(e) => s.update(r.id, { osDiskSizeGb: Number(e.target.value) })} />
          </label>
          <div className="rules">
            <h4>Data disks</h4>
            {(r.dataDisks ?? []).length === 0 && (
              <p className="muted">No data disks attached. Add a Managed
                Disk from the palette, then attach it here or in the
                disk inspector.</p>
            )}
            {(r.dataDisks ?? []).map((d) => {
              const disk = managedDisks.find((x) => x.id === d.diskId);
              return (
                <fieldset key={d.diskId} className="rule">
                  <legend>{disk?.name ?? d.diskId}
                    {disk ? ` · ${disk.diskType ?? ''} · ${disk.sizeGb ?? '?'} GB` : ' · MISSING from the design'}</legend>
                  <label>LUN
                    <input type="number" min={0} aria-label={`LUN for ${disk?.name ?? d.diskId}`}
                      value={d.lun}
                      onChange={(e) => s.updateDataDisk(r.id, d.diskId,
                        { lun: Number(e.target.value) })} />
                  </label>
                  <label>{mdCachingField.label}
                    <select value={d.hostCaching}
                      aria-label={`Host caching for ${disk?.name ?? d.diskId}`}
                      onChange={(e) => s.updateDataDisk(r.id, d.diskId,
                        { hostCaching: e.target.value })}>
                      {(mdCachingField.options ?? []).map((v) =>
                        <option key={v} value={v}>{v}</option>)}
                    </select></label>
                  <button onClick={() => s.detachDataDisk(r.id, d.diskId)}>
                    Detach {disk?.name ?? d.diskId}</button>
                </fieldset>
              );
            })}
            {unattachedDisks.length > 0 && (
              <label>Attach data disk
                <select value="" aria-label="Attach data disk"
                  onChange={(e) => {
                    if (e.target.value) s.attachDataDisk(r.id, e.target.value);
                  }}>
                  <option value="">(choose an unattached disk)</option>
                  {unattachedDisks.map((d) =>
                    <option key={d.id} value={d.id}>
                      {d.name} · {d.diskType ?? ''} · {d.sizeGb ?? '?'} GB
                    </option>)}
                </select></label>
            )}
          </div>
          <p className="muted">Region follows the project Region A selector.
            Stopped VMs fail connectivity tests, like Azure.</p>
        </>
      )}
      {r.kind === 'managedDisk' && (() => {
        const owner = diskOwner(r.id);
        const att = owner?.dataDisks?.find((d) => d.diskId === r.id);
        return (
          <>
            <label>{mdTypeField.label}
              <select value={r.diskType ?? String(mdTypeField.default)}
                aria-label="Disk type"
                onChange={(e) => s.update(r.id, { diskType: e.target.value })}>
                {(mdTypeField.options ?? []).map((v) =>
                  <option key={v} value={v}>{v}</option>)}
              </select></label>
            <label>{mdSizeField.label}
              <input type="number" min={mdSizeField.min} max={mdSizeField.max}
                aria-label="Disk size GB"
                value={r.sizeGb ?? Number(mdSizeField.default)}
                onChange={(e) => s.update(r.id,
                  { sizeGb: Number(e.target.value) })} />
            </label>
            <label>Attached to VM
              <select value={owner?.id ?? ''} aria-label="Attached to VM"
                onChange={(e) => {
                  if (e.target.value) s.attachDataDisk(e.target.value, r.id);
                  else if (owner) s.detachDataDisk(owner.id, r.id);
                }}>
                <option value="">(not attached)</option>
                {vms.map((v) =>
                  <option key={v.id} value={v.id}>{v.name}</option>)}
              </select></label>
            {owner && att && (
              <>
                <label>LUN
                  <input type="number" min={0} aria-label="LUN" value={att.lun}
                    onChange={(e) => s.updateDataDisk(owner.id, r.id,
                      { lun: Number(e.target.value) })} />
                </label>
                <label>{mdCachingField.label}
                  <select value={att.hostCaching} aria-label="Host caching"
                    onChange={(e) => s.updateDataDisk(owner.id, r.id,
                      { hostCaching: e.target.value })}>
                    {(mdCachingField.options ?? []).map((v) =>
                      <option key={v} value={v}>{v}</option>)}
                  </select></label>
                <button onClick={() => s.detachDataDisk(owner.id, r.id)}>
                  Detach from {owner.name}</button>
              </>
            )}
            <p className="muted">A managed disk attaches to one VM at a
              time. The OS disk stays on the VM itself; this is a data
              disk. Cost: no baseline meter is mapped for managed
              disks, so the estimate reports MISSING.</p>
          </>
        );
      })()}
      {r.kind === 'nsg' && (
        <div className="rules">
          <h4>Custom security rules</h4>
          <p className="muted">{NSG_AUGMENTED_HINT}</p>
          <datalist id="nsg-service-tags">
            {NSG_SERVICE_TAG_SUGGESTIONS.map((tag) => (
              <option key={tag} value={tag} />
            ))}
          </datalist>
          {(r.rules ?? []).map((rule, i) => (
            <fieldset key={i} className="rule">
              <legend>{rule.name} · {rule.direction} · {rule.access} · priority {rule.priority}</legend>
              {ruleField(i, 'Name', 'name')}
              {ruleField(i, 'Priority', 'priority', 'number')}
              <label>Direction
                <select value={rule.direction} aria-label={`Rule ${i + 1} Direction`}
                  onChange={(e) => s.updateRule(r.id, i, { direction: e.target.value as NsgRule['direction'] })}>
                  <option value="inbound">inbound</option><option value="outbound">outbound</option>
                </select></label>
              <label>Access
                <select value={rule.access} aria-label={`Rule ${i + 1} Access`}
                  onChange={(e) => s.updateRule(r.id, i, { access: e.target.value as NsgRule['access'] })}>
                  <option value="Allow">Allow</option><option value="Deny">Deny</option>
                </select></label>
              {ruleField(i, 'Protocol', 'protocol')}
              {ruleField(i, 'Source', 'source', 'text', 'nsg-service-tags')}
              {ruleField(i, 'Destination', 'destination', 'text', 'nsg-service-tags')}
              {ruleField(i, 'Source port', 'source_port')}
              {ruleField(i, 'Destination port', 'destination_port')}
              {nsgRuleErrors(rule).map((err) => (
                <p key={err} className="err" role="alert">{err}</p>
              ))}
              <button onClick={() => s.removeRule(r.id, i)}>Delete rule {rule.name}</button>
            </fieldset>
          ))}
          <button onClick={() => s.addRule(r.id)}>Add inbound deny rule</button>
          <h5 title="Always apply, read-only. Custom rules run first (lower priority wins).">Default rules</h5>
          <ul className="lab-nodes">
            <li>AllowVnetInBound · priority 65000</li>
            <li>AllowAzureLoadBalancerInBound · priority 65001</li>
            <li>DenyAllInBound · priority 65500</li>
            <li>AllowVnetOutBound · priority 65000</li>
            <li>AllowInternetOutBound · priority 65001</li>
            <li>DenyAllOutBound · priority 65500</li>
          </ul>
        </div>
      )}
      {r.kind === 'routeTable' && (
        <div className="rules">
          <h4>User-defined routes</h4>
          <p className="muted">Longest prefix wins; a route here overrides the
            Azure system route for the same prefix. Next hop None drops traffic.</p>
          {(r.routes ?? []).map((route, i) => (
            <fieldset key={i} className="rule">
              <legend>{route.name} · {route.prefix} → {route.next_hop_type}</legend>
              <label>Name<input value={route.name} aria-label={`Route ${i + 1} Name`}
                onChange={(e) => s.updateRoute(r.id, i, { name: e.target.value })} /></label>
              <label>Address prefix<input value={route.prefix} aria-label={`Route ${i + 1} Prefix`}
                onChange={(e) => s.updateRoute(r.id, i, { prefix: e.target.value })} /></label>
              <label>Next hop type
                <select value={route.next_hop_type} aria-label={`Route ${i + 1} Next hop type`}
                  onChange={(e) => s.updateRoute(r.id, i, { next_hop_type: e.target.value })}>
                  {['VirtualNetwork', 'VirtualAppliance', 'VirtualNetworkGateway', 'Internet', 'None']
                    .map((v) => <option key={v} value={v}>{v}</option>)}
                </select></label>
              {route.next_hop_type === 'VirtualAppliance' && (
                <>
                  {nvas.length > 0 && (
                    <label>Next hop appliance (NVA)
                      <select aria-label={`Route ${i + 1} Next hop appliance`}
                        value={nvas.find((n) => n.privateIp
                          && n.privateIp === route.next_hop_ip)?.id ?? ''}
                        onChange={(e) => {
                          const nva = nvas.find((n) => n.id === e.target.value);
                          if (nva?.privateIp) {
                            s.updateRoute(r.id, i,
                              { next_hop_ip: nva.privateIp });
                          }
                        }}>
                        <option value="">(pick an NVA, or type its IP below)</option>
                        {nvas.map((n) => (
                          <option key={n.id} value={n.id}>
                            {n.name} · {n.privateIp ?? 'no IP'}
                            {n.forwardingEnabled === false
                              ? ' · forwarding OFF' : ''}
                          </option>
                        ))}
                      </select></label>
                  )}
                  <label>Next hop IP (appliance)
                    <input value={route.next_hop_ip ?? ''} aria-label={`Route ${i + 1} Next hop IP`}
                      onChange={(e) => s.updateRoute(r.id, i, { next_hop_ip: e.target.value })} />
                  </label>
                </>
              )}
              <button onClick={() => s.removeRoute(r.id, i)}>Delete route {route.name}</button>
            </fieldset>
          ))}
          <button onClick={() => s.addRoute(r.id)}>Add route</button>
          <label>
            <input type="checkbox" aria-label="Propagate gateway routes"
              checked={r.propagateGatewayRoutes ?? Boolean(propagateField.default)}
              onChange={(e) => s.update(r.id, { propagateGatewayRoutes: e.target.checked })} />
            {' '}{propagateField.label}
          </label>
        </div>
      )}
      {r.kind === 'peering' && (() => {
        const flags = peeringFlags(r);
        const localName = vnets.find((v) => v.id === r.localVnetId)?.name
          ?? 'local VNet';
        const remoteName = vnets.find((v) => v.id === r.remoteVnetId)?.name
          ?? 'remote VNet';
        const half = (
          title: string, which: 'peeringLocal' | 'peeringRemote',
          value: PeeringFlags,
        ) => (
          <fieldset className="rule">
            <legend>{title}</legend>
            {([
              ['allowVirtualNetworkAccess', peeringFields.access,
                'Allow virtual network access'],
              ['allowForwardedTraffic', peeringFields.forwarded,
                'Allow forwarded traffic'],
              ['allowGatewayTransit', peeringFields.transit,
                'Allow gateway transit'],
              ['useRemoteGateways', peeringFields.remote,
                'Use remote gateways'],
            ] as const).map(([key, field, label]) => (
              <label key={key}>
                <input type="checkbox"
                  aria-label={`${title}: ${label}`}
                  checked={value[key]}
                  onChange={(e) => s.update(r.id, {
                    [which]: { ...value, [key]: e.target.checked },
                    // Writing halves retires any legacy flat flags.
                    allowVirtualNetworkAccess: undefined,
                    allowForwardedTraffic: undefined,
                    allowGatewayTransit: undefined,
                    useRemoteGateways: undefined,
                  })} />
                {' '}{field.label}
              </label>
            ))}
          </fieldset>
        );
        return (
          <div className="rules">
            <h4>Peering settings (directional)</h4>
            <p className="muted">Azure configures each direction
              separately. Peering is not transitive: spoke A cannot reach
              spoke B through the hub unless routes + forwarding allow
              it. Gateway transit: the VNet with the gateway allows
              transit, the other uses remote gateways.</p>
            <label>Local VNet
              <select value={r.localVnetId ?? ''} aria-label="Local VNet"
                onChange={(e) => s.update(r.id, { localVnetId: e.target.value })}>
                {vnets.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
              </select></label>
            <label>Remote VNet
              <select value={r.remoteVnetId ?? ''} aria-label="Remote VNet"
                onChange={(e) => s.update(r.id, { remoteVnetId: e.target.value })}>
                {vnets.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
              </select></label>
            {r.localVnetId && r.localVnetId === r.remoteVnetId && (
              <p className="err" role="alert">Local and remote VNet are the same —
                add a second VNet and pick it as remote.</p>
            )}
            {half(`${localName} → ${remoteName}`, 'peeringLocal', flags.local)}
            {half(`${remoteName} → ${localName}`, 'peeringRemote', flags.remote)}
          </div>
        );
      })()}
      {r.kind === 'vpnGateway' && (() => {
        const gatewaySubnet = subnets.find((sn) =>
          sn.parentId === r.parentId && sn.name === 'GatewaySubnet');
        return (
          <>
            <label>{skuField.label}
              <select value={r.sku ?? String(skuField.default)}
                aria-label="VPN gateway SKU"
                onChange={(e) => s.update(r.id, { sku: e.target.value })}>
                {(skuField.options ?? []).map((v) =>
                  <option key={v} value={v}>{v}</option>)}
              </select></label>
            <label>Virtual network
              <select value={r.parentId ?? ''} aria-label="VPN gateway VNet"
                onChange={(e) => s.update(r.id, { parentId: e.target.value })}>
                {vnets.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
              </select></label>
            {gatewaySubnet ? (
              <p className="muted">GatewaySubnet {gatewaySubnet.prefix} found
                in this VNet. /27 or larger is recommended; NSGs on it are
                not supported.</p>
            ) : (
              <p className="err" role="alert">⚠ No subnet named exactly
                GatewaySubnet in this VNet. Azure requires one (recommended
                /27 or larger) before a VPN gateway can be created — add a
                subnet and name it GatewaySubnet.</p>
            )}
            <p className="muted">Connect it to a local network gateway with
              a VPN Connection node; the tunnel state there drives the
              simulation.</p>
          </>
        );
      })()}
      {r.kind === 'localNetworkGateway' && (
        <>
          <label>Gateway IP (on-premises VPN device)
            <input value={r.gatewayIp ?? ''} aria-label="Gateway IP"
              onChange={(e) => s.update(r.id, { gatewayIp: e.target.value })} />
          </label>
          <label>On-premises address prefixes (comma-separated CIDRs)
            <input value={(r.addressPrefixes ?? []).join(', ')}
              aria-label="On-premises address prefixes"
              onChange={(e) => s.update(r.id, {
                addressPrefixes: e.target.value.split(',')
                  .map((x) => x.trim()).filter(Boolean),
              })} />
          </label>
          <label>On-premises test host IP (inside a prefix above)
            <input value={r.testHostIp ?? ''} aria-label="On-premises test host IP"
              onChange={(e) => s.update(r.id, { testHostIp: e.target.value })} />
          </label>
          <p className="muted">These prefixes become gateway routes when
            the tunnel is connected; the test host is the endpoint you can
            ping through the tunnel in Test mode.</p>
        </>
      )}
      {r.kind === 'vpnConnection' && (
        <>
          <label>VPN gateway (Azure side)
            <select value={r.vpnGatewayId ?? ''} aria-label="VPN gateway"
              onChange={(e) => s.update(r.id, { vpnGatewayId: e.target.value })}>
              <option value="">(choose a VPN gateway)</option>
              {vpnGateways.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select></label>
          <label>Local network gateway (on-premises side)
            <select value={r.localNetworkGatewayId ?? ''}
              aria-label="Local network gateway"
              onChange={(e) => s.update(r.id,
                { localNetworkGatewayId: e.target.value })}>
              <option value="">(choose a local network gateway)</option>
              {lngs.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select></label>
          <label>{tunnelField.label}
            <select value={r.tunnelState ?? String(tunnelField.default)}
              aria-label="Tunnel state"
              onChange={(e) => s.update(r.id, { tunnelState: e.target.value })}>
              {(tunnelField.options ?? []).map((v) =>
                <option key={v} value={v}>{v}</option>)}
            </select></label>
          <label>
            <input type="checkbox" aria-label="BGP"
              checked={r.bgp ?? Boolean(bgpField.default)}
              onChange={(e) => s.update(r.id, { bgp: e.target.checked })} />
            {' '}{bgpField.label}
          </label>
          <p className="muted">Disconnected tunnel = no hybrid traffic in
            simulation, exactly like a down tunnel. No IPsec crypto is
            modelled.</p>
        </>
      )}
      {r.kind === 'nva' && (
        <>
          <label>Private IP
            <input value={r.privateIp ?? ''} aria-label="NVA private IP"
              onChange={(e) => s.update(r.id, { privateIp: e.target.value })} />
          </label>
          <IpHint ip={r.privateIp ?? ''}
            prefix={subnets.find((sn) => sn.id === r.parentId)?.prefix} />
          <label>Subnet
            <select value={r.parentId ?? ''} aria-label="NVA subnet"
              onChange={(e) => s.update(r.id, { parentId: e.target.value })}>
              {subnets.map((sn) => <option key={sn.id} value={sn.id}>{sn.name}</option>)}
            </select></label>
          <label>
            <input type="checkbox" aria-label="IP forwarding enabled"
              checked={r.forwardingEnabled
                ?? Boolean(forwardingField.default)}
              onChange={(e) => s.update(r.id,
                { forwardingEnabled: e.target.checked })} />
            {' '}{forwardingField.label}
          </label>
          <p className="muted">Point a user-defined route at this
            appliance (next hop VirtualAppliance → {r.privateIp || 'its IP'})
            to send traffic through it. Forwarding off = routed traffic
            drops here in simulation.</p>
        </>
      )}
      <button className="danger" onClick={() => {
        if (!window.confirm(`Delete ${r.name}? You can undo right after.`)) return;
        s.remove(r.id);
      }}>Delete {r.name}</button>
    </div>
  );
}

export default function App() {
  return (
    <ReactFlowProvider>
      <Workspace />
    </ReactFlowProvider>
  );
}
