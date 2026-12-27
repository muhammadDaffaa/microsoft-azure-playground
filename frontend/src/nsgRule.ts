// Augmented NSG rule fields (M3): source/destination prefixes and
// source/destination ports are comma-separated lists in one rule
// (Microsoft Learn "Create network security group rules", checked
// 27 Dec 2026). Plain client-side mirror of backend simcore validation
// so the editor can warn inline; the backend stays the authority.
import type { NsgRule } from './types';

export const NSG_SERVICE_TAGS = ['VirtualNetwork', 'Internet', 'AzureLoadBalancer'];

/** Comma-list field -> trimmed elements (empties kept for validation). */
export function splitNsgList(value: string): string[] {
  return String(value ?? '').split(',').map((p) => p.trim());
}

/** Protocol "Any" (any case) is the augmented-rule spelling of "*". */
export function normalizeNsgProtocol(value: string): string {
  const proto = String(value ?? '').trim().toLowerCase();
  return proto === 'any' ? '*' : proto;
}

function isIpv4(value: string): boolean {
  const parts = value.split('.');
  return parts.length === 4
    && parts.every((p) => /^\d{1,3}$/.test(p) && Number(p) <= 255);
}

function isIp(value: string): boolean {
  if (isIpv4(value)) return true;
  // IPv6 (full/compressed, optional embedded IPv4): hex groups + colons.
  return value.includes(':') && /^[0-9a-fA-F:.]+$/.test(value)
    && value.split(':').every((g) => g === '' || /^[0-9a-fA-F]{1,4}$/.test(g)
      || isIpv4(g));
}

function isPrefix(value: string): boolean {
  const [addr, len, ...rest] = value.split('/');
  if (rest.length > 0) return false;
  if (len === undefined) return isIp(addr);
  if (!isIp(addr) || !/^\d{1,3}$/.test(len)) return false;
  return Number(len) <= (addr.includes(':') ? 128 : 32);
}

function endpointError(label: string, value: string): string | null {
  const parts = splitNsgList(value);
  if (parts.some((p) => !p)) {
    return `${label}: empty entry — use comma-separated IPs, CIDRs, *, or one service tag.`;
  }
  const tags = parts.filter((p) => NSG_SERVICE_TAGS.includes(p));
  if (tags.length > 1) {
    return `${label}: multiple service tags (${tags.join(', ')}) — only one service tag per field.`;
  }
  if (tags.length === 1 && parts.length > 1) {
    return `${label}: service tag ${tags[0]} must be the only entry in its field.`;
  }
  const bad = parts.find((p) => p !== '*' && !NSG_SERVICE_TAGS.includes(p) && !isPrefix(p));
  return bad
    ? `${label}: "${bad}" is not an IP, CIDR, *, or service tag.`
    : null;
}

function portError(label: string, value: string): string | null {
  for (const part of splitNsgList(value)) {
    if (part === '*') continue;
    if (!part) {
      return `${label}: empty entry — use comma-separated ports, ranges (e.g. 8080-8090), or *.`;
    }
    const range = part.match(/^(\d+)-(\d+)$/);
    if (range) {
      const [lo, hi] = [Number(range[1]), Number(range[2])];
      if (lo > hi || hi > 65535) return `${label}: range "${part}" is outside 0-65535 or reversed.`;
    } else if (!/^\d+$/.test(part) || Number(part) > 65535) {
      return `${label}: "${part}" is not a port, range, or *.`;
    }
  }
  return null;
}

/** Plain-English problems with one rule; empty = looks valid. */
export function nsgRuleErrors(rule: NsgRule): string[] {
  const errors: string[] = [];
  if (!['tcp', 'udp', 'icmp', '*'].includes(normalizeNsgProtocol(rule.protocol))) {
    errors.push('Protocol: use tcp, udp, icmp, * or Any.');
  }
  for (const [label, value] of [
    ['Source', rule.source], ['Destination', rule.destination],
  ] as const) {
    const err = endpointError(label, value);
    if (err) errors.push(err);
  }
  for (const [label, value] of [
    ['Source port', rule.source_port], ['Destination port', rule.destination_port],
  ] as const) {
    const err = portError(label, value);
    if (err) errors.push(err);
  }
  return errors;
}

export const NSG_AUGMENTED_HINT =
  'Augmented rule: combine values with commas — e.g. Source '
  + '10.0.1.0/24,10.0.3.0/24 and Destination port 80,443,8080-8090. '
  + 'A service tag (VirtualNetwork, Internet, AzureLoadBalancer) must be '
  + 'the only entry in its field; protocol Any means *.';
