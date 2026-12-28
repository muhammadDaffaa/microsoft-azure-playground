import type { LabResource, ResourceKind, SimEvent } from './types';
import type { ProjectMeta } from './parity';

// Phase 3 UX sync (28 Dec 2026): pure derivations that keep the
// simulation playhead, the canvas highlight, the event timeline and
// the hierarchy breadcrumb reading from the same state. No Azure rules
// live here — events stay server-computed; this only maps an event to
// the canvas nodes it touches and a selection to its breadcrumb.

const KIND_LABEL: Record<ResourceKind, string> = {
  vnet: 'Virtual network',
  subnet: 'Subnet',
  vm: 'Virtual machine',
  managedDisk: 'Managed disk',
  nsg: 'Network security group',
  routeTable: 'Route table',
  peering: 'VNet peering',
  vpnGateway: 'VPN gateway',
  localNetworkGateway: 'Local network gateway',
  vpnConnection: 'VPN connection',
  nva: 'Network virtual appliance',
};

/** Containment chain root -> ... -> resource (canvas parentId links).
 *  Cycle-safe: a malformed parent loop stops instead of spinning. */
export function containmentChain(
  resources: LabResource[], id: string | null | undefined,
): LabResource[] {
  const byId = new Map(resources.map((r) => [r.id, r]));
  const chain: LabResource[] = [];
  const seen = new Set<string>();
  let cur = id ? byId.get(id) : undefined;
  while (cur && !seen.has(cur.id)) {
    seen.add(cur.id);
    chain.unshift(cur);
    cur = cur.parentId ? byId.get(cur.parentId) : undefined;
  }
  return chain;
}

/** Nodes the current hop directly touches (event from/to that exist
 *  on the canvas; unknown ids are dropped, never invented). */
export function directHopIds(
  resources: LabResource[], event: SimEvent | null | undefined,
): Set<string> {
  const ids = new Set(resources.map((r) => r.id));
  return new Set(
    [event?.from_resource, event?.to_resource]
      .filter((x): x is string => !!x && ids.has(x)),
  );
}

/** Every node to highlight for the current hop: the direct from/to
 *  nodes, their containment ancestors (subnet/VNet boxes light up so
 *  the hop is findable on a phone), and — for NSG / route hops — the
 *  NSG / route table associated with a touched subnet, since that is
 *  the resource whose rules the hop evaluated. */
export function activeHopIds(
  resources: LabResource[], event: SimEvent | null | undefined,
): Set<string> {
  const active = new Set<string>();
  if (!event) return active;
  for (const id of directHopIds(resources, event)) {
    for (const r of containmentChain(resources, id)) active.add(r.id);
  }
  const kind = event.kind.toLowerCase();
  for (const r of resources) {
    if (!active.has(r.id) || r.kind !== 'subnet') continue;
    if (kind.includes('nsg') && r.nsgId) active.add(r.nsgId);
    if (kind.includes('route') && r.routeTableId) active.add(r.routeTableId);
  }
  return active;
}

export interface BreadcrumbSegment {
  kind: string;
  label: string;
  /** True for the final segment (the selected resource, or the RG
   *  when nothing is selected): rendered aria-current. */
  current: boolean;
}

/** Labelled hierarchy breadcrumb: management group -> subscription ->
 *  resource group -> region, then the selected resource's canvas
 *  containment chain. Missing links are omitted, never guessed.
 *  `regionLabel` lets callers with the region catalogue show the
 *  display name; otherwise the region id is shown as-is. */
export function hierarchySegments(
  meta: ProjectMeta,
  resources: LabResource[],
  selectedId: string | null | undefined,
  regionLabel?: string,
  includeContainment = true,
): BreadcrumbSegment[] {
  const { hierarchy, setup } = meta;
  const mg = hierarchy.management_groups
    .find((m) => m.id === setup.management_group_id);
  const sub = hierarchy.subscriptions
    .find((x) => x.id === setup.subscription_id);
  const rg = hierarchy.resource_groups
    .find((x) => x.id === setup.resource_group_id);
  const segments: BreadcrumbSegment[] = [];
  if (mg) segments.push({ kind: 'Management group', label: mg.name, current: false });
  if (sub) segments.push({ kind: 'Subscription', label: sub.name, current: false });
  if (rg) segments.push({ kind: 'Resource group', label: rg.name, current: false });
  const region = regionLabel ?? rg?.region_id ?? meta.regionA;
  if (region) segments.push({ kind: 'Region', label: region, current: false });
  if (includeContainment) {
    for (const r of containmentChain(resources, selectedId)) {
      segments.push({ kind: KIND_LABEL[r.kind], label: r.name, current: false });
    }
  }
  if (segments.length) segments[segments.length - 1].current = true;
  return segments;
}

/** Plain-English playhead position for the live region + timeline:
 *  "Hop 3 of 9: nsg-evaluation — vm-web → sn-app". Resource ids that
 *  are not on the canvas are shown as the server named them. */
export function hopLabel(
  resources: LabResource[],
  event: SimEvent | null | undefined,
  index: number,
  total: number,
): string {
  if (!event || index < 0 || total <= 0) return 'No hop selected';
  const name = (id?: string | null) =>
    (id ? resources.find((r) => r.id === id)?.name ?? id : '');
  const from = name(event.from_resource);
  const to = name(event.to_resource);
  const path = from && to ? ` — ${from} → ${to}` : from || to ? ` — ${from || to}` : '';
  return `Hop ${index + 1} of ${total}: ${event.kind}${path}`;
}
