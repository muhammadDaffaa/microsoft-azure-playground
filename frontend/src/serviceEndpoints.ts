import type { ServiceEndpointEntry } from './types';

// Pure helpers for the subnet service-endpoint editor. The supported
// Microsoft.* list itself comes from the generated registry
// (configField('azure.subnet', 'service_endpoints').options, sourced
// from simcore SERVICE_ENDPOINT_SERVICES) — never hand-copied here.
// Entries keep the simcore shape: "Microsoft.Storage" or
// {service, prefixes} with modelled prefixes only.

export function endpointService(entry: ServiceEndpointEntry): string {
  return typeof entry === 'string' ? entry : entry.service;
}

export function endpointPrefixes(entry: ServiceEndpointEntry): string[] {
  return typeof entry === 'string' ? [] : [...(entry.prefixes ?? [])];
}

/** Normalise untrusted entries (import/draft): keep string and
 *  {service, prefixes[]} shapes, drop anything else, dedupe by
 *  service keeping the first entry (simcore rejects duplicates). */
export function cleanServiceEndpoints(
  raw: unknown,
): ServiceEndpointEntry[] | undefined {
  if (!Array.isArray(raw)) return undefined;
  const seen = new Set<string>();
  const out: ServiceEndpointEntry[] = [];
  for (const entry of raw) {
    let service = '';
    let prefixes: string[] = [];
    if (typeof entry === 'string') {
      service = entry;
    } else if (entry && typeof entry === 'object') {
      const e = entry as Record<string, unknown>;
      if (typeof e.service !== 'string') continue;
      service = e.service;
      prefixes = Array.isArray(e.prefixes)
        ? e.prefixes.filter((p): p is string => typeof p === 'string')
        : [];
    } else {
      continue;
    }
    if (!service || seen.has(service)) continue;
    seen.add(service);
    out.push(prefixes.length ? { service, prefixes } : service);
  }
  return out.length ? out : undefined;
}

/** Enable/disable one service, preserving every other entry exactly
 *  (including modelled prefixes and unknown imported services). */
export function toggleServiceEndpoint(
  entries: ServiceEndpointEntry[] | undefined,
  service: string,
  enabled: boolean,
): ServiceEndpointEntry[] | undefined {
  const current = entries ?? [];
  if (enabled) {
    if (current.some((e) => endpointService(e) === service)) {
      return entries;
    }
    return [...current, service];
  }
  const next = current.filter((e) => endpointService(e) !== service);
  return next.length ? next : undefined;
}

/** Set the modelled prefixes for one enabled service. Empty list
 *  collapses back to the plain string form. */
export function setEndpointPrefixes(
  entries: ServiceEndpointEntry[] | undefined,
  service: string,
  prefixes: string[],
): ServiceEndpointEntry[] | undefined {
  const clean = prefixes.map((p) => p.trim()).filter(Boolean);
  return (entries ?? []).map((e) => {
    if (endpointService(e) !== service) return e;
    return clean.length ? { service, prefixes: clean } : service;
  });
}
