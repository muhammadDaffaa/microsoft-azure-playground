// Markdown export of the current workspace design. Pure formatting only:
// every value comes from the caller-supplied state snapshot — nothing is
// fetched, computed as an Azure fact, or invented here. Absent data is
// labelled MISSING; money is labelled ESTIMATE (never a commitment).
import type { LabResource, ResourceKind, SimResult } from './types';
import { peeringFlags } from './topology';
import { normalizeNsgProtocol } from './nsgRule';
import { endpointPrefixes, endpointService } from './serviceEndpoints';
import type { CostEstimate, ProjectMeta } from './parity';
import type { MvpValidateResult, ScenarioRunResult } from './labs';

/** Latest lab outcome held in workspace state (either lab family). */
export type LatestLabResult =
  | { kind: 'mvp'; title: string; result: MvpValidateResult }
  | { kind: 'scenario'; title: string; result: ScenarioRunResult };

export interface MarkdownExportInput {
  projectName: string;
  /** Saved project id, when the design is a saved project. */
  projectId?: number | null;
  resources: LabResource[];
  meta: ProjectMeta;
  /** Export timestamp (injected so the formatter stays pure/testable). */
  generatedAt: Date;
  /** Cost estimate already present in state, if the user ran one. */
  cost?: { estimate: CostEstimate; unpriced: number; stale?: boolean } | null;
  /** Latest simulation already present in state, if the user ran one. */
  simulation?: { result: SimResult; stale?: boolean } | null;
  /** Latest lab result already present in state, if the user ran one. */
  lab?: LatestLabResult | null;
}

const KIND_LABEL: Record<ResourceKind, string> = {
  vnet: 'Virtual Network',
  subnet: 'Subnet',
  vm: 'Virtual Machine (NIC)',
  managedDisk: 'Managed Disk',
  nsg: 'Network Security Group',
  routeTable: 'Route Table',
  peering: 'Virtual Network Peering',
  vpnGateway: 'VPN Gateway',
  localNetworkGateway: 'Local Network Gateway',
  vpnConnection: 'VPN Connection',
  nva: 'Network Virtual Appliance (NVA)',
};

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** `23 Dec 2026, 09:24 UTC` — UTC so the stamp is unambiguous anywhere. */
export function formatGeneratedAt(d: Date): string {
  const dd = String(d.getUTCDate()).padStart(2, '0');
  const hh = String(d.getUTCHours()).padStart(2, '0');
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  return `${dd} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${hh}:${mm} UTC`;
}

/** Download filename: `<project-slug>-YYYYMMDD.md` (UTC date). */
export function markdownFilename(projectName: string, generatedAt: Date): string {
  const slug = projectName.trim().toLowerCase()
    .replace(/[^\w]+/g, '-').replace(/^-+|-+$/g, '') || 'azure-playground-design';
  const ymd = [
    generatedAt.getUTCFullYear(),
    String(generatedAt.getUTCMonth() + 1).padStart(2, '0'),
    String(generatedAt.getUTCDate()).padStart(2, '0'),
  ].join('');
  return `${slug}-${ymd}.md`;
}

/** Escape a value for a Markdown table cell / inline text. */
function cell(v: unknown): string {
  return String(v ?? '')
    .replace(/\s+/g, ' ')
    .replace(/\\/g, '\\\\')
    .replace(/\|/g, '\\|')
    .replace(/`/g, '\\`')
    .trim();
}
/** Inline code; backticks/newlines in ids are stripped, never emitted raw. */
function code(v: unknown): string {
  return `\`${String(v ?? '').replace(/[`\s]+/g, ' ').trim()}\``;
}
/** Present value or the honest MISSING label (empty string counts absent). */
function orMissing(v: unknown): string {
  const s = v == null ? '' : String(v).trim();
  return s ? cell(s) : 'MISSING';
}
function money(n: number, currency: string): string {
  return `${currency} ${n.toFixed(2)}`;
}

function configHighlights(r: LabResource, byId: Map<string, LabResource>): string {
  const nsg = r.nsgId ? byId.get(r.nsgId) : undefined;
  const nsgText = r.nsgId
    ? `NSG ${cell(nsg?.name ?? r.nsgId)} (${code(r.nsgId)})`
    : 'no NSG associated';
  switch (r.kind) {
    case 'vnet':
      return `address space ${orMissing(r.addressSpace)}`;
    case 'subnet': {
      const rt = r.routeTableId ? byId.get(r.routeTableId) : undefined;
      const rtText = r.routeTableId
        ? `route table ${cell(rt?.name ?? r.routeTableId)} (${code(r.routeTableId)})`
        : 'no route table associated';
      const endpoints = (r.serviceEndpoints ?? []).map((e) => {
        const prefixes = endpointPrefixes(e);
        return `${cell(endpointService(e))}` +
          (prefixes.length
            ? ` (modelled prefixes ${prefixes.map(cell).join(', ')})`
            : ' (no modelled prefixes)');
      });
      return `prefix ${orMissing(r.prefix)}; ${nsgText}; ${rtText}; ` +
        `service endpoints: ${endpoints.length ? endpoints.join('; ') : 'none'}`;
    }
    case 'vm': {
      const disks = (r.dataDisks ?? []).map((d) => {
        const disk = byId.get(d.diskId);
        return `${cell(disk?.name ?? d.diskId)} (${code(d.diskId)}, ` +
          `LUN ${d.lun}, host caching ${cell(d.hostCaching)})`;
      });
      return `private IP ${orMissing(r.privateIp)}; ${nsgText}; ` +
        `OS disk ${orMissing(r.osDiskType)} ${r.osDiskSizeGb ?? 'MISSING'} GB; ` +
        `data disks: ${disks.length ? disks.join('; ') : 'none attached'}`;
    }
    case 'managedDisk': {
      const owner = [...byId.values()].find((x) =>
        x.dataDisks?.some((d) => d.diskId === r.id));
      const att = owner?.dataDisks?.find((d) => d.diskId === r.id);
      return `type ${orMissing(r.diskType)}; size ${r.sizeGb ?? 'MISSING'} GB; ` +
        (owner && att
          ? `attached to ${cell(owner.name)} (${code(owner.id)}), ` +
            `LUN ${att.lun}, host caching ${cell(att.hostCaching)}`
          : 'not attached to any VM');
    }
    case 'nsg': {
      const rules = r.rules ?? [];
      if (!rules.length) return '0 custom rule(s)';
      const listed = rules.map((rule) =>
        `${cell(rule.name)} (priority ${rule.priority}, ${rule.direction}, ` +
        `${rule.access}, ${cell(normalizeNsgProtocol(rule.protocol))}, ${cell(rule.source)}:` +
        `${cell(rule.source_port)} → ${cell(rule.destination)}:` +
        `${cell(rule.destination_port)})`).join('; ');
      return `${rules.length} custom rule(s): ${listed}`;
    }
    case 'routeTable': {
      const routes = r.routes ?? [];
      const listed = routes.map((route) =>
        `${cell(route.name)} (${cell(route.prefix)} → ${cell(route.next_hop_type)}` +
        `${route.next_hop_ip ? ` ${cell(route.next_hop_ip)}` : ''})`).join('; ');
      return `${routes.length} user-defined route(s)` +
        `${listed ? `: ${listed}` : ''}; propagate gateway routes ` +
        `${r.propagateGatewayRoutes === false ? 'off' : 'on'}`;
    }
    case 'peering': {
      const local = r.localVnetId ? byId.get(r.localVnetId) : undefined;
      const remote = r.remoteVnetId ? byId.get(r.remoteVnetId) : undefined;
      const flags = peeringFlags(r);
      const half = (f: typeof flags.local) =>
        `access ${f.allowVirtualNetworkAccess ? 'on' : 'off'}, ` +
        `forwarded ${f.allowForwardedTraffic ? 'on' : 'off'}, ` +
        `gateway transit ${f.allowGatewayTransit ? 'on' : 'off'}, ` +
        `use remote gateways ${f.useRemoteGateways ? 'on' : 'off'}`;
      return `${cell(local?.name ?? r.localVnetId ?? 'MISSING')} ⇄ ` +
        `${cell(remote?.name ?? r.remoteVnetId ?? 'MISSING')}; ` +
        `local→remote: ${half(flags.local)}; ` +
        `remote→local: ${half(flags.remote)}`;
    }
    case 'vpnGateway': {
      const vnet = r.parentId ? byId.get(r.parentId) : undefined;
      const hasGatewaySubnet = [...byId.values()].some((x) =>
        x.kind === 'subnet' && x.parentId === r.parentId
        && x.name === 'GatewaySubnet');
      return `SKU ${orMissing(r.sku)}; VNet ` +
        `${cell(vnet?.name ?? r.parentId ?? 'MISSING')}; GatewaySubnet ` +
        `${hasGatewaySubnet ? 'present' : 'MISSING (Azure requires a subnet named exactly GatewaySubnet, /27 or larger recommended)'}`;
    }
    case 'localNetworkGateway':
      return `gateway IP ${orMissing(r.gatewayIp)}; on-premises ` +
        `prefixes ${(r.addressPrefixes ?? []).length
          ? (r.addressPrefixes ?? []).map(cell).join(', ') : 'MISSING'}; ` +
        `test host ${orMissing(r.testHostIp)}`;
    case 'vpnConnection': {
      const gw = r.vpnGatewayId ? byId.get(r.vpnGatewayId) : undefined;
      const lng = r.localNetworkGatewayId
        ? byId.get(r.localNetworkGatewayId) : undefined;
      return `${cell(gw?.name ?? r.vpnGatewayId ?? 'MISSING')} ⇄ ` +
        `${cell(lng?.name ?? r.localNetworkGatewayId ?? 'MISSING')}; ` +
        `tunnel ${orMissing(r.tunnelState ?? 'connected')}; ` +
        `BGP ${r.bgp ? 'on' : 'off'}`;
    }
    case 'nva':
      return `private IP ${orMissing(r.privateIp)}; IP forwarding ` +
        `${r.forwardingEnabled === false ? 'off' : 'on'}`;
  }
}

function hierarchySection(meta: ProjectMeta): string[] {
  const { hierarchy: h, setup } = meta;
  const mg = h.management_groups.find((m) => m.id === setup.management_group_id);
  const sub = h.subscriptions.find((x) => x.id === setup.subscription_id);
  const rg = h.resource_groups.find((x) => x.id === setup.resource_group_id);
  const lines = [
    '## Hierarchy & setup',
    '',
    `- Selected management group: ${mg ? `${cell(mg.name)} (${code(mg.id)})` : `MISSING (${code(setup.management_group_id)} not in hierarchy)`}`,
    `- Selected subscription: ${sub ? `${cell(sub.name)} (${code(sub.id)})` : `MISSING (${code(setup.subscription_id)} not in hierarchy)`}`,
    `- Selected resource group: ${rg ? `${cell(rg.name)} (${code(rg.id)}), region ${code(rg.region_id)}` : `MISSING (${code(setup.resource_group_id)} not in hierarchy)`}`,
    `- Azure WAF (AWAF) mode: ${cell(setup.awaf_mode)}`,
    `- Region A (primary): ${code(meta.regionA)}`,
    `- Region B (secondary): ${code(meta.regionB)}`,
    '',
    '### Management groups',
    '',
    '| Name | ID | Parent |',
    '| --- | --- | --- |',
    ...h.management_groups.map((m) =>
      `| ${cell(m.name)} | ${code(m.id)} | ${m.parent_id ? code(m.parent_id) : '— (root)'} |`),
    '',
    '### Subscriptions',
    '',
    '| Name | ID | Management group |',
    '| --- | --- | --- |',
    ...h.subscriptions.map((x) =>
      `| ${cell(x.name)} | ${code(x.id)} | ${code(x.management_group_id)} |`),
    '',
    '### Resource groups',
    '',
    '| Name | ID | Subscription | Region |',
    '| --- | --- | --- | --- |',
    ...h.resource_groups.map((x) =>
      `| ${cell(x.name)} | ${code(x.id)} | ${code(x.subscription_id)} | ${code(x.region_id)} |`),
  ];
  return lines;
}

function resourcesSection(resources: LabResource[]): string[] {
  const byId = new Map(resources.map((r) => [r.id, r]));
  const lines = ['## Resources', ''];
  if (!resources.length) {
    lines.push('No resources in the current design (0).');
    return lines;
  }
  lines.push(
    `${resources.length} resource(s).`,
    '',
    '| Type | Name | ID | Parent | Config highlights |',
    '| --- | --- | --- | --- | --- |',
  );
  for (const r of resources) {
    const parent = r.parentId ? byId.get(r.parentId) : undefined;
    const parentText = !r.parentId
      ? '—'
      : parent
        ? `${cell(parent.name)} (${code(parent.id)})`
        : `MISSING (${code(r.parentId)} not in design)`;
    lines.push(
      `| ${KIND_LABEL[r.kind]} | ${cell(r.name)} | ${code(r.id)} | ${parentText} | ${configHighlights(r, byId)} |`,
    );
  }
  return lines;
}

function connectionsSection(resources: LabResource[]): string[] {
  const byId = new Map(resources.map((r) => [r.id, r]));
  const label = (id: string) => {
    const r = byId.get(id);
    return r ? `${cell(r.name)} (${code(r.id)})` : `MISSING (${code(id)} not in design)`;
  };
  const rows: string[] = [];
  for (const r of resources) {
    // Containment is semantic for subnet->VNet and VM->subnet; an NSG's
    // parent is canvas nesting only (its association is the nsgId row).
    if (r.parentId && (r.kind === 'subnet' || r.kind === 'vm')) {
      rows.push(`- ${label(r.id)} is contained in ${label(r.parentId)}`);
    }
    if (r.nsgId) {
      rows.push(`- ${label(r.id)} is associated with NSG ${label(r.nsgId)}`);
    }
  }
  return [
    '## Connections',
    '',
    ...(rows.length
      ? rows
      : ['MISSING — no containment or NSG-association connections in the current design.']),
    '',
    'Note: the workspace records no other explicit connection objects ' +
    '(values the design does not carry are labelled MISSING, never invented).',
  ];
}

function costSection(cost: MarkdownExportInput['cost']): string[] {
  const lines = ['## Cost estimate', ''];
  if (!cost) {
    lines.push(
      'MISSING — no cost estimate has been run for this design in the ' +
      'current session, so no figure is reported.',
    );
    return lines;
  }
  const e = cost.estimate;
  lines.push(
    `**ESTIMATE ${money(e.monthly_total, e.currency)}/month** ` +
    `(label: ${cell(e.label)}; region ${code(e.region)}; ` +
    `${e.priced_nodes}/${e.total_nodes} node(s) priced` +
    `${cost.unpriced ? `; ${cost.unpriced} subnet/NSG node(s) unpriced` : ''}` +
    `${e.complete ? '' : '; incomplete — not every node is priced'}). ` +
    'This is an ESTIMATE, not a commitment or quote.',
  );
  if (cost.stale) {
    lines.push(
      '',
      '**STALE** — the design or Region A changed after this estimate was ' +
      'run; re-run the estimate before relying on it.',
    );
  }
  if (e.lines.length) {
    lines.push('', '| Service | Qty | Monthly | Notes |', '| --- | --- | --- | --- |');
    for (const l of e.lines) {
      const notes = [l.note, l.assumption, l.sku ? `SKU ${l.sku}` : '',
        l.meter ? `meter ${l.meter}` : '',
        l.meter_region ? `meter region ${l.meter_region}` : '',
        l.status ? `status ${l.status}` : '']
        .filter(Boolean).map((n) => cell(n)).join('; ') || '—';
      lines.push(
        `| ${cell(l.name)} (${code(l.service)}) | ${l.qty} | ` +
        `${l.monthly != null ? `${money(l.monthly, e.currency)}/month` : 'MISSING'} | ${notes} |`,
      );
    }
  }
  lines.push(
    '',
    `- Basis: ${orMissing(e.basis)}`,
    `- Excluded: ${orMissing(e.excluded)}`,
    `- Source: ${orMissing(e.source)}${e.source_url ? ` (${cell(e.source_url)})` : ''}`,
    `- Prices fetched: ${e.fetched_at ? cell(e.fetched_at) : 'MISSING'}` +
    `${e.stale_cache ? ' (stale cache)' : ''}`,
  );
  return lines;
}

function simulationSection(sim: MarkdownExportInput['simulation']): string[] {
  const lines = ['## Latest simulation', ''];
  if (!sim) {
    lines.push('MISSING — no simulation has been run in the current session.');
    return lines;
  }
  const r = sim.result;
  lines.push(
    `- Outcome: **${cell(r.outcome)}**${sim.stale ? ' (**STALE** — design edited since this run; re-run to refresh)' : ''}`,
    `- Explanation: ${orMissing(r.explanation)}`,
    `- Run ID: ${r.run_id != null ? r.run_id : 'MISSING'}`,
    `- Engine version: ${orMissing(r.engine_version)}`,
    `- Snapshot hash: ${r.snapshot_hash ? code(r.snapshot_hash) : 'MISSING'}`,
  );
  if (r.events.length) {
    lines.push('', 'Events:', '');
    r.events.forEach((e, i) => {
      const route = [e.from_resource, e.to_resource].filter(Boolean).length
        ? ` ${e.from_resource ?? '?'} → ${e.to_resource ?? '?'}`
        : '';
      lines.push(
        `${i + 1}. ${cell(e.kind)}${e.decision ? ` — ${cell(e.decision)}` : ''}${route}` +
        `${e.explanation ? `: ${cell(e.explanation)}` : ''}`,
      );
    });
  } else {
    lines.push('', 'Events: MISSING — the recorded result carries no events.');
  }
  return lines;
}

function labSection(lab: MarkdownExportInput['lab']): string[] {
  const lines = ['## Latest lab result', ''];
  if (!lab) {
    lines.push('MISSING — no lab has been run in the current session.');
    return lines;
  }
  if (lab.kind === 'mvp') {
    const r = lab.result;
    lines.push(
      `- Lab: ${cell(lab.title)} (${code(r.lab_id)})`,
      `- Result: **${r.passed ? 'Passed' : 'Not yet passed'}** — ${r.score}/${r.max_score} pts`,
      `- Simulation outcome: ${cell(r.simulation.outcome)}` +
      `${r.simulation.explanation ? ` — ${cell(r.simulation.explanation)}` : ''}`,
      `- Run ID: ${r.run_id != null ? r.run_id : 'MISSING'}`,
      `- Engine version: ${orMissing(r.engine_version)}`,
      `- Snapshot hash: ${r.snapshot_hash ? code(r.snapshot_hash) : 'MISSING'}`,
    );
    if (r.checks.length) {
      lines.push('', 'Checks:', '');
      for (const c of r.checks) {
        lines.push(
          `- ${c.passed ? '✓' : '✗'} ${cell(c.label)} (${c.points} pts)` +
          `${c.detail ? ` — ${cell(c.detail)}` : ''}`,
        );
      }
    }
  } else {
    const r = lab.result;
    lines.push(
      `- Lab: ${cell(lab.title)} (${code(r.scenario_id)})`,
      `- Outcome: **${cell(r.outcome_key)}**`,
      `- Run ID: ${r.run_id != null ? r.run_id : 'MISSING'}`,
    );
    if (r.grading) {
      lines.push(
        `- Prediction: ${r.grading.correct ? 'correct' : 'wrong'} ` +
        `(predicted ${cell(r.grading.prediction)}, expected ${cell(r.grading.expected)})` +
        `${r.grading.weak_area ? `; weak area: ${cell(r.grading.weak_area)}` : ''}`,
      );
      if (r.grading.explanation) lines.push(`- Explanation: ${cell(r.grading.explanation)}`);
      if (r.grading.source_url) lines.push(`- Source: ${cell(r.grading.source_url)}`);
    } else {
      lines.push('- Prediction grading: MISSING — none recorded for this run.');
    }
    if (r.log.length) {
      lines.push('', 'Log:', '');
      for (const entry of r.log) lines.push(`${entry.step}. ${cell(entry.message)}`);
    }
  }
  return lines;
}

/** Render the current design as a standalone Markdown summary. */
export function designToMarkdown(input: MarkdownExportInput): string {
  const name = input.projectName.trim() || 'Untitled design';
  const sections: string[][] = [
    [
      `# ${cell(name)}`,
      '',
      `- Generated: ${formatGeneratedAt(input.generatedAt)}`,
      `- Project: ${input.projectId != null ? `saved project #${input.projectId}` : 'unsaved design (no saved project id)'}`,
      '- Source: Azure Playground workspace state at export time ' +
      '(independent lab — not Microsoft, not a deployed Azure environment).',
      '- Labels: ESTIMATE = estimated figure, not a commitment; ' +
      'MISSING = not present in workspace state, never filled in.',
    ],
    hierarchySection(input.meta),
    resourcesSection(input.resources),
    connectionsSection(input.resources),
    costSection(input.cost),
    simulationSection(input.simulation),
    labSection(input.lab),
  ];
  return `${sections.map((s) => s.join('\n')).join('\n\n')}\n`;
}
