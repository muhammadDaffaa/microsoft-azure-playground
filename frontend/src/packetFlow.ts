/** Packet Flow v2 presentation helpers (P0, NetLab pattern spec 30 Dec 2026).
 *
 * Pure functions over existing SimResult events only. No simulation logic:
 * if a field is not in the event payload, it is not derived or displayed.
 */
import type { SimEvent, SimResult } from './types';

export type PhaseId =
  | 'dns' | 'nsg-outbound' | 'route' | 'firewall' | 'nsg-inbound'
  | 'endpoint' | 'reply';

export interface Phase {
  id: PhaseId;
  label: string;
  firstIndex: number;
  indices: number[];
  status: 'pass' | 'fail' | 'unknown';
}

const PHASE_ORDER: { id: PhaseId; label: string }[] = [
  { id: 'dns', label: 'DNS' },
  { id: 'nsg-outbound', label: 'NSG out' },
  { id: 'route', label: 'Route' },
  { id: 'firewall', label: 'Firewall' },
  { id: 'nsg-inbound', label: 'NSG in' },
  { id: 'endpoint', label: 'Endpoint' },
  { id: 'reply', label: 'Reply' },
];

const FAIL_DECISIONS = new Set([
  'deny', 'denied', 'no-route', 'dns-failure', 'dropped', 'timeout',
  'invalid-configuration', 'destination-unavailable',
]);

function eventPhase(event: SimEvent, replying: boolean): PhaseId {
  if (replying || event.kind === 'stateful-return') return 'reply';
  switch (event.kind) {
    case 'dns':
      return 'dns';
    case 'nsg-evaluation': {
      const scope = String(event.evaluated?.scope ?? '');
      return scope === 'inbound' ? 'nsg-inbound' : 'nsg-outbound';
    }
    case 'route-selection':
    case 'tunnel':
      return 'route';
    case 'firewall-evaluation':
      return 'firewall';
    case 'hop':
      return 'route';
    default:
      // outcome, validation, and anything unrecognised land at the endpoint.
      return 'endpoint';
  }
}

/** Plain-language label for one event kind (no internal jargon in UI). */
export function stepLabel(event: SimEvent): string {
  switch (event.kind) {
    case 'dns': return 'Name lookup (DNS)';
    case 'nsg-evaluation': return 'Security group check';
    case 'route-selection': return 'Route chosen';
    case 'firewall-evaluation': return 'Firewall check';
    case 'hop': return 'Packet moves';
    case 'tunnel': return 'Through the tunnel';
    case 'stateful-return': return 'Reply allowed back';
    case 'outcome': return 'Result';
    default: return 'Step';
  }
}

/** Group events into ordered phases present in this run. */
export function derivePhases(events: SimEvent[]): Phase[] {
  const byId = new Map<PhaseId, Phase>();
  let replying = false;
  events.forEach((event, index) => {
    const id = eventPhase(event, replying);
    if (event.kind === 'stateful-return') replying = true;
    let phase = byId.get(id);
    if (!phase) {
      phase = {
        id,
        label: PHASE_ORDER.find((p) => p.id === id)?.label ?? id,
        firstIndex: index,
        indices: [],
        status: 'pass',
      };
      byId.set(id, phase);
    }
    phase.indices.push(index);
    const decision = String(event.decision ?? '');
    if (FAIL_DECISIONS.has(decision) || event.resulting_state === 'dropped') {
      phase.status = 'fail';
    } else if (decision === 'indeterminate' && phase.status === 'pass') {
      phase.status = 'unknown';
    }
  });
  return PHASE_ORDER.filter((p) => byId.has(p.id)).map((p) => byId.get(p.id)!);
}

export interface PacketField {
  key: string;
  label: string;
  value: string;
  previous: string | null;
  changed: boolean;
}

const PACKET_LABELS: Record<string, string> = {
  protocol: 'Protocol',
  src_ip: 'Source IP',
  dst_ip: 'Destination IP',
  src_port: 'Source port',
  dst_port: 'Destination port',
  src_asg_ids: 'Source ASGs',
  dst_asg_ids: 'Destination ASGs',
};

function formatValue(value: unknown): string {
  if (value == null) return '—';
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  return String(value);
}

/** Packet fields for one event, diffed against the previous event's packet. */
export function packetDiff(
  events: SimEvent[], index: number,
): PacketField[] {
  const packet = events[index]?.packet;
  if (!packet) return [];
  let previous: Record<string, unknown> | null = null;
  for (let i = index - 1; i >= 0; i -= 1) {
    if (events[i].packet) { previous = events[i].packet!; break; }
  }
  return Object.entries(packet).map(([key, value]) => {
    const formatted = formatValue(value);
    const prev = previous && key in previous
      ? formatValue(previous[key]) : null;
    return {
      key,
      label: PACKET_LABELS[key] ?? key,
      value: formatted,
      previous: prev,
      changed: prev !== null && prev !== formatted,
    };
  });
}

export interface DecisionCard {
  title: string;
  lines: string[];
}

/** Human decision cards from one event's `evaluated` payload, if present. */
export function decisionCards(event: SimEvent | null): DecisionCard[] {
  const ev = event?.evaluated;
  if (!event || !ev) return [];
  const cards: DecisionCard[] = [];

  const route = (ev.route ?? null) as Record<string, unknown> | null;
  if (route) {
    const lines = [
      `Matched prefix ${formatValue(route.prefix)}`,
      `Next hop ${formatValue(route.next_hop_type)}`
        + (route.next_hop_ip ? ` (${formatValue(route.next_hop_ip)})` : ''),
    ];
    if (route.source) lines.push(`Route source ${formatValue(route.source)}`);
    if (Array.isArray(ev.candidates)) {
      lines.push(`${ev.candidates.length} candidate route(s) considered`);
    }
    cards.push({ title: 'Routing decision', lines });
  }

  const trace = Array.isArray(ev.trace)
    ? (ev.trace as Record<string, unknown>[]) : null;
  if (trace) {
    const isFirewall = event.kind === 'firewall-evaluation';
    for (const entry of trace) {
      const rule = (entry.rule ?? null) as Record<string, unknown> | string | null;
      const ruleName = typeof rule === 'string'
        ? rule : rule?.name ? String(rule.name) : null;
      const priority = typeof rule === 'object' && rule?.priority != null
        ? rule.priority : entry.priority;
      const scope = entry.scope ? String(entry.scope) : String(ev.scope ?? '');
      const lines = [
        `Decision ${formatValue(entry.decision ?? event.decision)}`,
      ];
      if (ruleName) {
        lines.push(`Rule ${ruleName}`
          + (priority != null ? ` (priority ${formatValue(priority)})` : ''));
      } else {
        lines.push(isFirewall ? 'No matching firewall rule' : 'No NSG attached');
      }
      if (scope) lines.push(`Scope ${scope}`);
      cards.push({
        title: isFirewall ? 'Firewall decision' : 'NSG decision',
        lines,
      });
    }
  }

  if (typeof ev.connection === 'string') {
    cards.push({
      title: 'Tunnel decision',
      lines: ['Packet enters the VPN tunnel toward Azure'],
    });
  }
  return cards;
}

export interface Verdict {
  ok: boolean;
  headline: string;
  cause: string;
  /** Resource id where the packet stopped, when identifiable from events. */
  stopResourceId: string | null;
  stopIndex: number;
}

/** Plain-language verdict: outcome + stop point + cause from the result. */
export function deriveVerdict(result: SimResult): Verdict {
  const ok = result.outcome === 'delivered';
  const headline = ok
    ? 'Allowed'
    : result.outcome === 'indeterminate'
      ? 'Not modelled yet'
      : 'Blocked';
  // Stop point: the last event that dropped/denied, else the outcome event's
  // origin, else the final event's target. Only ids present in events.
  let stopIndex = result.events.length - 1;
  for (let i = result.events.length - 1; i >= 0; i -= 1) {
    const e = result.events[i];
    if (e.kind !== 'outcome'
      && (FAIL_DECISIONS.has(String(e.decision ?? ''))
        || e.resulting_state === 'dropped')) {
      stopIndex = i;
      break;
    }
  }
  const stop = result.events[stopIndex];
  const stopResourceId = ok
    ? (stop?.to_resource ?? null)
    : (stop?.to_resource ?? stop?.from_resource ?? null);
  return {
    ok,
    headline,
    cause: result.explanation,
    stopResourceId,
    stopIndex,
  };
}
